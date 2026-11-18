"""Форматирование чисел для текстов на русском."""


def num(value: float, digits: int = 2) -> str:
    """1.05 -> '1,05', 6.0 -> '6', 30000 -> '30 000'."""
    text = f"{value:,.{digits}f}".replace(",", " ")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


OP_TEXT = {">=": "не менее", "<=": "не более", ">": "более", "<": "менее"}


def compare(actual: float, op: str, expected: float) -> bool:
    if op == ">=":
        return actual >= expected
    if op == "<=":
        return actual <= expected
    if op == ">":
        return actual > expected
    if op == "<":
        return actual < expected
    raise ValueError(f"неизвестная операция сравнения: {op!r}")
