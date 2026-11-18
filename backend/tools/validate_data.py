"""Проверка файлов данных в data/. Запуск: python backend/tools/validate_data.py
Код выхода 1, если найдены проблемы (удобно для проверки перед коммитом)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.knowledge import KnowledgeBase  # noqa: E402


def main() -> int:
    kb = KnowledgeBase()
    stats = kb.stats()
    print(f"Норм: {stats['norms']['total']} (сверено {stats['norms']['verified']}, демо {stats['norms']['demo']})")
    print(f"Классов бетона: {stats['materials']['concrete_classes']}")
    print(f"Позиций прайса: {stats['prices']['total']}, поставщиков: {stats['prices']['suppliers']}")
    if kb.problems:
        print("\nПроблемы:")
        for p in kb.problems:
            print(f" - {p}")
        return 1
    print("\nОшибок структуры нет.")
    if stats["norms"]["verified"] == 0:
        print("Внимание: ни один пункт норм не помечен как сверенный.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
