"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, CATEGORIES, LibraryShot, mediaUrl, pollTask, Show } from "@/lib/api";

export default function LibraryPage() {
  const [tab, setTab] = useState<string>("all");
  const [shows, setShows] = useState<Show[]>([]);
  const [libraryName, setLibraryName] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [newLibrary, setNewLibrary] = useState<number>();

  const reload = useCallback(() => {
    api.shows(tab === "all" ? undefined : tab).then(setShows).catch((e) => setError(e.message));
  }, [tab]);

  useEffect(reload, [reload]);
  async function addLibrary(event: React.FormEvent) {
    event.preventDefault();
    if (!libraryName.trim() || creating) return;
    setCreating(true);
    setError("");
    try {
      const created = await api.createLibrary(libraryName.trim());
      setLibraryName("");
      setNewLibrary(created.id);
      setTab("all");
      setShows(await api.shows());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-2xl font-bold">选片库</h1>
      <p className="mt-1 text-sm text-zinc-500">
        导入自己的视频，切分并描述镜头，再按脚本卡点找素材。
      </p>
      <form className="mt-4 flex flex-wrap gap-2" onSubmit={addLibrary}>
        <input className="input max-w-xs" aria-label="片库名称" value={libraryName}
          onChange={(e) => setLibraryName(e.target.value)} placeholder="例如：周末旅行素材" maxLength={100} />
        <button className="btn-primary" disabled={!libraryName.trim() || creating}>新建片库</button>
      </form>
      {error && <p role="alert" className="mt-2 text-sm text-red-400">{error}</p>}

      <div className="mt-5 flex gap-2">
        <TabButton active={tab === "all"} onClick={() => setTab("all")}>全部</TabButton>
        {CATEGORIES.map((c) => (
          <TabButton key={c.id} active={tab === c.id} onClick={() => setTab(c.id)}>
            {c.label}
          </TabButton>
        ))}
      </div>

      <div className="mt-4 grid grid-cols-2 gap-4">
        {shows.map((s) => (
          <ShowCard key={s.id} show={s} initiallyOpen={s.id === newLibrary} onChanged={reload} />
        ))}
      </div>
    </div>
  );
}

function TabButton({ active, onClick, children }: {
  active: boolean; onClick: () => void; children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={`rounded-full px-4 py-1.5 text-sm transition ${
        active ? "bg-amber-500 font-medium text-black" : "border border-[var(--border)] text-zinc-400 hover:text-white"
      }`}
    >
      {children}
    </button>
  );
}

function ShowCard({ show, initiallyOpen, onChanged }: { show: Show; initiallyOpen: boolean; onChanged: () => void }) {
  const router = useRouter();
  const [angles, setAngles] = useState<string[] | null>(null);
  const [anglesBusy, setAnglesBusy] = useState(false);
  const [expanded, setExpanded] = useState(initiallyOpen);

  async function loadAngles() {
    setAnglesBusy(true);
    try {
      const r = await api.recommendAngles(show.id);
      setAngles(r.angles);
    } finally {
      setAnglesBusy(false);
    }
  }

  return (
    <div className="card">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-base font-semibold">《{show.title}》</div>
        </div>
        <div className="text-right text-xs text-zinc-500">
          {show.episode_count} 集 / 已打标 {show.tagged_count}
          <div className={show.ready ? "text-emerald-400" : "text-zinc-600"}>
            {show.ready ? `${show.shot_count} 镜头可用` : "未入库"}
          </div>
        </div>
      </div>

      {show.meta.synopsis && (
        <p className="mt-2 line-clamp-2 text-xs leading-5 text-zinc-400">{show.meta.synopsis}</p>
      )}
      {show.meta.tags && (
        <div className="mt-2 flex flex-wrap gap-1">
          {show.meta.tags.map((t) => (
            <span key={t} className="badge bg-zinc-800 text-zinc-400">#{t}</span>
          ))}
        </div>
      )}

      <div className="mt-3 flex gap-2">
        <button className="btn-ghost text-xs" disabled={anglesBusy} onClick={loadAngles}>
          {anglesBusy ? "思考中..." : "✨ AI 推荐二创角度"}
        </button>
        <button className="btn-ghost text-xs" onClick={() => setExpanded(!expanded)}>
          {expanded ? "收起视频" : "管理视频"}
        </button>
        {show.ready && <button className="btn-primary text-xs"
          onClick={() => router.push(`/?new&show=${show.id}`)}>用此片库剪辑</button>}
      </div>

      {angles && (
        <div className="mt-3 flex flex-col gap-1.5">
          {angles.map((a) => (
            <button
              key={a}
              onClick={() => router.push(`/?new&show=${show.id}&angle=${encodeURIComponent(a)}`)}
              className="rounded-lg border border-amber-900/50 bg-amber-950/20 px-3 py-1.5 text-left text-xs text-amber-300 hover:border-amber-600"
              title="用此角度创建项目"
            >
              💡 {a}
            </button>
          ))}
        </div>
      )}

      {expanded && <EpisodePanel show={show} onChanged={onChanged} />}
    </div>
  );
}

function EpisodePanel({ show, onChanged }: { show: Show; onChanged: () => void }) {
  const [epNo, setEpNo] = useState(show.episode_count + 1);
  const [path, setPath] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState("");
  const [progress, setProgress] = useState<Record<number, string>>({});
  const [activeEpisode, setActiveEpisode] = useState<number>();

  async function addEpisode() {
    setBusy("add");
    try {
      const form = new FormData();
      form.set("episode_no", String(epNo));
      if (file) form.set("file", file);
      else form.set("video_path", path);
      await api.addEpisode(show.id, form);
      setPath(""); setFile(null); setEpNo(epNo + 1);
      onChanged();
    } catch (e) {
      alert((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function tag(episodeId: number) {
    setBusy(`tag-${episodeId}`);
    try {
      const { task_id } = await api.tagEpisode(episodeId);
      const task = await pollTask(task_id, (t) =>
        setProgress((p) => ({ ...p, [episodeId]: `${Math.round(t.progress * 100)}% ${t.message}` })));
      if (task.status === "failed") throw new Error(task.error || "切分失败");
      setActiveEpisode(episodeId);
    } catch (e) {
      setProgress((p) => ({ ...p, [episodeId]: (e as Error).message }));
    } finally {
      setBusy("");
      onChanged();
    }
  }

  return (
    <div className="mt-3 border-t border-[var(--border)] pt-3">
      {show.episodes.map((ep) => (
        <div key={ep.id} className="py-1 text-xs">
         <div className="flex items-center justify-between">
          <span className="text-zinc-400">
            第 {ep.episode_no} 集
            <span className="ml-2 text-zinc-600">{ep.video_path.split("/").pop()}</span>
          </span>
          <span className="flex items-center gap-2">
            {ep.tag_status === "done" ? (
              <button className="btn-ghost px-2 py-0.5"
                onClick={() => setActiveEpisode(activeEpisode === ep.id ? undefined : ep.id)}>
                {activeEpisode === ep.id ? "收起镜头" : "查看并标注镜头"}
              </button>
            ) : (
              <button className="btn-ghost px-2 py-0.5 text-xs"
                disabled={!!busy || ep.tag_status === "tagging"} onClick={() => tag(ep.id)}>
                切分镜头
              </button>
            )}
          </span>
         </div>
         {ep.tag_status !== "done" && progress[ep.id] && <p role="status">{progress[ep.id]}</p>}
         {ep.tag_status === "done" && activeEpisode === ep.id && <ShotLabels key={ep.id} episodeId={ep.id} />}
        </div>
      ))}

      <div className="mt-2 flex flex-col gap-2">
        <div className="flex gap-2">
          <input type="number" className="input w-16" value={epNo} min={1}
            onChange={(e) => setEpNo(Number(e.target.value))} title="集数" />
          <input className="input flex-1" placeholder="本地视频绝对路径（或下方选择文件上传）"
            value={path} onChange={(e) => setPath(e.target.value)} />
        </div>
        <div className="flex items-center gap-2">
          <input type="file" accept="video/*" className="text-xs text-zinc-500"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <button className="btn-primary ml-auto text-xs" disabled={busy === "add" || (!path && !file)}
            onClick={addEpisode}>
            {busy === "add" ? "上传中..." : "登记剧集"}
          </button>
        </div>
      </div>
    </div>
  );
}

function ShotLabels({ episodeId }: {episodeId: number}) {
  const [shots, setShots] = useState<LibraryShot[]>([]);
  const [busy, setBusy] = useState<number>();
  const [status, setStatus] = useState("读取镜头中…");
  useEffect(() => {
    api.episodeShots(episodeId).then((items) => {
      setShots(items);
      setStatus(items.length ? "" : "未切分出可用镜头");
    }).catch((e) => setStatus(e.message));
  }, [episodeId]);
  async function save(shot: LibraryShot) {
    setBusy(shot.shot_id);
    try {
      const result = await api.annotateShot(shot.shot_id, shot.description);
      setShots((current) => current.map((s) => s.shot_id === shot.shot_id ? {...s, ...result} : s));
      setStatus("描述已保存，可以按关键词匹配。");
    } catch (e) {
      setStatus((e as Error).message);
    } finally {
      setBusy(undefined);
    }
  }
  return <div className="mt-2 space-y-2 border-l border-zinc-700 pl-2">
    <p className="text-zinc-400">写下画面里确实出现的对象和动作，例如「手把红杯放到桌面」。</p>
    {shots.map((shot) => <div key={shot.shot_id} className="flex flex-wrap items-center gap-2">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {shot.thumb_path && <img src={mediaUrl(shot.thumb_path)} alt="" className="h-10 w-16 object-cover" />}
      <span>{shot.start.toFixed(1)}–{shot.end.toFixed(1)} 秒</span>
      <input className="input min-w-32 flex-1" aria-label={`镜头 ${shot.start.toFixed(1)} 秒描述`}
        disabled={busy === shot.shot_id} maxLength={240} value={shot.description}
        onChange={(e) => setShots((current) => current.map((s) => s.shot_id === shot.shot_id
          ? {...s, description: e.target.value} : s))} />
      <button className="btn-ghost" disabled={busy !== undefined} onClick={() => save(shot)}>保存描述</button>
    </div>)}
    {status && <p role="status">{status}</p>}
  </div>;
}
