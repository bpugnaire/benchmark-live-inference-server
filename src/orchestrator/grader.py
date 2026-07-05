def grade_answer(expected_answer: str, answer: str) -> bool:
    expected = expected_answer.strip().lower()
    candidate = answer.strip().lower()
    return bool(expected) and expected in candidate
