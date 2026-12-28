"""FastAPI application. Run it from the backend folder: uvicorn app.main:app --reload"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from sqlalchemy.exc import OperationalError

from app.agents.calling_agent import CallNotAllowed, CustomerNotFound
from app.api.routes import router
from app.config.settings import get_settings
from app.database.seed import prepare_databases
from app.services.calls import CallClosed, CallFailed, CallNotFound, get_call_service
from app.services.handoffs import HandoffConflict, HandoffNotFound

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    prepare_databases()
    get_call_service()  # build the graph and the vector index before the first request
    yield


app = FastAPI(title="Voice AI Agent", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","),
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
app.include_router(router)

STATUS_FOR = {
    CustomerNotFound: 404, CallNotFound: 404, HandoffNotFound: 404,
    CallNotAllowed: 409, CallClosed: 409, HandoffConflict: 409, CallFailed: 500,
}


async def show_problem(_: Request, problem: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(problem)}, status_code=STATUS_FOR[type(problem)])


async def database_down(_: Request, problem: Exception) -> JSONResponse:
    logging.getLogger(__name__).error("Database not reachable: %s", problem)
    return JSONResponse({"detail": "A database is not reachable. Please check that PostgreSQL and MongoDB are running."},
                        status_code=503)


for error_type in STATUS_FOR:
    app.add_exception_handler(error_type, show_problem)
for error_type in (OperationalError, PyMongoError):
    app.add_exception_handler(error_type, database_down)
