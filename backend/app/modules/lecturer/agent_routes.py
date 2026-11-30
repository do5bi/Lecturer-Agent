from typing import Annotated
from uuid import UUID

from anyio import from_thread
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import delete, select, update

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.core.identity import utc_now
from app.integrations.lecturer_agent import ProviderStatus
from app.modules.lecturer.agent_models import AgentConversation
from app.modules.lecturer.agent_schemas import AgentWorkspace, AskAgent, ConversationDetail, ConversationTitle, ConversationView, TurnView
from app.modules.lecturer.agent_service import history, provider_mode, provider_status, send_turn
from app.modules.lecturer.course_routes import owned_course


router = APIRouter(prefix="/lecturer-agent", tags=["Central Lecturer Agent"])
THREADS = "/courses/{course_id}/conversations"
THREAD = THREADS + "/{conversation_id}"


def in_course(course, conversation_id=None):
    criteria = [AgentConversation.course_id == course.id, AgentConversation.lecturer_id == course.lecturer_id]
    if conversation_id is not None:
        criteria.append(AgentConversation.id == str(conversation_id))
    return criteria


def get_conversation(db, course, conversation_id):
    thread = db.scalar(select(AgentConversation).where(*in_course(course, conversation_id)))
    if thread is None:
        raise HTTPException(404, "Conversation not found.")
    return thread


@router.get("/courses/{course_id}/status", response_model=ProviderStatus)
def readiness(course_id: UUID, db: DbSession, lecturer: Lecturer, request: Request):
    owned_course(db, course_id, lecturer.user.id)
    return from_thread.run(provider_status, request.app.state.lecturer_provider)


@router.get(THREADS, response_model=AgentWorkspace)
def list_conversations(course_id: UUID, db: DbSession, lecturer: Lecturer, request: Request,
                       offset: Annotated[int, Query(ge=0)] = 0):
    course = owned_course(db, course_id, lecturer.user.id)
    threads = db.scalars(select(AgentConversation).where(*in_course(course))
                         .order_by(AgentConversation.updated_at.desc(), AgentConversation.id).offset(offset).limit(41)).all()
    return AgentWorkspace(provider=provider_mode(request.app.state.lecturer_provider), conversations=threads[:40],
                          next_offset=offset + 40 if len(threads) > 40 else None)


@router.post(THREADS, response_model=ConversationView, status_code=201)
def create_conversation(course_id: UUID, body: ConversationTitle, db: DbSession, lecturer: LecturerWrite):
    course = owned_course(db, course_id, lecturer.user.id)
    thread = AgentConversation(course_id=course.id, lecturer_id=lecturer.user.id, title=body.title)
    db.add(thread)
    db.commit()
    return thread


@router.get(THREAD, response_model=ConversationDetail)
def conversation_history(course_id: UUID, conversation_id: UUID, db: DbSession, lecturer: Lecturer,
                         before: Annotated[int | None, Query(ge=1)] = None):
    course = owned_course(db, course_id, lecturer.user.id)
    return history(db, get_conversation(db, course, conversation_id), before, 30)


@router.patch(THREAD, response_model=ConversationView)
def rename_conversation(course_id: UUID, conversation_id: UUID, body: ConversationTitle, db: DbSession, lecturer: LecturerWrite):
    course = owned_course(db, course_id, lecturer.user.id)
    thread = db.scalar(update(AgentConversation).where(*in_course(course, conversation_id))
                       .values(title=body.title, updated_at=utc_now()).returning(AgentConversation))
    if thread is None:
        raise HTTPException(404, "Conversation not found.")
    db.commit()
    return thread


@router.delete(THREAD, status_code=204)
def delete_conversation(course_id: UUID, conversation_id: UUID, db: DbSession, lecturer: LecturerWrite):
    course = owned_course(db, course_id, lecturer.user.id)
    if db.execute(delete(AgentConversation).where(*in_course(course, conversation_id))).rowcount != 1:
        raise HTTPException(404, "Conversation not found.")
    db.commit()
    return Response(status_code=204)


@router.post(THREAD + "/messages", response_model=TurnView, status_code=201)
def post_message(course_id: UUID, conversation_id: UUID, body: AskAgent, db: DbSession, lecturer: LecturerWrite, request: Request):
    course = owned_course(db, course_id, lecturer.user.id)
    thread = get_conversation(db, course, conversation_id)
    return send_turn(db, course, thread, body, request.app.state.material_storage,
                     request.app.state.lecturer_provider, request.is_disconnected)
