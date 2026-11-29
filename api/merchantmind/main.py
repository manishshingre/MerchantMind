from typing import Annotated, Literal
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .database import get_engine
from .demo import router as demo_router
from .growth_workflow import router as workflow_router
from .insights import router as insights_router
from .localized_copy import router as copy_router
from .partner import router as partner_router
from .profiles import router as profile_router
from .research import router as research_router
from .scorecard import router as scorecard_router
from .demand_forecast import router as demand_forecast_router
from .partner_agent import router as agent_partner_router
from .csv_sync import start_sync, router as csv_sync_router
from .import_preview import router as import_preview_router
from .import_commit import router as import_commit_router


class Liveness(BaseModel):
    status: Literal["ok"]


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    database: Literal["ok", "unavailable"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop, worker = start_sync()
    yield
    stop.set()
    if worker:
        worker.join(timeout=5)


app = FastAPI(title="MerchantMind API", version="0.1.0", lifespan=lifespan)
app.include_router(csv_sync_router)
app.include_router(import_preview_router)
app.include_router(import_commit_router)
app.include_router(demo_router)
app.include_router(profile_router)
app.include_router(insights_router)
app.include_router(research_router)
app.include_router(workflow_router)
app.include_router(partner_router)
app.include_router(copy_router)
app.include_router(scorecard_router)
app.include_router(demand_forecast_router)
app.include_router(agent_partner_router)


@app.get("/api/v1/health/live", tags=["health"])
def liveness() -> Liveness:
    return Liveness(status="ok")


@app.get(
    "/api/v1/health/ready",
    tags=["health"],
    responses={503: {"model": Readiness, "description": "Database unavailable"}},
)
def readiness(response: Response, db: Annotated[Engine, Depends(get_engine)]) -> Readiness:
    try:
        with db.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Readiness(status="unavailable", database="unavailable")
    return Readiness(status="ready", database="ok")
