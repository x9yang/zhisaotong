from utils.log_format import format_request_tag, preview_mapping, preview_text


def test_preview_text_compacts_whitespace_and_truncates():
    text = "first line\nsecond line"

    assert preview_text(text, max_chars=10) == "first l..."


def test_format_request_tag_uses_context_request_id():
    assert format_request_tag({"request_id": "abc123"}) == "[rid=abc123]"


def test_preview_mapping_redacts_large_image_payloads():
    payload = preview_mapping({
        "query": "扫地机器人边刷多久换一次？",
        "image_base64": "x" * 200,
    })

    assert "扫地机器人边刷多久换一次？" in payload
    assert "image_base64=<redacted>" in payload
    assert "x" * 50 not in payload
