# ADR 0002：任务队列用进程内线程池替代 RQ/Redis（MVP 阶段）

日期：2026-06-11 ｜ 状态：已采纳（偏离 PRD §6.1，已评估）

## 背景

PRD 选型 RQ（Redis Queue）。但 MVP 是单机单用户场景，引入 Redis 增加一项常驻服务依赖；本机未装 Redis 时后端无法启动。

## 决策

`backend/app/tasks.py` 实现 `TaskQueue`：

- `ThreadPoolExecutor(max_workers=2)` 执行长任务（拉片打标、渲染导出）
- 任务状态/进度持久化到 SQLite `task` 表，API 通过 `GET /api/tasks/{id}` 轮询
- 接口签名（submit / progress callback / status 机）与 RQ 语义对齐，后续要扩容多 worker 时可平替为 RQ，不影响调用方

## 后果

- ✅ 零额外基础设施，`uvicorn` 一条命令起后端
- ⚠️ 任务不能跨进程恢复：后端重启时将 running 任务标记为 failed（启动时清理）
- ⚠️ FFmpeg/打标是 CPU/IO 密集，线程池足够；若未来多用户并发，按 ADR 升级 RQ
