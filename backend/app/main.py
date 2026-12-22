from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.core.config import Settings
from app.core.database import build_engine
from app.integrations.lecturer_agent import LecturerAgentProvider, MockLecturerAgentProvider
from app.integrations.ollama import OllamaLecturerAgentProvider
from app.integrations.student_ollama import OllamaStudentProvider
from app.modules.ai_agent.contracts import StudentAgentContracts
from app.modules.ai_agent.provider import MockStudentProvider, StudentProvider
from app.modules.ai_agent.routes import router as student_agent_router
from app.modules.analytics.routes import router as analytics_router, student_router as analytics_student_router
from app.modules.lecturer.agent_routes import AgentRequests, router as agent_router
from app.modules.lecturer.course_routes import router as course_router
from app.modules.lecturer.enrollment_routes import router as enrollment_router
from app.modules.lecturer.material_routes import router as material_router
from app.modules.lecturer.material_storage import LocalMaterialStorage
from app.modules.lecturer.mission_routes import router as mission_router
from app.modules.lecturer.policy_routes import router as policy_router
from app.modules.lecturer.recommendation_routes import router as recommendation_router
from app.modules.lecturer.workspace_routes import router as workspace_router
from app.modules.student.routes import router as student_router
from app.modules.student.agent_context import material_grants, resolve_activity
from app.modules.student.check_questions import pick_check_question


def create_app(
    settings: Settings | None = None,
    *,
    lecturer_provider: LecturerAgentProvider | None = None,
    student_provider: StudentProvider | None = None,
    student_contracts: StudentAgentContracts | None = None,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = build_engine(settings.database_url)
        application.state.engine = engine
        try:
            yield
        finally:
            engine.dispose()

    application = FastAPI(
        title="Lecturer Agent API",
        summary="Shared identity, Lecturer Management and Student Learning",
        version="0.4.4",
        openapi_url="/api/v1/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.agent_requests = AgentRequests()
    application.state.lecturer_provider = lecturer_provider
    if lecturer_provider is None and settings.ai_provider == "mock":
        application.state.lecturer_provider = MockLecturerAgentProvider()
    elif lecturer_provider is None and settings.ai_provider == "ollama":
        application.state.lecturer_provider = OllamaLecturerAgentProvider(settings)
    if student_contracts is None:
        student_contracts = (
            StudentAgentContracts(demo=True) if settings.student_agent_demo
            else StudentAgentContracts(resolve_activity=resolve_activity, material_grants=material_grants,
                                  check_question=pick_check_question)
        )
    application.state.student_contracts = student_contracts
    if student_provider is None and settings.ai_provider == "mock":
        student_provider = MockStudentProvider()
    elif student_provider is None and settings.ai_provider == "ollama":
        exchange = application.state.lecturer_provider
        if not isinstance(exchange, OllamaLecturerAgentProvider):
            exchange = OllamaLecturerAgentProvider(settings)
        if settings.student_ollama_model is not None:
            exchange = exchange.for_model(settings.student_ollama_model)
        student_provider = OllamaStudentProvider(exchange)
    application.state.student_provider = student_provider
    application.state.material_storage = LocalMaterialStorage.from_setting(settings.material_storage_dir)

    @application.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Validation errors should never echo passwords, session data, or request bodies.
        errors = [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
            for item in exc.errors()
        ]
        return JSONResponse({"detail": errors}, status_code=422)

    @application.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith((
            "/api/v1/auth/", "/api/v1/courses", "/api/v1/materials", "/api/v1/enrollments",
            "/api/v1/missions", "/api/v1/academic-policies", "/api/v1/lecturer-agent",
            "/api/v1/lecturer-workspace", "/api/v1/analytics", "/api/v1/student/",
        )):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Allow full valid JSON fields even when clients escape supplementary Unicode.
    for json_router in (auth_router, course_router, enrollment_router, mission_router, policy_router,
                        recommendation_router, agent_router, workspace_router, student_router, student_agent_router,
                        analytics_router, analytics_student_router):
        application.include_router(json_router, prefix="/api/v1", max_body_size=256 * 1024)
    # Material writes use a separate authenticated streaming limit for multipart data.
    application.include_router(material_router, prefix="/api/v1")
    application.include_router(health_router, prefix="/api/v1")
    return application


app = create_app()
