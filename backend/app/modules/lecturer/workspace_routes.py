from datetime import UTC
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import delete, func, select, update

from app.api.auth import COOKIE_NAME, IdentityView, Lecturer, LecturerWrite, password_work, passwords
from app.core.database import DbSession
from app.core.identity import User, UserSession, utc_now
from app.modules.lecturer.course_models import Course
from app.modules.lecturer.notification_service import refresh
from app.modules.lecturer.workspace_models import LecturerNotification, LecturerPreferences
from app.modules.lecturer.workspace_schemas import (
    Category, NotificationItem, NotificationPage, PasswordChange, PreferenceChanges, Preferences, ProfileChanges,
    ReadAll, UnreadCount,
)


router = APIRouter(prefix="/lecturer-workspace", tags=["Lecturer notifications and settings"])


def lock_account(db: DbSession, identity: LecturerWrite) -> User:
    # Take the write lock before reading preferences so concurrent refreshes and updates serialize.
    user_id, session_id = identity.user.id, identity.session.token_hash
    db.rollback()
    row = db.execute(update(User).where(User.id == user_id, User.is_active, User.role == "lecturer")
                     .values(id=User.id)).rowcount
    session = db.get(UserSession, session_id)
    if row != 1 or session is None or session.user_id != user_id or session.expires_at <= utc_now():
        raise HTTPException(401, "Sign in to continue.")
    return db.get(User, user_id)


def preferences_for(db: DbSession, lecturer_id: str) -> Preferences:
    saved = db.get(LecturerPreferences, lecturer_id)
    return Preferences.model_validate(saved) if saved else Preferences()


def get_unread(db: DbSession, lecturer_id: str) -> UnreadCount:
    return UnreadCount(unread=db.scalar(select(func.count()).select_from(LecturerNotification).where(
        LecturerNotification.lecturer_id == lecturer_id, LecturerNotification.read_at.is_(None),
    )))


@router.get("/notifications")
def list_notifications(
    db: DbSession, lecturer: Lecturer, unread: bool = False, category: Category | None = None,
    course_id: UUID | None = None, offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> NotificationPage:
    owner = lecturer.user.id
    scope = [LecturerNotification.lecturer_id == owner]
    if course_id is not None:
        scope.append(LecturerNotification.course_id == str(course_id))
    if category is not None:
        scope.append(LecturerNotification.category == category)
    if unread:
        scope.append(LecturerNotification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(LecturerNotification).where(*scope))
    rows = db.execute(select(LecturerNotification, Course.code).join(
        Course, (Course.id == LecturerNotification.course_id) & (Course.lecturer_id == owner),
    ).where(*scope).order_by(LecturerNotification.created_at.desc(), LecturerNotification.id.desc()).offset(offset).limit(limit))
    return NotificationPage(total=total, unread=get_unread(db, owner).unread, items=[
        NotificationItem(id=item.id, course_id=item.course_id, course_code=code, category=item.category,
                         title=item.title, href=item.href, created_at=item.created_at.replace(tzinfo=UTC),
                         read_at=item.read_at.replace(tzinfo=UTC) if item.read_at else None)
        for item, code in rows
    ])


@router.get("/notifications/unread-count")
def unread_count(db: DbSession, lecturer: Lecturer) -> UnreadCount:
    return get_unread(db, lecturer.user.id)


@router.post("/notifications/refresh")
def refresh_notifications(db: DbSession, lecturer: LecturerWrite) -> UnreadCount:
    owner = lock_account(db, lecturer).id
    refresh(db, owner, preferences_for(db, owner), utc_now())
    result = get_unread(db, owner)
    db.commit()
    return result


@router.post("/notifications/read-all")
def read_all(body: ReadAll, db: DbSession, lecturer: LecturerWrite) -> UnreadCount:
    owner = lock_account(db, lecturer).id
    statement = update(LecturerNotification).where(
        LecturerNotification.lecturer_id == owner, LecturerNotification.read_at.is_(None),
    )
    if body.before is not None:
        statement = statement.where(LecturerNotification.created_at <= body.before.astimezone(UTC).replace(tzinfo=None))
    db.execute(statement.values(read_at=utc_now()))
    result = get_unread(db, owner)
    db.commit()
    return result


@router.patch("/notifications/{notification_id}/read")
def mark_read(notification_id: UUID, db: DbSession, lecturer: LecturerWrite) -> UnreadCount:
    owner = lock_account(db, lecturer).id
    scope = (LecturerNotification.id == str(notification_id), LecturerNotification.lecturer_id == owner)
    if not db.scalar(select(LecturerNotification.id).where(*scope)):
        raise HTTPException(404, "Notification not found.")
    db.execute(update(LecturerNotification).where(*scope, LecturerNotification.read_at.is_(None)).values(read_at=utc_now()))
    result = get_unread(db, owner)
    db.commit()
    return result


@router.get("/preferences")
def get_preferences(db: DbSession, lecturer: Lecturer) -> Preferences:
    return preferences_for(db, lecturer.user.id)


@router.patch("/preferences")
def update_preferences(body: PreferenceChanges, db: DbSession, lecturer: LecturerWrite) -> Preferences:
    owner = lock_account(db, lecturer).id
    saved = db.get(LecturerPreferences, owner)
    if saved is None:
        saved = LecturerPreferences(lecturer_id=owner, **Preferences().model_dump())
        db.add(saved)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(saved, field, value)
    result = Preferences.model_validate(saved)
    db.commit()
    return result


@router.get("/profile")
def get_profile(lecturer: Lecturer) -> IdentityView:
    return IdentityView.model_validate(lecturer.user)


@router.patch("/profile")
def update_profile(body: ProfileChanges, db: DbSession, lecturer: LecturerWrite) -> IdentityView:
    user = lock_account(db, lecturer)
    user.display_name = body.display_name
    result = IdentityView.model_validate(user)
    db.commit()
    return result


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, request: Request, db: DbSession, lecturer: LecturerWrite) -> Response:
    current = body.current_password.get_secret_value()
    new = body.new_password.get_secret_value()
    if new != body.confirmation.get_secret_value():
        raise HTTPException(400, "The new passwords do not match.")
    if current == new or not new.strip():
        raise HTTPException(400, "Choose a different password with at least 12 characters.")
    expected = lecturer.user.password_hash
    with password_work():
        if not passwords.verify(current, expected):
            raise HTTPException(400, "Current password is incorrect.")
        new_hash = passwords.hash(new)
    user = lock_account(db, lecturer)
    if user.password_hash != expected:
        with password_work():
            if not passwords.verify(current, user.password_hash):
                raise HTTPException(400, "Current password is incorrect.")
    user.password_hash = new_hash
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE_NAME, httponly=True, samesite="lax",
        secure=request.app.state.settings.session_cookie_secure or request.url.scheme == "https",
    )
    return response
