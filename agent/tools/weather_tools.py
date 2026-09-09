"""Weather and location tools backed by the configured Gaode service."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from langchain_core.tools import tool

from utils.config_handler import agent_conf
from utils.logger_handler import logger


_IPV4_RE = re.compile(
    r"^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\."
    r"(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\."
    r"(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\."
    r"(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$"
)


def _is_valid_ipv4(ip: str) -> bool:
    return bool(_IPV4_RE.match(ip or ""))


def _get_public_ip() -> str:
    for source in agent_conf.get("public_ip_sources", ["https://ipv4.icanhazip.com"]):
        try:
            with urlopen(source, timeout=float(agent_conf.get("public_ip_timeout", 3))) as response:
                ip = response.read().decode("utf-8").strip()
                if _is_valid_ipv4(ip):
                    return ip
        except Exception:
            continue
    return ""


def _gaode_get(path: str, params: dict) -> dict:
    key = (agent_conf.get("gaodekey") or "").strip()
    if not key:
        raise ValueError("agent.yml中未配置gaodekey")
    query = dict(params, key=key)
    url = f"{agent_conf.get('gaode_base_url')}{path}?{urlencode(query)}"
    try:
        with urlopen(url, timeout=float(agent_conf.get("gaode_timeout"))) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(f"高德HTTP错误: {error.code}") from error
    except URLError as error:
        raise RuntimeError(f"高德网络错误: {error.reason}") from error
    except Exception as error:
        raise RuntimeError(f"高德请求异常: {error}") from error


def _resolve_city_to_adcode(city: str) -> tuple[str, str]:
    geo = _gaode_get("/v3/geocode/geo", {"address": city})
    if geo.get("status") != "1" or not geo.get("geocodes"):
        raise RuntimeError(f"城市解析失败: {geo.get('info', 'unknown')}")
    first = geo["geocodes"][0]
    adcode = first.get("adcode")
    if not adcode:
        raise RuntimeError("城市解析成功但未返回adcode")
    resolved_city = first.get("city") or first.get("district") or city
    if isinstance(resolved_city, list):
        resolved_city = "".join(resolved_city)
    return str(resolved_city), str(adcode)


@tool(description="获取指定城市的天气，以消息字符串的形式返回")
def get_weather(city: str) -> str:
    if not city or not city.strip():
        return "未提供城市名称，无法查询天气"
    try:
        resolved_city, adcode = _resolve_city_to_adcode(city.strip())
        weather = _gaode_get("/v3/weather/weatherInfo", {"city": adcode, "extensions": "base"})
        if weather.get("status") != "1" or not weather.get("lives"):
            return f"城市{resolved_city}天气查询失败：{weather.get('info', 'unknown')}"
        live = weather["lives"][0]
        return (
            f"城市{resolved_city}天气为{live.get('weather', '未知')}，气温{live.get('temperature', '未知')}摄氏度，"
            f"空气湿度{live.get('humidity', '未知')}%，{live.get('winddirection', '未知')}风"
            f"{live.get('windpower', '未知')}级，数据发布时间{live.get('reporttime', '未知')}。"
        )
    except Exception as error:
        logger.error("[get_weather]天气查询失败 city=%s err=%s", city, error)
        return f"城市{city}天气查询失败，请稍后重试"


@tool(description="获取用户所在城市的名称，以纯字符串形式返回")
def get_user_location() -> str:
    try:
        public_ip = _get_public_ip()
        ip_info = _gaode_get("/v3/ip", {"ip": public_ip} if public_ip else {})
        if ip_info.get("status") != "1":
            logger.warning("[get_user_location]高德返回失败 info=%s ip=%s", ip_info.get("info"), public_ip or "none")
            return "未知城市"
        city = ip_info.get("city", "")
        province = ip_info.get("province", "")
        city = "".join(city) if isinstance(city, list) else str(city).strip()
        province = "".join(province) if isinstance(province, list) else str(province).strip()
        return city or province or "未知城市"
    except Exception as error:
        logger.error("[get_user_location]定位失败 err=%s", error)
        return "未知城市"
