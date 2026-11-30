"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ShotPreview } from "@/app/_components/shot-preview";
import {
  api, mediaUrl, pollTask, Episode, Project, Segment, ShotReference, STATUS_LABEL, Task, VOICES,
} from "@/lib/api";

const SECTION_LABEL: Record<string, string> = { hook: "钩子", body: "正文", ending: "收尾" };

export default function StudioPage() {
  const { id } = useParams<{ id: string }>();
  const pid = Number(id);
  const [project, setProject] = useState<Project | null>(null);
  const [script, setScript] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState("");
  const [task, setTask] = useState<Task | null>(null);
  const [voice, setVoice] = useState("male_calm");
  const [speed, setSpeed] = useState(1.0);
  const [ttsProvider, setTtsProvider] = useState<string>();
  const [error, setError] = useState("");

  const loadProject = useCallback((p: Project) => {
    setProject(p);
    setScript(p.script_md ?? "");
    setDirty(false);
  }, []);

  useEffect(() => {
    let current = true;
    api.project(pid).then(p => { if (current) loadProject(p); })
      .catch(e => { if (current) setError(e.message); });
    return () => { current = false; };
  }, [pid, loadProject]);
  useEffect(() => { api.health().then(data => setTtsProvider(data.providers.tts)).catch(() => {}); }, []);

  async function reload() {
    loadProject(await api.project(pid));
  }

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label);
    setError("");
    try { await fn(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(""); setTask(null); }
  }

  async function runTask(label: string, start: () => Promise<{ task_id: string }>) {
    await run(label, async () => {
      const { task_id } = await start();
      const t = await pollTask(task_id, setTask);
      if (t.status === "failed") throw new Error(t.error ?? "任务失败");
      await reload();
    });
  }

  if (!project) {
    return <div className="py-20 text-center text-zinc-500">{error || "加载中..."}</div>;
  }

  const chars = script.replace(/\s|\[\[.+?\]\]/g, "").length;
  const estMin = chars / 180; // 解说密度 180 字/分钟
  const latestRender = project.exports[0];
  const allVoiced = project.segments.length > 0 && project.segments.every((s) => s.audio_path);
  const anyPicked = project.segments.some((s) => s.picked_shot_ids.length > 0);
  const automaticVoice = ttsProvider !== "unavailable";

  return (
    <div className="-mx-4 -my-4 flex flex-col md:-mx-8 md:-my-6 xl:h-screen">
      {/* 顶栏 */}
      <header className="flex flex-wrap items-center gap-3 border-b border-[var(--border)] bg-[var(--panel)] px-4 py-3 md:px-6">
        <div className="min-w-0">
          <div className="truncate font-semibold">{project.name}</div>
          <div className="truncate text-xs text-zinc-500">
            《{project.show?.title}》 · 💡 {project.creative_angle}
          </div>
        </div>
        <span className="badge bg-zinc-800 text-zinc-300">{STATUS_LABEL[project.status]}</span>
        <span className="ml-auto whitespace-nowrap text-xs text-zinc-500">
          {chars} 字 ≈ {estMin.toFixed(1)} 分钟
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-ghost" disabled={dirty || !!busy}
            onClick={() => {
              if (project.script_md && !window.confirm("重新生成会替换当前脚本、已选镜头和配音，要继续吗？")) return;
              void run("script", async () => { await api.generateScript(pid); await reload(); });
            }}>
            {busy === "script" ? "生成中..." : project.script_md ? "↻ 重新生成脚本" : "✨ 生成脚本"}
          </button>
          <button className="btn-ghost" disabled={!dirty || !!busy}
            onClick={() => run("save", async () => { await api.saveScript(pid, script); await reload(); })}>
            {busy === "save" ? "保存中..." : "保存脚本"}
          </button>
          <button className="btn-ghost" disabled={!project.segments.length || dirty || !!busy}
            onClick={() => run("match", async () => { await api.matchAll(pid); await reload(); })}>
            {busy === "match" ? "检索中..." : "🎯 匹配镜头"}
          </button>
          {ttsProvider !== "say" && automaticVoice && <select aria-label="配音音色" className="input w-28 py-1.5" value={voice} onChange={(e) => setVoice(e.target.value)}>
            {VOICES.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>}
          {automaticVoice && <select aria-label="配音语速" className="input w-20 py-1.5" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {[0.8, 0.9, 1.0, 1.1, 1.2].map((s) => <option key={s} value={s}>{s}x</option>)}
          </select>}
          {automaticVoice && <button className="btn-ghost" disabled={!project.segments.length || dirty || !!busy}
            onClick={() => runTask("tts", () => api.ttsAll(pid, voice, speed))}>
            {busy === "tts" ? "配音中..." : "🎙 全文配音"}
          </button>}
          <button className="btn-primary" disabled={!allVoiced || !anyPicked || dirty || !!busy}
            title={!allVoiced ? "请先完成全部配音" : !anyPicked ? "请先选择镜头" : ""}
            onClick={() => runTask("preview", () => api.render(pid, "preview"))}>
            {busy === "preview" ? "合成中..." : "▶ 预览 720p"}
          </button>
          <button className="btn-primary" disabled={!allVoiced || !anyPicked || dirty || !!busy}
            onClick={() => runTask("export", () => api.render(pid, "export"))}>
            {busy === "export" ? "导出中..." : "⬇ 导出 1080p"}
          </button>
        </div>
      </header>

      {/* 任务进度 / 错误 */}
      {(task || error) && (
        <div className="border-b border-[var(--border)] bg-zinc-900/80 px-6 py-2 text-xs">
          {error ? (
            <span className="text-red-400">❌ {error}</span>
          ) : task && (
            <span className="flex items-center gap-3 text-amber-300">
              <span className="h-1.5 w-48 overflow-hidden rounded bg-zinc-800">
                <span className="block h-full bg-amber-500 transition-all"
                  style={{ width: `${Math.round((task.progress ?? 0) * 100)}%` }} />
              </span>
              {Math.round((task.progress ?? 0) * 100)}% {task.message}
            </span>
          )}
        </div>
      )}

      {/* 双栏主体 */}
      <div className="flex min-h-0 flex-1 flex-col xl:flex-row">
        <div className="flex min-w-0 flex-col border-[var(--border)] xl:w-1/2 xl:border-r">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm text-zinc-400">
            <label htmlFor="script-editor">脚本编辑器</label>
            <span id="script-guide"><code className="text-amber-500">[[卡点描述]]</code> 标记镜头，每段用空行隔开</span>
            {dirty && <span className="text-amber-400">● 未保存</span>}
          </div>
          <textarea id="script-editor" aria-describedby="script-guide" spellCheck={false}
            className="mx-4 mb-3 min-h-56 flex-1 rounded-lg border border-[var(--border)] bg-zinc-950 p-4 font-mono text-sm leading-7 text-zinc-100 focus:outline focus:outline-amber-500 xl:resize-none"
            placeholder="从一句旁白开始。[[输入想找的镜头]]"
            value={script} readOnly={!!busy}
            onChange={event => { setScript(event.target.value); setDirty(true); }} />
        </div>

        {/* 右：镜头匹配 + 配音 */}
        <div className="flex min-w-0 flex-col px-4 py-3 xl:w-1/2 xl:overflow-y-auto">
          {!automaticVoice && project.segments.length > 0 && <p className="mb-3 text-sm text-zinc-300">
            给每一段导入自己的录音，即可预览并导出成片。
          </p>}
          {project.segments.length === 0 ? (
            <div className="py-20 text-center text-sm text-zinc-600">
              写下并保存第一段旁白，或点击「生成脚本」获取范式草稿。
            </div>
          ) : (
            project.segments.map((seg) => (
              <SegmentCard key={seg.id} seg={seg} showId={project.show_id} voice={voice} speed={speed} automaticVoice={automaticVoice}
                disabled={!!busy} dirty={dirty} onChanged={(updated) =>
                  setProject((p) => p && ({
                    ...p, segments: p.segments.map((s) => s.id === updated.id ? updated : s),
                  }))
                } />
            ))
          )}

          {/* 成片预览 */}
          {latestRender && (
            <div className="card mt-2">
              <div className="mb-2 flex items-center justify-between text-sm">
                <span className="font-medium">
                  🎞 最新成片 · {latestRender.kind === "preview" ? "预览" : "导出"} {latestRender.resolution}
                  <span className="ml-2 text-xs text-zinc-500">{latestRender.duration_sec.toFixed(1)}s</span>
                </span>
                <span className="flex gap-3 text-xs">
                  <a className="text-amber-400 hover:underline" href={mediaUrl(latestRender.output_path)} download>下载 MP4</a>
                  <a className="text-amber-400 hover:underline" href={mediaUrl(latestRender.srt_path)} download>SRT 字幕</a>
                </span>
              </div>
              <video controls className="w-full rounded-lg" src={mediaUrl(latestRender.output_path)} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function SegmentCard({ seg, showId, voice, speed, automaticVoice, disabled, dirty, onChanged }: {
  seg: Segment; showId: number; voice: string; speed: number; disabled: boolean; dirty: boolean;
  automaticVoice: boolean;
  onChanged: (segment: Segment) => void;
}) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [browsing, setBrowsing] = useState(false);
  const [previewShot, setPreviewShot] = useState<ShotReference>();
  const recordingInput = useRef<HTMLInputElement>(null);

  async function act(label: string, fn: () => Promise<Segment>) {
    setBusy(label);
    setError("");
    try { onChanged(await fn()); } catch (e) { setError((e as Error).message); }
    finally { setBusy(""); }
  }

  function togglePick(shotId: number) {
    const picked = seg.picked_shot_ids.includes(shotId)
      ? seg.picked_shot_ids.filter((x) => x !== shotId)
      : [...seg.picked_shot_ids, shotId];
    act("pick", () => api.updateSegment(seg.id, { picked_shot_ids: picked }));
  }

  function moveShot(index: number, direction: number) {
    const picked = [...seg.picked_shot_ids];
    [picked[index], picked[index + direction]] = [picked[index + direction], picked[index]];
    void act("pick", () => api.updateSegment(seg.id, { picked_shot_ids: picked }));
  }

  return (
    <div className="card mb-3">
      <div className="flex items-start gap-2">
        <span className={`badge shrink-0 ${
          seg.section === "hook" ? "bg-rose-950/60 text-rose-300"
          : seg.section === "ending" ? "bg-blue-950/60 text-blue-300"
          : "bg-zinc-800 text-zinc-400"}`}>
          {SECTION_LABEL[seg.section] ?? seg.section} {seg.seq + 1}
        </span>
        <p className="text-sm leading-6 text-zinc-300">{seg.text}</p>
      </div>

      {seg.cue_text && (
        <div className="mt-2 text-xs text-amber-400">
          🎯 卡点：[[{seg.cue_text}]]
        </div>
      )}

      {seg.picked_shot_ids.length > 0 && (
        <div className="mt-2 text-xs text-zinc-300">
          <p className="font-medium">已选镜头 · 按成片顺序</p>
          <ol className="mt-1 space-y-1">
            {seg.picked_shot_ids.map((id, index) => {
              const shot = seg.selected_shots.find((item) => item.shot_id === id);
              return <li key={id} className="flex flex-wrap items-center gap-2">
                <span>{shot
                  ? `EP${shot.episode_no ?? "?"} · ${shot.start.toFixed(1)}–${shot.end.toFixed(1)}s · ${shot.description}`
                  : `镜头 #${id} 已不可用`}</span>
                {shot?.episode_id && <button className="btn-ghost px-2 py-1" onClick={() => setPreviewShot(shot)}>试看</button>}
                {seg.picked_shot_ids.length > 1 && <>
                  <button className="btn-ghost px-2 py-1" aria-label={`镜头 ${index + 1} 前移`}
                    disabled={disabled || !!busy || index === 0} onClick={() => moveShot(index, -1)}>前移</button>
                  <button className="btn-ghost px-2 py-1" aria-label={`镜头 ${index + 1} 后移`}
                    disabled={disabled || !!busy || index === seg.picked_shot_ids.length - 1} onClick={() => moveShot(index, 1)}>后移</button>
                </>}
                <button className="btn-ghost shrink-0 px-2 py-1"
                  disabled={disabled || !!busy} onClick={() => togglePick(id)}>取消选择</button>
              </li>;
            })}
          </ol>
        </div>
      )}

      {seg.candidates.length > 0 && (
        <div className="mt-2 flex gap-2 overflow-x-auto pb-1" aria-label="检索候选镜头">
          {seg.candidates.map((c, index) => {
            const picked = seg.picked_shot_ids.includes(c.shot_id);
            return (
              <div key={c.shot_id} className="w-36 shrink-0">
              <button onClick={() => togglePick(c.shot_id)}
                disabled={disabled || !!busy} aria-pressed={picked}
                className={`relative w-full overflow-hidden rounded-lg border text-left transition ${
                  picked ? "border-amber-500 ring-1 ring-amber-500" : "border-[var(--border)] hover:border-zinc-500"}`}
                title={c.description}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={mediaUrl(c.thumb_path)} alt="" className="h-20 w-full object-cover" />
                {picked && (
                  <span className="absolute right-1 top-1 rounded-full bg-amber-500 px-1.5 text-xs font-bold text-black">✓</span>
                )}
                <div className="px-1.5 py-1 text-[10px] leading-4 text-zinc-500">
                  候选 {index + 1} · EP{c.episode_no ?? "?"} · {c.start.toFixed(1)}–{c.end.toFixed(1)}s
                  {c.reason && <span className="block">{c.reason}</span>}
                  <div className="line-clamp-2 text-zinc-300">{c.description}</div>
                </div>
              </button>
              {c.episode_id && <button className="btn-ghost mt-1 px-2 py-1 text-xs"
                onClick={() => setPreviewShot(c)}>试看候选 {index + 1}</button>}
              </div>
            );
          })}
        </div>
      )}

      {previewShot?.episode_id && <div className="mt-3">
        <ShotPreview key={previewShot.shot_id} episodeId={previewShot.episode_id}
          start={previewShot.start} end={previewShot.end} done={() => setPreviewShot(undefined)} />
        <button className="btn-primary mt-2" disabled={disabled || dirty || !!busy}
          onClick={() => togglePick(previewShot.shot_id)}>
          {seg.picked_shot_ids.includes(previewShot.shot_id) ? "移除这个镜头" : "选用这个镜头"}
        </button>
      </div>}
      {browsing && <ShotBrowser showId={showId} picked={seg.picked_shot_ids}
        disabled={disabled || dirty || !!busy} onPick={togglePick} onPreview={setPreviewShot} />}
      {error && <p role="status" className="mt-2 text-xs text-amber-300">{error}</p>}
      {dirty && <p className="mt-2 text-xs text-zinc-400">保存脚本后可按新的卡点检索。</p>}
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <button className="btn-ghost px-2 py-1 text-xs" disabled={disabled || dirty}
          aria-expanded={browsing} onClick={() => setBrowsing(open => !open)}>
          {browsing ? "收起片库" : "从片库挑选"}
        </button>
        {seg.cue_text && (
          <button className="btn-ghost px-2 py-1 text-xs" disabled={disabled || dirty || !!busy}
            onClick={() => act("rematch", async () => {
              const updated = await api.matchSegment(seg.id, seg.candidates.length > 0);
              if (!updated.candidates.length) setError("没有找到候选镜头。也可以从片库试看并挑选。");
              return updated;
            })}>
            {busy === "rematch" ? "检索中…" : seg.candidates.length ? "再来一组" : "检索本段"}
          </button>
        )}
        {automaticVoice && <button className="btn-ghost px-2 py-1 text-xs" disabled={disabled || dirty || !!busy || seg.voice === "recording"}
          onClick={() => act("tts", () => api.ttsSegment(seg.id, voice, speed))}>
          {busy === "tts" ? "配音中..." : seg.audio_path ? "🎙 重新配音" : "🎙 本段配音"}
        </button>}
        <input ref={recordingInput} type="file" accept="audio/*,.webm,.m4a" hidden
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (file) void act("recording", () => api.uploadRecording(seg.id, file));
          }} />
        <button className="btn-ghost px-2 py-1 text-xs" type="button"
          disabled={disabled || dirty || !!busy} title="支持 MP3、WAV、M4A 和 WebM，最大 25 MB"
          onClick={() => recordingInput.current?.click()}>
          {busy === "recording" ? "导入中…" : seg.voice === "recording" ? "替换录音" : "导入录音"}
        </button>
        {seg.audio_path && (
          <>
            <audio controls className="h-8 flex-1" src={mediaUrl(seg.audio_path)} preload="none" />
            <span className="text-zinc-400">
              {seg.voice === "recording" ? "导入录音 · " : seg.voice === "demo_tone" ? "示例提示音 · " : ""}
              {seg.audio_duration?.toFixed(1)}s
            </span>
          </>
        )}
        <span className="ml-auto text-zinc-600">
          已选 {seg.picked_shot_ids.length} 镜头
        </span>
      </div>
    </div>
  );
}

function ShotBrowser({ showId, picked, disabled, onPick, onPreview }: {
  showId: number; picked: number[]; disabled: boolean;
  onPick: (id: number) => void; onPreview: (reference: ShotReference) => void;
}) {
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [episodeId, setEpisodeId] = useState<number>();
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<{ items: ShotReference[]; more: boolean }>();
  const [error, setError] = useState("");
  const pageSize = 24;

  useEffect(() => {
    api.show(showId).then(show => setEpisodes(show.episodes.filter(episode => episode.tag_status === "done")))
      .catch(error => setError(error.message));
  }, [showId]);

  useEffect(() => {
    let current = true;
    api.browseShots(showId, episodeId, offset).then(data => { if (current) setResult(data); })
      .catch(error => { if (current) setError(error.message); });
    return () => { current = false; };
  }, [episodeId, offset, showId]);

  function go(next: number) {
    setResult(undefined);
    setError("");
    setOffset(next);
  }

  return <section aria-label="片库镜头" className="mt-3 space-y-2 rounded-lg border border-[var(--border)] p-3">
    <label className="flex items-center gap-3 text-sm text-zinc-300">
      素材
      <select className="input" value={episodeId ?? ""} onChange={event => {
        setEpisodeId(Number(event.target.value) || undefined);
        go(0);
      }}>
        <option value="">全部素材</option>
        {episodes.map(episode => <option key={episode.id} value={episode.id}>
          第 {episode.episode_no} 段 · {episode.video_path.split("/").pop()}
        </option>)}
      </select>
    </label>
    {error ? <p role="alert" className="text-amber-200">{error}</p> :
      !result ? <p role="status">读取镜头中…</p> :
      !result.items.length ? <p className="text-zinc-400">片库里还没有切分好的镜头。</p> : null}
    <div className="grid max-h-72 grid-cols-2 gap-2 overflow-auto sm:grid-cols-3">
      {result?.items.map(shot => {
        const selected = picked.includes(shot.shot_id);
        return <article key={shot.shot_id} className="min-w-0 rounded border border-[var(--border)] bg-zinc-950 p-2">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {shot.thumb_path && <img loading="lazy" alt="" src={mediaUrl(shot.thumb_path)} className="h-20 w-full rounded object-cover" />}
          <p className="mt-1 text-xs text-zinc-400">EP{shot.episode_no} · {shot.start.toFixed(1)}–{shot.end.toFixed(1)}s</p>
          <p className="line-clamp-2 text-xs text-zinc-200">{shot.description || "未标注"}</p>
          <div className="mt-2 flex flex-wrap gap-1">
            <button className="btn-ghost px-2 py-1 text-xs" onClick={() => onPreview(shot)}>试看</button>
            <button className="btn-ghost px-2 py-1 text-xs" disabled={disabled} aria-pressed={selected}
              aria-label={`${selected ? "移除" : "选用"} EP${shot.episode_no} ${shot.start.toFixed(1)} 秒镜头`}
              onClick={() => onPick(shot.shot_id)}>{selected ? "已选" : "选用"}</button>
          </div>
        </article>;
      })}
    </div>
    {result && (offset > 0 || result.more) && <div className="flex items-center gap-2 text-sm">
      <button className="btn-ghost" disabled={offset === 0} onClick={() => go(offset - pageSize)}>上一页</button>
      <span>第 {offset / pageSize + 1} 页</span>
      <button className="btn-ghost" disabled={!result.more} onClick={() => go(offset + pageSize)}>下一页</button>
    </div>}
  </section>;
}
