from orchestrator.grader import grade_answer


def test_grade_answer_uses_case_insensitive_substring_match() -> None:
    assert grade_answer("Paris", "The answer is paris.") is True
    assert grade_answer("Mars", "Venus") is False
