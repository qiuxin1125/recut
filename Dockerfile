# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS web
WORKDIR /app/frontend
COPY frontend/package*.json .
RUN npm ci --no-audit --no-fund
COPY frontend .
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_API_BASE=""
COPY <<'JS' next.config.mjs
export default {
  output: "standalone",
  async rewrites() {
    return [
      { source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" },
      { source: "/media/:path*", destination: "http://127.0.0.1:8000/media/:path*" }
    ];
  }
};
JS
COPY <<'JS' adapt-demo.mjs
import { readFileSync, writeFileSync } from "node:fs";
const layout = "app/layout.tsx";
const banner = '<p className="card mb-4 text-sm text-zinc-300">公开剪辑演示 · 打开示例，调整两个镜头的顺序，再预览或导出。使用内置素材与提示音，每位访客有独立的示例项目。</p>';
writeFileSync(layout, readFileSync(layout, "utf8").replace("{children}</main>", banner + "{children}</main>"));
const home = "app/page.tsx";
writeFileSync(home, readFileSync(home, "utf8")
  .replace("用自己的素材写脚本、选镜头并导出初剪。", "试试两段镜头如何重新排序并导出成片。")
  .replace("先把自己的视频加到选片库，再创建第一条初剪。", "点「打开剪辑示例」，开始体验。")
  .replace('className="btn-primary shrink-0" disabled={!!loadError}', 'hidden style={{ display: "none" }} disabled={!!loadError}'));
JS
RUN node adapt-demo.mjs && npm run build

FROM node:22-bookworm-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg python3 python3-venv ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/venv
COPY backend/requirements.txt .
RUN /opt/venv/bin/pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY data/templates data/templates
COPY --chown=10001 --from=web /app/frontend/.next/standalone /app/web
COPY --chown=10001 --from=web /app/frontend/.next/static /app/web/.next/static
ENV RECUT_OFFLINE=1 RECUT_DATA_DIR=/tmp/recut-demo NEXT_TELEMETRY_DISABLED=1 PYTHONDONTWRITEBYTECODE=1
COPY <<'PY' backend/public_demo.py
import asyncio
import json
import re
import secrets
from threading import Lock

from fastapi import Request
from fastapi.responses import JSONResponse

from app import db, demo
from skills.common import ffmpeg_utils as ff
from app.main import app

COOKIE = "recut_demo"
sessions: dict[str, int] = {}
session_lock = Lock()
MAX_DEMOS = 128
MAX_EXPORTS = 8
export_lock = asyncio.Lock()

# One small Render instance can comfortably encode a sample at a time.
run_ffmpeg = ff.run

def run_with_limited_threads(args, timeout=1800):
    if args[0] == ff.FFMPEG:
        args = [args[0], "-filter_threads", "1", "-filter_complex_threads", "1",
                *args[1:-1], "-threads", "1", args[-1]]
    return run_ffmpeg(args, min(timeout, 90))

ff.run = run_with_limited_threads

def failure(message, status):
    return JSONResponse({"detail": message}, status_code=status)

def visitor_demo(request):
    cookie = request.cookies.get(COOKIE, "")
    with session_lock:
        project = sessions.get(cookie)
        if project is not None:
            return JSONResponse({"id": project})
        if len(sessions) >= MAX_DEMOS:
            return failure("演示席位暂满，请稍后再试。", 503)
        template_id = demo.open_project()
        with db.tx() as conn:
            project = conn.execute(
                """INSERT INTO project(name,show_id,template_id,creative_angle,script_md)
                   SELECT name,show_id,template_id,creative_angle,script_md FROM project WHERE id=?""",
                (template_id,),
            ).lastrowid
            conn.execute(
                """INSERT INTO script_seg(project_id,seq,section,text,cue_text,picked_shot_ids,
                          audio_path,audio_duration,voice)
                    SELECT ?,seq,section,text,cue_text,picked_shot_ids,audio_path,audio_duration,voice
                    FROM script_seg WHERE project_id=?""", (project, template_id),
            )
        cookie = secrets.token_hex(16)
        sessions[cookie] = project
    response = JSONResponse({"id": project})
    response.set_cookie(COOKIE, cookie, httponly=True, secure=True, samesite="lax")
    return response

def owns_segment(segment_id, project):
    row = db.query_one("SELECT project_id FROM script_seg WHERE id=?", (segment_id,))
    return bool(row and row["project_id"] == project)

def owns_task(task_id, project):
    row = db.query_one("SELECT payload_json FROM task WHERE id=?", (task_id,))
    return bool(row and json.loads(row["payload_json"]).get("project_id") == project)

@app.middleware("http")
async def restrict_public_demo(request: Request, call_next):
    path, method = request.url.path, request.method
    project = sessions.get(request.cookies.get(COOKIE, ""))
    length = request.headers.get("content-length", "0")
    if not length.isdecimal() or int(length) > 16000:
        return failure("公开演示仅使用内置素材。", 413)

    if path == "/api/demo" and method == "POST":
        return visitor_demo(request)
    if path == "/api/projects" and method == "GET":
        return JSONResponse(db.query(
            """SELECT p.*, s.title AS show_title, 1 AS segment_count
                 FROM project p JOIN show s ON p.show_id=s.id WHERE p.id=?""", (project,)
        ))
    if method in {"GET", "HEAD"} and (
        path in {"/api/health", "/api/templates", "/api/shows"}
        or re.fullmatch(r"/api/(?:shows/\d+(?:/shots)?|episodes/\d+/(?:source|shots))", path)
        or re.fullmatch(r"/media/(?:uploads|frames|audio)/two-color-cuts-v1(?:-red|-blue)?\.(?:mp4|jpg|wav)", path)
    ):
        return await call_next(request)
    if project is not None:
        if path == f"/api/projects/{project}" and method == "GET":
            return await call_next(request)
        if path == f"/api/projects/{project}/render" and method == "POST":
            async with export_lock:
                prior = db.query_one(
                    """SELECT count(CASE WHEN json_extract(payload_json,'$.project_id')=? THEN 1 END) AS total,
                              count(CASE WHEN status IN ('queued','running') THEN 1 END) AS busy
                       FROM task WHERE kind='render'""", (project,),
                )
                if prior["total"] >= MAX_EXPORTS or prior["busy"]:
                    return failure("请等待当前导出完成。每个会话可体验 8 次导出。", 429)
                return await call_next(request)
        if seg := re.fullmatch(r"/api/segments/(\d+)(/match)?", path):
            if (method == ("POST" if seg[2] else "PUT")) and owns_segment(int(seg[1]), project):
                return await call_next(request)
        if task := re.fullmatch(r"/api/tasks/([a-f0-9]{12})", path):
            if method == "GET" and owns_task(task[1], project):
                return await call_next(request)
        if method in {"GET", "HEAD"} and re.fullmatch(
            rf"/media/renders/p{project}_(?:preview|export)_\d+\.(?:mp4|srt|project\.json)", path
        ):
            return await call_next(request)
    return failure("公开版请使用「打开剪辑示例」，体验内置镜头重排与导出。", 403)
PY
COPY <<'SH' /app/start-demo.sh
#!/bin/sh
set -eu
cd /app/backend
/opt/venv/bin/uvicorn public_demo:app --host 127.0.0.1 --port 8000 &
api_pid=$!
trap 'kill "$api_pid" "${web_pid:-}" 2>/dev/null || true' INT TERM EXIT
cd /app/web
HOSTNAME=0.0.0.0 PORT="${PORT:-10000}" NODE_OPTIONS=--max-old-space-size=224 node server.js &
web_pid=$!
wait "$web_pid"
SH
USER 10001
CMD ["sh", "/app/start-demo.sh"]
