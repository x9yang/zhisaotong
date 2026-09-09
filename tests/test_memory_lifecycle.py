from agent.memory import (
    _configure_jieba_logging,
    _cleanup_memory_items,
    _filter_recallable_items,
    _grep_search,
    _looks_like_entity_memory_candidate,
    _should_run_cleanup,
    _touch_recalled_items,
    _upsert_memory_item,
)


def test_jieba_initialization_is_configured_to_hide_normal_console_messages():
    class FakeJieba:
        level = None

        @classmethod
        def setLogLevel(cls, level):
            cls.level = level

    _configure_jieba_logging(FakeJieba)

    assert FakeJieba.level == 30


def test_upsert_memory_item_adds_lifecycle_fields_and_deduplicates():
    items = []

    added = _upsert_memory_item(
        items,
        text="用户家里是小户型",
        kind="entities",
        category="家庭环境",
        now="2026-07-06T10:00:00",
    )
    updated = _upsert_memory_item(
        items,
        text="用户家里是小户型",
        kind="entities",
        category="家庭环境",
        now="2026-07-06T11:00:00",
    )

    assert added is True
    assert updated is False
    assert len(items) == 1
    assert items[0]["created_at"] == "2026-07-06T10:00:00"
    assert items[0]["updated_at"] == "2026-07-06T11:00:00"
    assert items[0]["last_used_at"] is None
    assert items[0]["expires_at"] == "2027-07-06T10:00:00"


def test_cleanup_removes_expired_items_and_keeps_recent_items_by_limit():
    items = [
        {"text": "expired", "created_at": "2026-01-01T00:00:00", "updated_at": "2026-01-01T00:00:00", "expires_at": "2026-01-02T00:00:00"},
        {"text": "old", "created_at": "2026-01-01T00:00:00", "updated_at": "2026-01-03T00:00:00", "expires_at": "2027-01-01T00:00:00"},
        {"text": "used", "created_at": "2026-01-01T00:00:00", "updated_at": "2026-01-02T00:00:00", "last_used_at": "2026-07-05T00:00:00", "expires_at": "2027-01-01T00:00:00"},
        {"text": "new", "created_at": "2026-07-01T00:00:00", "updated_at": "2026-07-01T00:00:00", "expires_at": "2027-01-01T00:00:00"},
    ]

    cleaned = _cleanup_memory_items(items, kind="entities", now="2026-07-06T00:00:00", max_items=2)

    assert [item["text"] for item in cleaned] == ["used", "new"]


def test_cleanup_removes_inactive_entity_items():
    items = [
        {"text": "old device", "active": False, "expires_at": "2027-01-01T00:00:00"},
        {"text": "current device", "active": True, "expires_at": "2027-01-01T00:00:00"},
    ]

    cleaned = _cleanup_memory_items(items, kind="entities", now="2026-07-06T00:00:00")

    assert [item["text"] for item in cleaned] == ["current device"]


def test_entity_memory_default_limit_is_small_profile_size():
    items = [
        {
            "text": f"entity {index}",
            "active": True,
            "created_at": f"2026-07-{index + 1:02d}T00:00:00",
            "updated_at": f"2026-07-{index + 1:02d}T00:00:00",
            "expires_at": "2027-01-01T00:00:00",
        }
        for index in range(25)
    ]

    cleaned = _cleanup_memory_items(items, kind="entities", now="2026-07-30T00:00:00")

    assert len(cleaned) == 20


def test_touch_recalled_items_updates_last_used_at():
    items = [
        {"text": "用户使用石头 P10", "created_at": "2026-07-01T00:00:00"},
        {"text": "用户家里是小户型", "created_at": "2026-07-01T00:00:00"},
    ]
    recalled = [items[1]]

    changed = _touch_recalled_items(items, recalled, now="2026-07-06T12:00:00")

    assert changed is True
    assert items[0].get("last_used_at") is None
    assert items[1]["last_used_at"] == "2026-07-06T12:00:00"


def test_state_entity_category_marks_old_fact_inactive():
    items = []

    _upsert_memory_item(
        items,
        text="用户使用石头 P10",
        kind="entities",
        category="设备型号",
        now="2026-07-06T10:00:00",
    )
    _upsert_memory_item(
        items,
        text="用户现在使用追觅 X40",
        kind="entities",
        category="设备型号",
        now="2026-07-06T11:00:00",
    )

    assert len(items) == 2
    assert items[0]["active"] is False
    assert items[0]["inactive_reason"] == "superseded_by_same_category"
    assert items[1]["active"] is True


def test_entity_memory_candidate_detection_skips_generic_qa():
    assert _looks_like_entity_memory_candidate("human: 扫地机器人怎么清洗拖布\nai: 可以拆下拖布清洗") is False
    assert _looks_like_entity_memory_candidate("human: 我家的设备是追觅 X40\nai: 已了解") is True


def test_grep_search_ignores_inactive_memory_items():
    items = [
        {"text": "用户使用石头 P10", "category": "设备型号", "active": False},
        {"text": "用户现在使用追觅 X40", "category": "设备型号", "active": True},
    ]

    results = _grep_search(items, "我的设备型号是什么", text_field="text", limit=5)

    assert [item["text"] for item in results] == ["用户现在使用追觅 X40"]


def test_should_run_cleanup_is_throttled_per_user_and_kind():
    markers = {}

    first = _should_run_cleanup("7", "entities", now_ts=1000, interval_seconds=600, marker_store=markers)
    second = _should_run_cleanup("7", "entities", now_ts=1200, interval_seconds=600, marker_store=markers)
    other_kind = _should_run_cleanup("7", "summaries", now_ts=1200, interval_seconds=600, marker_store=markers)
    after_interval = _should_run_cleanup("7", "entities", now_ts=1700, interval_seconds=600, marker_store=markers)

    assert first is True
    assert second is False
    assert other_kind is True
    assert after_interval is True


def test_filter_recallable_items_removes_inactive_and_expired_without_trimming():
    items = [
        {"text": "inactive", "active": False, "expires_at": "2027-01-01T00:00:00"},
        {"text": "expired", "active": True, "expires_at": "2026-01-01T00:00:00"},
        {"text": "active", "active": True, "expires_at": "2027-01-01T00:00:00"},
    ]

    filtered = _filter_recallable_items(items, kind="entities", now="2026-07-06T00:00:00")

    assert [item["text"] for item in filtered] == ["active"]
