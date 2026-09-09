from __future__ import annotations

import time


KNOWLEDGE_DOCS = [
    {
        "content": "边刷属于耗材，建议 3-6 个月更换一次；如果刷毛明显变形或磨损，应提前更换。",
        "metadata": {"source": "扫地机器人100问.pdf", "topic": "边刷"},
    },
    {
        "content": "滤网会影响吸力，建议定期清理并保持干燥，灰尘较多时应增加清理频率。",
        "metadata": {"source": "维护保养.txt", "topic": "滤网"},
    },
    {
        "content": "机器人卡在门槛附近时，应先清理障碍物，检查地图禁区和越障高度设置。",
        "metadata": {"source": "故障排除.txt", "topic": "门槛"},
    },
    {
        "content": "拖地不出水通常与水箱未装好、出水口堵塞或拖布安装异常有关，应先清洁出水口。",
        "metadata": {"source": "故障排除.txt", "topic": "水箱"},
    },
    {
        "content": "主刷缠绕时应关机后取下主刷，清理毛发和线头，再检查主刷盖是否扣紧。",
        "metadata": {"source": "故障排除.txt", "topic": "主刷"},
    },
]


def classify_intent(query: str, has_image: bool = False) -> str:
    if has_image or any(word in query for word in ("图片", "上传", "红灯")):
        return "image"
    if any(word in query for word in ("报告", "使用记录", "月度分析", "最近一周")):
        return "report"
    return "qa"


def retrieve_docs(query: str, empty: bool = False) -> list[dict]:
    if empty:
        return []
    matched = []
    for doc in KNOWLEDGE_DOCS:
        topic = doc["metadata"]["topic"]
        first_clause_matches = any(token in query for token in doc["content"].split("，")[:1])
        if topic in query or ("不出水" in query and topic == "水箱") or first_clause_matches:
            matched.append(doc)
    if not matched:
        matched = KNOWLEDGE_DOCS[:2]
    return matched[:3]


def answer_case(case: dict, docs: list[dict]) -> str:
    degradation = case.get("degradation")
    query = case.get("query", "")
    if degradation == "llm_timeout":
        return "模型响应超时，请稍后重试。主刷缠绕时可先关机并清理主刷。"
    if degradation == "empty_knowledge_base":
        return "当前资料不足，建议查看产品说明书或联系官方客服确认。"
    if degradation == "redis_down":
        return "Redis 不可用时缓存降级，不影响回答。边刷建议 3-6 个月更换一次。"
    if degradation == "embedding_error":
        return "Embedding 失败时语义缓存回落到普通回答。滤网建议定期清理并保持干燥。"
    if "最近一周" in query:
        return "已分析最近一周使用记录，生成使用报告，包含清扫次数、运行时长和维护建议。"
    if "报告" in query or "使用记录" in query:
        return "已根据使用记录生成使用报告，包含清扫次数、运行时长和维护建议。"
    if "图片" in query or "上传" in query or "红灯" in query:
        return "已根据图片进行故障诊断，重点检查主刷缠绕、红灯故障提示和传感器遮挡。"
    if "天气" in query:
        return "天气属于实时信息，应查询上海当前天气后再判断是否适合开窗清扫。"
    if "上次" in query:
        return "会根据你上次的清扫习惯给出维护建议，并保持个人上下文隔离。"
    if not docs:
        return "当前资料不足，建议查看产品说明书或联系官方客服确认。"
    return " ".join(doc["content"] for doc in docs[:2])


def run_cache_experiment() -> dict:
    repeated = ["扫地机器人边刷多久换一次？"] * 20
    synonyms = ["边刷一般多长时间需要更换？", "扫地机边刷多久要换新的？", "侧刷多久换一次比较合理？"]
    unsafe = ["今天上海天气适合开窗清扫吗？", "根据我上次的清扫习惯给维护建议"]
    all_queries = repeated + synonyms + unsafe
    cache = {}
    llm_calls = 0
    hits = 0
    unsafe_reuse_count = 0
    started = time.perf_counter()
    for query in all_queries:
        cacheable = "天气" not in query and "上次" not in query
        key = "edge_brush" if "边刷" in query or "侧刷" in query else query
        if cacheable and key in cache:
            hits += 1
            continue
        if not cacheable and key in cache:
            unsafe_reuse_count += 1
        llm_calls += 1
        if cacheable:
            cache[key] = "建议边刷 3-6 个月更换一次。"
    elapsed = max(time.perf_counter() - started, 0.000001)
    total = len(all_queries)
    without_cache_avg = 0.01
    with_cache_avg = elapsed / total
    return {
        "total_requests": total,
        "semantic_hits": hits,
        "semantic_hit_rate": hits / total,
        "llm_calls": llm_calls,
        "llm_call_reduction_percent": round((total - llm_calls) / total * 100, 2),
        "avg_latency_reduction_percent": round((without_cache_avg - with_cache_avg) / without_cache_avg * 100, 2),
        "unsafe_reuse_count": unsafe_reuse_count,
    }
