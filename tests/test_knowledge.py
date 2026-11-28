import json
import shutil

from backend.app.config import DATA_DIR
from backend.app.knowledge import KnowledgeBase, get_kb, tokenize


def test_data_is_valid_sourced_and_honestly_unverified():
    kb = get_kb()
    assert kb.problems == []
    stats = kb.stats()
    assert stats["norms"]["total"] > 0 and stats["norms"]["demo"] == 0
    assert stats["norms"]["verified"] == 0  # человек ещё не сверял: система не должна говорить «сверено»
    assert stats["prices"]["suppliers"] == 2
    assert all(e.get("url") for e in kb.norms)
    assert all(i.get("url") and i["date"] for i in kb.prices)


def test_tokenize_stems_russian_forms_together():
    assert tokenize("лестничный") == tokenize("лестничного")
    assert tokenize("Ёлка и пол") == tokenize("елка пол")


def test_search_finds_the_right_clause():
    kb = get_kb()
    assert kb.search("ширина лестничного марша")[0]["id"] == "SPRK3.02-101-4.4.3.6-t6"
    assert kb.search("предельный прогиб плиты")[0]["id"] == "SNIP2.01.07-10.7-t19"
    assert kb.search("ширина эвакуационного выхода")[0]["id"].startswith("SP1-4.2.19")


def test_search_returns_nothing_for_unrelated_query():
    assert get_kb().search("суши с лососем") == []


def test_search_topic_filter():
    rows = get_kb().search("ширина", topic="exit")
    assert rows and all(r["topic"] == "exit" for r in rows)


def test_validate_reports_broken_rules(tmp_path):
    shutil.copytree(DATA_DIR, tmp_path / "data")
    path = tmp_path / "data" / "normativ" / "norms_ru.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["rule"]["op"] = "≈"
    data["entries"][4]["rule"] = {"param": "no_such_param", "op": ">=", "value": 1}
    data["entries"][1]["id"] = data["entries"][2]["id"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = KnowledgeBase(tmp_path / "data").problems
    assert any("операция" in p for p in problems)
    assert any("неизвестный параметр" in p for p in problems)
    assert any("повторяющийся id" in p for p in problems)


def test_broken_json_does_not_crash_loading(tmp_path):
    shutil.copytree(DATA_DIR, tmp_path / "data")
    (tmp_path / "data" / "smetchik" / "prices.json").write_text("{не json", encoding="utf-8")
    kb = KnowledgeBase(tmp_path / "data")
    assert kb.prices == []
    assert any("не удалось прочитать" in p for p in kb.problems)


def test_validate_reports_broken_by_rule(tmp_path):
    shutil.copytree(DATA_DIR, tmp_path / "data")
    path = tmp_path / "data" / "normativ" / "norms_kz.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    rec = next(e for e in data["entries"] if e["id"].startswith("SPRK2.03-30-9.1.3-t92-masonry-floors"))
    rec["rule"]["by"] = {"var": "no_such_var", "values": {"7": "много"}}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = KnowledgeBase(tmp_path / "data").problems
    assert any(rec["id"] in p for p in problems)
