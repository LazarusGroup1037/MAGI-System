import json
import shutil

from backend.app.config import DATA_DIR
from backend.app.knowledge import KnowledgeBase, get_kb, tokenize


def test_demo_data_is_valid_and_flagged_demo():
    kb = get_kb()
    assert kb.problems == []
    stats = kb.stats()
    assert stats["norms"]["total"] == stats["norms"]["demo"] > 0
    assert stats["norms"]["verified"] == 0
    assert stats["prices"]["suppliers"] == 3


def test_tokenize_stems_russian_forms_together():
    assert tokenize("лестничный") == tokenize("лестничного")
    assert tokenize("Ёлка и пол") == tokenize("елка пол")


def test_search_finds_the_right_clause():
    kb = get_kb()
    assert kb.search("ширина лестничного марша")[0]["id"] == "DEMO-N-001"
    assert kb.search("прогиб плиты")[0]["id"] == "DEMO-N-007"
    assert kb.search("эвакуационный выход ширина")[0]["id"] == "DEMO-N-004"


def test_search_returns_nothing_for_unrelated_query():
    assert get_kb().search("суши с лососем") == []


def test_search_topic_filter():
    rows = get_kb().search("ширина", topic="exit")
    assert rows and all(r["topic"] == "exit" for r in rows)


def test_validate_reports_broken_rules(tmp_path):
    shutil.copytree(DATA_DIR, tmp_path / "data")
    path = tmp_path / "data" / "normativ" / "demo_norms.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["rule"]["op"] = "≈"
    data["entries"][1]["rule"]["param"] = "no_such_param"
    data["entries"][2]["id"] = data["entries"][3]["id"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = KnowledgeBase(tmp_path / "data").problems
    assert any("операция" in p for p in problems)
    assert any("неизвестный параметр" in p for p in problems)
    assert any("повторяющийся id" in p for p in problems)


def test_broken_json_does_not_crash_loading(tmp_path):
    shutil.copytree(DATA_DIR, tmp_path / "data")
    (tmp_path / "data" / "smetchik" / "demo_prices.json").write_text("{не json", encoding="utf-8")
    kb = KnowledgeBase(tmp_path / "data")
    assert kb.prices == []
    assert any("не удалось прочитать" in p for p in kb.problems)
