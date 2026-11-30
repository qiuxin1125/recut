"""recut 后端入口：FastAPI + 静态媒体服务。

启动：cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000
"""
import os
import sys
from pathlib import Path

# 保证 `skills` 包可从 backend 根导入（routers 里 import skills.*）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import db, seed, tasks
from .config import MEDIA_DIR
from .routers import projects, shows

app = FastAPI(title="recut — 二创视频生产平台", version="0.1.0")

web_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
if extra_origin := os.environ.get("RECUT_WEB_ORIGIN"):
    web_origins.append(extra_origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=web_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(shows.router)
app.include_router(projects.router)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")


@app.on_event("startup")
def startup():
    db.init_db()
    seed.seed_all()
    tasks.recover_stale()


@app.get("/api/health")
def health():
    from skills.common.llm import get_llm
    from skills.common.tts import get_tts
    from skills.common.vectorstore import store_backend
    from skills.common.vision import get_tagger
    return {
        "status": "ok",
        "providers": {
            "llm": get_llm().provider,
            "vision": get_tagger().provider,
            "tts": get_tts().provider,
            "vector_store": store_backend(),
        },
    }
