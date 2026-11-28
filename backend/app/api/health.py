import logging
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


router = APIRouter(tags=["System"])
logger = logging.getLogger(__name__)


class Healthy(BaseModel):
    status: Literal["ok"] = "ok"
    database: Literal["reachable"] = "reachable"


class Unhealthy(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    database: Literal["unreachable"] = "unreachable"


@router.get("/health", response_model=Healthy, responses={503: {"model": Unhealthy}})
def health(request: Request) -> Healthy | JSONResponse:
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError:
        logger.warning("Database health check failed")
        return JSONResponse(status_code=503, content=Unhealthy().model_dump())

    return Healthy()
