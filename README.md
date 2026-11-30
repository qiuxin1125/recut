# ✂️ recut — 二创视频生产平台

> 从「剧名 + 创意角度」到「可发布初剪稿」的 AI 流水线。
> 从创意起点串起 **脚本生成 → 镜头匹配 → 配音 → 剪辑导出** 的工作流原型。请使用自制或获授权的素材。

```
创意：「用合成画面讲一个观察练习」
   │
   ▼
┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐
│ script-  │ → │ shot-    │ → │ tts-     │ → │ video-   │ → │ 1080p MP4│
│ gen      │   │ search   │   │ synth    │   │ assemble │   │ +SRT+工程 │
└──────────┘   └──────────┘   └──────────┘   └──────────┘   └──────────┘
带[[卡点]]脚本    Top5候选镜头     3音色配音      FFmpeg合成
                     ▲
               ┌──────────┐
               │ pull-and-│  ← 剧集视频（转场切分 + 多模态打标 + 向量入库）
               │ tag      │
               └──────────┘
```

## 快速开始

依赖：Python 3.11、Node.js 20.9+、FFmpeg 6+（macOS：`brew install ffmpeg python@3.11`）

```bash
# 1. 后端
python3.11 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000

# 2. 前端（新终端）
cd frontend && npm ci && npm run dev   # → http://localhost:3000

# 3.（可选）从仓库根目录进入 backend，用合成素材跑五步离线自检
cd backend && ../.venv/bin/python tests/test_pipeline_e2e.py

# 在 backend 目录检查镜头时长分配、切分和字幕
../.venv/bin/python -m unittest discover -s tests -p test_editing.py
```

**无需任何 API Key 即可自检。** 自检强制离线，结果写入单独的临时目录并打印路径。没有可用语音时，自检使用显式的测试音轨检查合成。日常使用可逐段导入自己的录音。参见 [ADR 0001](docs/decisions/0001-offline-fallback-providers.md)。
配置真实 AI：复制 `.env.example` 为 `.env`，填入 Claude / 豆包方舟 / 火山 TTS 的 Key 即自动切换。

## 使用流程（MVP 闭环）

首次打开后，点「打开剪辑示例」即可用两个色块镜头和一条合成提示音试剪。两段源画面按红、蓝排列，示例工程已选成蓝、红。可调换顺序、试看原片，以及导出 MP4 和 SRT。示例由本地 FFmpeg 生成。

在创作工作台可以对照「卡点描述」「检索候选」「已选镜头」。候选不合适时可换一组，或点「从片库挑选」浏览这份项目的素材。未标注的镜头也可以原声试看和直接选用。用「前移」「后移」调顺序，渲染会在每段旁白时长内分配所有已选镜头。

1. **选片库**：新建片库并上传自己的视频，点「切分镜头」。未配置视觉服务时，给切出的缩略图补上具体描述。保存后可用脚本里的相同关键词检索。云端视觉和语义检索是可选路径。
2. **新建项目**：三步向导 —— 选剧目 → 选范式（5 种内置）→ 输入创意角度（≤100 字）
3. **创作工作台**：
   - ✨ 脚本：直接写旁白，或按范式生成钩子、正文和收尾。用空行分段，用 `[[卡点描述]]` 搜索镜头。
   - 🎯 匹配镜头：每个卡点召回 Top5 候选，单击选中/「再来一组」换一批
   - 🎙 配音：逐段导入 MP3、WAV、M4A 或 WebM，试听后可替换。配置云语音可选择音色。macOS 可使用系统语音。全文自动配音会保留已导入的录音。
   - ▶ 预览 720p / ⬇ 导出 1080p + SRT 字幕 + 工程 JSON。长段字幕会分成多条，按旁白时长分配时间点。
4. 产物在 `data/media/renders/`，可直接发布

## Skill CLI（全部可独立调用）

```bash
cd backend
../.venv/bin/python -m skills.pull_and_tag    --video ep1.mp4 --episode-id 1
../.venv/bin/python -m skills.script_gen      --show-id 1 --template drama_recap --angle "按镜头介绍调色步骤"
../.venv/bin/python -m skills.shot_search     --show-id 1 --query "主角第一次愤怒的特写"
../.venv/bin/python -m skills.tts_synth       --text "大家好" --voice male_calm
../.venv/bin/python -m skills.video_assemble  --project-id 1 --mode export
```

## 技术栈与项目结构

| 层 | 选型 |
|---|---|
| 前端 | Next.js 16 + TypeScript + Tailwind |
| 后端 | Python 3.11 + FastAPI + SQLite + 线程池任务队列 |
| AI | Claude（脚本）/ 豆包视觉（打标）/ 豆包 TTS / 豆包 Embedding，全部支持离线降级 |
| 向量库 | Chroma（可选）→ 内置 SimpleVectorStore 兜底 |
| 视频 | FFmpeg（转场检测 / 抽帧 / 剪辑 / 合成 / 字幕） |

```
backend/app/        FastAPI（routers / tasks / db / seed）
backend/skills/     5 个 AI Skill + common provider 层（llm/vision/tts/embeddings/vectorstore/ffmpeg）
backend/tests/      端到端管线测试（含示例视频生成器）
frontend/app/       /（工作台+向导） /library（选片库） /knowledge（知识库） /studio/[id]（双栏 IDE）
data/templates/     5 种二创范式 Markdown
docs/               架构决策记录（ADR）
```

更多见[架构决策记录](docs/decisions/)。

## 已知边界

- MVP 仅支持 P0 场景「剧情解说」
- 离线模板脚本需要人工改写。离线镜头检索只返回描述有词语命中的候选。设置 `RECUT_TTS=manual` 可关闭自动配音，逐段导入录音。
- 请使用有权处理及分享的素材。发布视频前逐项确认画面、音轨及字幕的来源和授权。
