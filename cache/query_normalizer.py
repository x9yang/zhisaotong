"""Query 归一化：降低自然语言表述差异对精确缓存命中的影响。"""
from __future__ import annotations

import re
import unicodedata


_PUNCTUATION_RE = re.compile(r"[\s\.,;:!\?\-_/\\，。！？、；：“”‘’（）()\[\]【】{}<>《》|`~@#$%^&*+=]+")


def normalize_query(text: str) -> str:
    """把用户问题归一化为适合生成缓存 key 的稳定文本。"""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = normalized.strip().lower()
    return _PUNCTUATION_RE.sub("", normalized)
