from ..schemas import ExpertResult, Status


def stub_result(expert: str, what_is_missing: str) -> ExpertResult:
    """Честная заглушка: не выдумывает вердикт, а сообщает, что эксперт не готов."""
    return ExpertResult(
        expert=expert,
        status=Status.NEED_DATA,
        summary=f"Заглушка: {what_is_missing}",
        stub=True,
    )
