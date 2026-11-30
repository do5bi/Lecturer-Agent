from uuid import UUID

from fastapi import APIRouter

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.modules.lecturer.course_routes import editable_course, owned_course
from app.modules.lecturer.policy_schemas import Activity, ConfirmPolicy, CoursePolicies, CreatePolicy, PolicyView, UpdatePolicy
from app.modules.lecturer.policy_service import get_effective_policy, list_policies, restore_policies, save_policy


router = APIRouter(prefix="/academic-policies", tags=["Lecturer academic policies"])


@router.get("/{course_id}", response_model=CoursePolicies)
def read_policies(course_id: UUID, db: DbSession, lecturer: Lecturer):
    return list_policies(db, owned_course(db, course_id, lecturer.user.id))


@router.get("/{course_id}/{activity}", response_model=PolicyView)
def read_policy(course_id: UUID, activity: Activity, db: DbSession, lecturer: Lecturer):
    return get_effective_policy(db, owned_course(db, course_id, lecturer.user.id), activity)


@router.post("/{course_id}", response_model=PolicyView, status_code=201)
def create_policy(course_id: UUID, body: CreatePolicy, db: DbSession, lecturer: LecturerWrite):
    return save_policy(db, editable_course(db, course_id, lecturer.user.id), body.activity, body, revision=0)


@router.put("/{course_id}/{activity}", response_model=PolicyView)
def update_policy(course_id: UUID, activity: Activity, body: UpdatePolicy, db: DbSession, lecturer: LecturerWrite):
    return save_policy(db, editable_course(db, course_id, lecturer.user.id), activity, body, body.revision)


@router.post("/{course_id}/restore-defaults", response_model=CoursePolicies)
def restore_defaults(course_id: UUID, body: ConfirmPolicy, db: DbSession, lecturer: LecturerWrite):
    return restore_policies(db, editable_course(db, course_id, lecturer.user.id))
