from agent.streaming import extract_ai_stream_content, extract_ai_token_content
from agent.image_agent import ImageAgent
from agent.qa_agent import QAAgent
from agent.report_agent import ReportAgent


class FakeMessage:
    def __init__(self, message_type, content, tool_calls=None):
        self.type = message_type
        self.content = content
        self.tool_calls = tool_calls


def test_stream_content_skips_human_messages():
    chunk = {"messages": [FakeMessage("human", "我家里有一只小猫叫做布丁")]}

    assert extract_ai_stream_content(chunk) is None


def test_stream_content_returns_ai_text():
    chunk = {"messages": [FakeMessage("ai", "您好，我可以帮您处理宠物毛发清洁问题。")]}

    assert extract_ai_stream_content(chunk) == "您好，我可以帮您处理宠物毛发清洁问题。\n"


def test_stream_content_skips_ai_tool_calls():
    chunk = {"messages": [FakeMessage("ai", "", tool_calls=[{"name": "rag_summarize"}])]}

    assert extract_ai_stream_content(chunk) is None


def test_token_stream_returns_model_ai_message_chunk_content():
    token = FakeMessage("AIMessageChunk", "您好")

    assert extract_ai_token_content((token, {"langgraph_node": "model"})) == "您好"


def test_token_stream_skips_tool_calls_empty_content_and_non_model_events():
    tool_token = FakeMessage("AIMessageChunk", "", tool_calls=[{"name": "rag_summarize"}])
    empty_token = FakeMessage("AIMessageChunk", "")
    internal_token = FakeMessage("AIMessageChunk", "不应展示")

    assert extract_ai_token_content((tool_token, {"langgraph_node": "model"})) is None
    assert extract_ai_token_content((empty_token, {"langgraph_node": "model"})) is None
    assert extract_ai_token_content((internal_token, {"langgraph_node": "tools"})) is None


class FakeTokenStreamAgent:
    def __init__(self):
        self.calls = []

    def stream(self, input_dict, config, stream_mode, context):
        self.calls.append((input_dict, config, stream_mode, context))
        yield FakeMessage("AIMessageChunk", "第"), {"langgraph_node": "model"}
        yield FakeMessage("AIMessageChunk", "一段"), {"langgraph_node": "model"}


def test_all_business_agents_emit_message_tokens_in_order():
    for agent_class in (QAAgent, ReportAgent, ImageAgent):
        fake = FakeTokenStreamAgent()
        agent = agent_class.__new__(agent_class)
        agent.agent = fake

        assert list(agent.execute_stream("测试", thread_id="thread-1")) == ["第", "一段"]
        assert fake.calls[0][2] == "messages"


def test_business_agents_keep_their_existing_context_defaults():
    assert QAAgent.default_context == {"report": False, "image_bytes": None}
    assert ReportAgent.default_context == {"report": True, "image_bytes": None}
    assert ImageAgent.default_context == {"report": False, "image_bytes": None}
