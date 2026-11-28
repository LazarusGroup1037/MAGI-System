"""Базы знаний экспертов: загрузка JSON-файлов, поиск, проверка структуры.

Данные лежат в каталоге data/ и коммитятся в git:
- data/normativ/*.json     пункты норм (Норматив);
- data/constructor/*.json  материалы и константы расчёта (Конструктор);
- data/smetchik/*.json     прайсы и нормы расхода (Сметчик).

Любой файл начинается с блока "dataset" (название, demo: true/false).
Данные с demo: true система показывает как демонстрационные.
"""

from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from .config import DATA_DIR
from .params import FIELD_NAMES

_STOP = {"и", "в", "на", "не", "по", "для", "с", "из", "к", "от", "или", "при", "до", "за", "о"}
_OPS = {">=", "<=", ">", "<"}
TOPICS = ("stairs", "exit", "slab")
TOPIC_LABEL = {"stairs": "Лестницы", "exit": "Эвакуация", "slab": "Плиты перекрытия"}


def tokenize(text: str) -> list[str]:
    """Нижний регистр, без «ё», основа слова = первые 5 букв (грубо, но для русского хватает)."""
    words = re.findall(r"[a-zа-я0-9]+", text.lower().replace("ё", "е"))
    return [w[:5] for w in words if w not in _STOP]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.docs = docs
        self.k1, self.b = k1, b
        self.freqs = [Counter(d) for d in docs]
        self.avg_len = (sum(len(d) for d in docs) / len(docs)) if docs else 0.0
        df: Counter[str] = Counter()
        for d in docs:
            df.update(set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def score(self, query: list[str], index: int) -> float:
        freq, length = self.freqs[index], len(self.docs[index])
        total = 0.0
        for term in query:
            f = freq.get(term, 0)
            if not f:
                continue
            denom = f + self.k1 * (1 - self.b + self.b * length / (self.avg_len or 1))
            total += self.idf.get(term, 0.0) * f * (self.k1 + 1) / denom
        return total


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: ожидался JSON-объект")
    return data


class KnowledgeBase:
    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = Path(data_dir)
        self.datasets: list[dict[str, Any]] = []
        self.norms: list[dict[str, Any]] = []
        self.materials: dict[str, Any] = {"concrete": {}, "constants": {}}
        self.prices: list[dict[str, Any]] = []
        self.consumption: dict[str, Any] = {}
        self.problems: list[str] = []
        self._bm25: BM25 | None = None
        self._load()

    # ------------------------------------------------------------ загрузка

    def _files(self, sub: str) -> list[Path]:
        folder = self.data_dir / sub
        return sorted(folder.glob("*.json")) if folder.is_dir() else []

    def _dataset(self, kind: str, path: Path, data: dict[str, Any]) -> dict[str, Any]:
        meta = dict(data.get("dataset") or {})
        meta.setdefault("id", path.stem)
        meta.setdefault("title", path.stem)
        meta.setdefault("demo", False)
        meta["kind"] = kind
        meta["file"] = f"{path.parent.name}/{path.name}"
        self.datasets.append(meta)
        return meta

    def _load(self) -> None:
        for path in self._files("normativ"):
            try:
                data = _read_json(path)
            except (OSError, ValueError) as exc:
                self.problems.append(f"{path.name}: не удалось прочитать ({exc})")
                continue
            meta = self._dataset("normativ", path, data)
            for entry in data.get("entries", []):
                item = dict(entry)
                item.setdefault("demo", bool(meta["demo"]))
                item.setdefault("verified", False)
                item.setdefault("required", True)
                item.setdefault("edition", "")
                item["dataset"] = meta["id"]
                self.norms.append(item)

        for path in self._files("constructor"):
            try:
                data = _read_json(path)
            except (OSError, ValueError) as exc:
                self.problems.append(f"{path.name}: не удалось прочитать ({exc})")
                continue
            meta = self._dataset("constructor", path, data)
            for name, row in (data.get("concrete") or {}).items():
                self.materials["concrete"][name] = {**row, "demo": bool(meta["demo"]), "dataset": meta["id"]}
            for name, row in (data.get("constants") or {}).items():
                self.materials["constants"][name] = {**row, "demo": bool(meta["demo"]), "dataset": meta["id"]}

        for path in self._files("smetchik"):
            try:
                data = _read_json(path)
            except (OSError, ValueError) as exc:
                self.problems.append(f"{path.name}: не удалось прочитать ({exc})")
                continue
            meta = self._dataset("smetchik", path, data)
            for item in data.get("items", []):
                row = dict(item)
                row.setdefault("demo", bool(meta["demo"]))
                row["dataset"] = meta["id"]
                self.prices.append(row)
            for name, row in (data.get("consumption") or {}).items():
                self.consumption[name] = {**row, "demo": bool(meta["demo"]), "dataset": meta["id"]}

        docs = [
            tokenize(" ".join([e.get("title", ""), e.get("text", ""), " ".join(e.get("keywords", []))]))
            for e in self.norms
        ]
        self._bm25 = BM25(docs)
        self.problems.extend(self.validate())

    # ------------------------------------------------------------ проверка

    def validate(self) -> list[str]:
        problems: list[str] = []
        seen: set[str] = set()
        for e in self.norms:
            nid = e.get("id", "?")
            for key in ("id", "doc", "clause", "title", "text", "topic"):
                if not e.get(key):
                    problems.append(f"норма {nid}: нет поля «{key}»")
            if nid in seen:
                problems.append(f"норма {nid}: повторяющийся id")
            seen.add(nid)
            rule = e.get("rule")
            if rule:
                if rule.get("param") not in FIELD_NAMES:
                    problems.append(f"норма {nid}: неизвестный параметр «{rule.get('param')}»")
                if rule.get("op") not in _OPS:
                    problems.append(f"норма {nid}: операция должна быть одной из {sorted(_OPS)}")
                lin = rule.get("linear")
                if lin is not None:
                    if lin.get("var") not in FIELD_NAMES:
                        problems.append(f"норма {nid}: в linear неизвестный параметр «{lin.get('var')}»")
                    if not all(isinstance(lin.get(k), (int, float)) for k in ("a", "b")):
                        problems.append(f"норма {nid}: в linear a и b должны быть числами")
                elif rule.get("by") is not None:
                    by = rule["by"]
                    if by.get("var") not in FIELD_NAMES:
                        problems.append(f"норма {nid}: в by неизвестный параметр «{by.get('var')}»")
                    vals = by.get("values")
                    if not isinstance(vals, dict) or not vals or not all(isinstance(v, (int, float)) for v in vals.values()):
                        problems.append(f"норма {nid}: в by.values нужны числа по ключам-значениям параметра")
                elif not isinstance(rule.get("value"), (int, float)):
                    problems.append(f"норма {nid}: value должно быть числом")
                beyond = rule.get("reject_beyond")
                if beyond is not None and not isinstance(beyond, (int, float)):
                    problems.append(f"норма {nid}: reject_beyond должно быть числом")
        for name, row in self.materials["concrete"].items():
            if not isinstance(row.get("E_mpa"), (int, float)) or row["E_mpa"] <= 0:
                problems.append(f"бетон {name}: нужен положительный E_mpa")
            if not row.get("source"):
                problems.append(f"бетон {name}: не указан источник")
        for key in ("density_kn_m3", "stiffness_factor", "deflection_limit_table", "warn_ratio", "reject_ratio"):
            if key not in self.materials["constants"]:
                problems.append(f"константа «{key}» отсутствует в data/constructor")
        table = self.materials["constants"].get("deflection_limit_table") or {}
        pts = table.get("points")
        if table and not (
            isinstance(pts, list) and len(pts) >= 2 and all(isinstance(x, list) and len(x) == 2 for x in pts)
            and all(pts[i][0] < pts[i + 1][0] for i in range(len(pts) - 1))
            and isinstance(table.get("max_span_m"), (int, float))
        ):
            problems.append("константа «deflection_limit_table»: нужны points [[пролёт, N], ...] по возрастанию и max_span_m")
        for item in self.prices:
            for key in ("id", "supplier", "material", "unit", "price_kzt", "date"):
                if item.get(key) in (None, ""):
                    problems.append(f"прайс {item.get('id', '?')}: нет поля «{key}»")
        return problems

    # ------------------------------------------------------------ чтение

    def search(self, query: str, k: int = 5, topic: str | None = None) -> list[dict[str, Any]]:
        tokens = tokenize(query)
        if not tokens or not self._bm25:
            return []
        scored = []
        for index, entry in enumerate(self.norms):
            if topic and entry.get("topic") != topic:
                continue
            score = self._bm25.score(tokens, index)
            if score > 0:
                scored.append((score, entry))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [{**entry, "score": round(score, 3)} for score, entry in scored[:k]]

    def norm_by_id(self, norm_id: str) -> dict[str, Any] | None:
        return next((e for e in self.norms if e.get("id") == norm_id), None)

    def concrete_classes(self) -> list[str]:
        return list(self.materials["concrete"])

    def constant(self, name: str) -> dict[str, Any]:
        return self.materials["constants"][name]

    def stats(self) -> dict[str, Any]:
        def share(rows: list[dict[str, Any]], key: str = "verified") -> int:
            return sum(1 for r in rows if r.get(key))

        concrete = list(self.materials["concrete"].values())
        constants = list(self.materials["constants"].values())
        return {
            "datasets": self.datasets,
            "norms": {
                "total": len(self.norms),
                "verified": share(self.norms),
                "demo": sum(1 for e in self.norms if e.get("demo")),
                "with_rule": sum(1 for e in self.norms if e.get("rule")),
            },
            "materials": {
                "concrete_classes": len(concrete),
                "constants": len(constants),
                "verified": share(concrete) + share(constants),
                "demo": sum(1 for r in concrete + constants if r.get("demo")),
            },
            "prices": {
                "total": len(self.prices),
                "suppliers": len({p["supplier"] for p in self.prices}),
                "demo": sum(1 for p in self.prices if p.get("demo")),
            },
            "problems": self.problems,
        }


_kb: KnowledgeBase | None = None
_lock = threading.Lock()


def get_kb() -> KnowledgeBase:
    global _kb
    with _lock:
        if _kb is None:
            _kb = KnowledgeBase()
        return _kb


def reload_kb() -> KnowledgeBase:
    global _kb
    with _lock:
        _kb = KnowledgeBase()
        return _kb
