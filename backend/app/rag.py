"""Вопросы к базе норм (RAG): поиск по тексту + ответ ИИ строго по найденным пунктам.

Защита от выдумок:
- ИИ видит только найденные пункты;
- в ответе должны быть ссылки [ID] только на эти пункты, иначе ответ отбрасывается;
- без ИИ или при сбое показываются сами найденные пункты (режим «extractive»).
"""

from __future__ import annotations

import re
from typing import Any

from .knowledge import KnowledgeBase
from .llm import ASK_SYSTEM, LLMService, LLMUnavailable

TOP_K = 5
MAX_SHOWN = 3
RELEVANCE = 0.6  # доля от лучшего балла, ниже которой пункт считается лишним
NO_ANSWER = "НЕТ ОТВЕТА"
_CITE = re.compile(r"\[([^\[\]\s]{1,40})\]")


def _view(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry["id"],
        "doc": entry["doc"],
        "clause": entry["clause"],
        "edition": entry.get("edition", ""),
        "title": entry["title"],
        "text": entry["text"],
        "verified": bool(entry.get("verified")),
        "demo": bool(entry.get("demo")),
        "url": entry.get("url", ""),
        "score": entry.get("score"),
    }


def ask(service: LLMService, kb: KnowledgeBase, question: str, use_ai: bool = True) -> dict[str, Any]:
    hits = kb.search(question, k=TOP_K)
    if hits:  # лишние пункты с низкой релевантностью не показываем
        best = hits[0]["score"] or 0
        hits = [h for h in hits if (h["score"] or 0) >= RELEVANCE * best][:MAX_SHOWN]
    sources = [_view(h) for h in hits]
    base = {"question": question, "sources": sources, "notes": []}

    if not hits:
        return {**base, "mode": "none", "answer": "В базе нет пунктов, подходящих к вопросу.", "model": None}

    if use_ai and service.available("ask"):
        context = "\n".join(
            f"[{h['id']}] {h['doc']}, п. {h['clause']} ({h.get('edition') or 'без редакции'}): {h['text']}" for h in hits
        )
        prompt = f"Пункты:\n{context}\n\n<вопрос>\n{question[:1000]}\n</вопрос>"
        try:
            result = service.complete("ask", ASK_SYSTEM, prompt, max_tokens=600)
        except LLMUnavailable:
            base["notes"].append("ИИ недоступен, показаны найденные пункты.")
        else:
            answer = result.text.strip()
            if NO_ANSWER in answer.upper():
                return {**base, "mode": "none", "answer": "В найденных пунктах ответа нет.", "model": str(result.model)}
            cited = set(_CITE.findall(answer))
            allowed = {h["id"] for h in hits}
            if cited and cited <= allowed:
                return {**base, "mode": "ai", "answer": answer, "model": str(result.model)}
            base["notes"].append("Ответ ИИ отклонён проверкой ссылок, показаны найденные пункты.")
    elif use_ai:
        base["notes"].append("ИИ выключен (нет ключей), показаны найденные пункты.")

    top = hits[0]
    answer = f"Ближайший пункт: {top['doc']}, п. {top['clause']}. {top['text']}"
    return {**base, "mode": "extractive", "answer": answer, "model": None}
