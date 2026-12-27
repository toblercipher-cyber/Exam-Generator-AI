"""FastAPI entrypoint: CORS for the Next.js frontend + PostgresSaver-backed LangGraph."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres import PostgresSaver

from app.api.routes import router
from app.core.config import get_settings
from app.graph.workflow import build_graph

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.require("database_url")
    with PostgresSaver.from_conn_string(settings.database_url) as checkpointer:
        checkpointer.setup()  # Creates LangGraph checkpoint tables only if missing
        app.state.graph = build_graph(checkpointer)
        yield


app = FastAPI(title="AI Exam Paper Generator", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
