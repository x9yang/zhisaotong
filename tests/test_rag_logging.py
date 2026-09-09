from utils.log_format import summarize_doc_sources


class FakeDoc:
    def __init__(self, source, category=None):
        self.metadata = {"source": source}
        if category:
            self.metadata["category"] = category


def test_summarize_doc_sources_shows_unique_source_names_and_categories():
    docs = [
        FakeDoc("D:\\project\\data\\维护保养.txt", "耗材维护"),
        FakeDoc("D:\\project\\data\\维护保养.txt", "耗材维护"),
        FakeDoc("D:\\project\\data\\扫地机器人100问.pdf", "选购"),
    ]

    assert summarize_doc_sources(docs) == "维护保养.txt:耗材维护, 扫地机器人100问.pdf:选购"
