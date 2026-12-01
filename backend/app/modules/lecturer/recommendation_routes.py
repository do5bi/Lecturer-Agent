from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.modules.lecturer.course_routes import owned_course
from app.modules.lecturer.recommendation_schemas import RecommendationAnalysis, RecommendationList, RecommendationView, ReviewInput
from app.modules.lecturer.recommendation_service import analyze, apply_review, directory, inspect, lock_course, reconcile, view


router = APIRouter(prefix="/courses/{course_id}/recommendations", tags=["Teaching Recommendations"])


def list_result(response: Response, evaluation):
    response.headers["Server-Timing"] = f"rules;dur={evaluation.evaluation_ms:.3f}"
    return directory(evaluation)


@router.get("", response_model=RecommendationList)
def list_recommendations(course_id: UUID, db: DbSession, lecturer: Lecturer, response: Response):
    return list_result(response, inspect(db, owned_course(db, course_id, lecturer.user.id)))


@router.post("/refresh", response_model=RecommendationList)
def refresh_recommendations(course_id: UUID, db: DbSession, lecturer: LecturerWrite, response: Response):
    evaluation = inspect(db, lock_course(db, owned_course(db, course_id, lecturer.user.id)))
    reconcile(db, evaluation)
    result = list_result(response, evaluation)
    db.commit()
    return result


@router.get("/{recommendation_id}", response_model=RecommendationView)
def recommendation_detail(course_id: UUID, recommendation_id: UUID, db: DbSession, lecturer: Lecturer):
    return view(inspect(db, owned_course(db, course_id, lecturer.user.id)), str(recommendation_id))


@router.patch("/{recommendation_id}", response_model=RecommendationView)
def review_recommendation(course_id: UUID, recommendation_id: UUID, body: ReviewInput, db: DbSession, lecturer: LecturerWrite):
    return apply_review(db, owned_course(db, course_id, lecturer.user.id), str(recommendation_id), body)


@router.post("/{recommendation_id}/analysis", response_model=RecommendationAnalysis)
def recommendation_analysis(course_id: UUID, recommendation_id: UUID, db: DbSession, lecturer: LecturerWrite, request: Request):
    return analyze(db, owned_course(db, course_id, lecturer.user.id), str(recommendation_id),
                   request.app.state.lecturer_provider, request.is_disconnected)
