"""The recommendation analysis states what it uses, and points to Learning Analytics for student estimates."""
from app.modules.lecturer.recommendation_service import ANALYSIS_LIMITS


def test_limits_say_course_records_only_and_point_to_learning_analytics():
    text = " ".join(ANALYSIS_LIMITS)
    assert "course records only" in text and "Learning Analytics" in text
    assert "unavailable" not in text
