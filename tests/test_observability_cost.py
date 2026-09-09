from observability.cost import estimate_cache_saving, estimate_chat_cost, estimate_text_tokens


def test_estimate_text_tokens_uses_character_fallback():
    assert estimate_text_tokens("扫地机器人边刷多久换一次？") >= 1


def test_estimate_chat_cost_uses_configured_model_price():
    result = estimate_chat_cost(
        model_name="mimo-v2.5-pro",
        input_text="问题",
        output_text="回答",
        operation="agent_reasoning",
        pricing={
            "mimo-v2.5-pro": {
                "input_per_1k": 0.01,
                "output_per_1k": 0.02,
            }
        },
    )

    assert result.model == "mimo-v2.5-pro"
    assert result.operation == "agent_reasoning"
    assert result.input_tokens >= 1
    assert result.output_tokens >= 1
    assert result.cost > 0


def test_unknown_model_records_tokens_with_zero_cost():
    result = estimate_chat_cost(
        model_name="unknown",
        input_text="问题",
        output_text="回答",
        operation="agent_reasoning",
        pricing={},
    )

    assert result.input_tokens >= 1
    assert result.output_tokens >= 1
    assert result.cost == 0


def test_estimate_cache_saving_marks_operation():
    result = estimate_cache_saving(
        model_name="mimo-v2.5-pro",
        input_text="问题",
        output_text="缓存回答",
        layer="semantic",
        pricing={
            "mimo-v2.5-pro": {
                "input_per_1k": 0.01,
                "output_per_1k": 0.02,
            }
        },
    )

    assert result.operation == "cache_saving:semantic"
    assert result.cost > 0
