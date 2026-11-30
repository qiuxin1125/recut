"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, Health, Project, Show, STATUS_LABEL, Template } from "@/lib/api";

const STATUS_COLOR: Record<string, string> = {
  drafting: "bg-zinc-700 text-zinc-200",
  matching: "bg-blue-900 text-blue-200",
  voicing: "bg-purple-900 text-purple-200",
  rendering: "bg-amber-900 text-amber-200",
  done: "bg-emerald-900 text-emerald-200",
};

function HomeInner() {
  const router = useRouter();
  const params = useSearchParams();
  const [projects, setProjects] = useState<Project[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [wizardOpen, setWizardOpen] = useState(() => params.has("new"));
  const [loadError, setLoadError] = useState("");
  const [openingDemo, setOpeningDemo] = useState(false);
  const [demoError, setDemoError] = useState("");

  useEffect(() => {
    api.projects().then(setProjects).catch(() => setLoadError("无法连接 Recut 后端。启动服务后刷新页面。"));
    api.health().then(setHealth).catch(() => {});
  }, []);

  const offline = health && health.providers.llm === "none";

  async function openDemo() {
    setOpeningDemo(true);
    setDemoError("");
    try {
      const demo = await api.demo();
      router.push(`/studio/${demo.id}`);
    } catch (error) {
      setDemoError((error as Error).message);
    } finally {
      setOpeningDemo(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">创作工作台</h1>
          <p className="mt-1 text-sm text-zinc-500">
            用自己的素材写脚本、选镜头并导出初剪。
          </p>
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <button className="btn-ghost shrink-0" disabled={openingDemo || !!loadError} onClick={openDemo}>
            {openingDemo ? "准备示例中…" : "打开剪辑示例"}
          </button>
          <button className="btn-primary shrink-0" disabled={!!loadError} onClick={() => setWizardOpen(true)}>
            ＋ 新建项目
          </button>
        </div>
      </div>
      {demoError && <p role="alert" className="mb-3 text-amber-200">{demoError}</p>}

      {offline && (
        <div className="card mb-4 border-amber-900/60 bg-amber-950/30 text-sm text-amber-300">
          可直接写脚本或从模板起稿。镜头按你保存的描述检索，配音可使用自己的录音。
        </div>
      )}

      {loadError ? (
        <p role="alert" className="card text-amber-200">{loadError}</p>
      ) : projects.length === 0 ? (
        <div className="card py-12 text-center text-zinc-300">
          <p>先把自己的视频加到选片库，再创建第一条初剪。</p>
          <Link href="/library" className="btn-ghost mt-4">打开选片库</Link>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {projects.map((p) => (
            <Link key={p.id} href={`/studio/${p.id}`} className="card transition hover:border-amber-600/60">
              <div className="flex items-start justify-between">
                <div className="font-semibold">{p.name}</div>
                <span className={`badge ${STATUS_COLOR[p.status] ?? "bg-zinc-700"}`}>
                  {STATUS_LABEL[p.status] ?? p.status}
                </span>
              </div>
              <div className="mt-2 text-sm text-zinc-400">
                《{p.show_title}》· {p.segment_count} 段脚本
              </div>
              <div className="mt-1 line-clamp-1 text-sm text-amber-500/90">
                💡 {p.creative_angle}
              </div>
            </Link>
          ))}
        </div>
      )}

      {wizardOpen && (
        <Wizard
          presetShow={Number(params.get("show")) || undefined}
          presetAngle={params.get("angle") ?? undefined}
          onClose={() => setWizardOpen(false)}
          onCreated={(id) => router.push(`/studio/${id}`)}
        />
      )}
    </div>
  );
}

function Wizard({ onClose, onCreated, presetShow, presetAngle }: {
  onClose: () => void;
  onCreated: (id: number) => void;
  presetShow?: number;
  presetAngle?: string;
}) {
  const [step, setStep] = useState(1);
  const [shows, setShows] = useState<Show[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [showId, setShowId] = useState<number | undefined>(presetShow);
  const [templateId, setTemplateId] = useState("drama_recap");
  const [angle, setAngle] = useState(presetAngle ?? "");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.shows().then(setShows).catch(() => {});
    api.templates().then(setTemplates).catch(() => {});
  }, []);

  const selectedShow = shows.find((s) => s.id === showId);

  async function create() {
    if (!showId) return;
    setBusy(true);
    setError("");
    try {
      const p = await api.createProject({
        name: name || `《${selectedShow?.title}》· ${angle.slice(0, 12)}`,
        show_id: showId,
        template_id: templateId,
        creative_angle: angle,
      });
      onCreated(p.id);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70" onClick={onClose}>
      <div className="card w-[640px] max-h-[80vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">新建项目 · 第 {step}/3 步</h2>
          <button className="text-zinc-500 hover:text-white" onClick={onClose}>✕</button>
        </div>

        {step === 1 && (
          <div>
            <p className="mb-3 text-sm text-zinc-400">选择剧目（需已完成拉片打标才能匹配镜头）</p>
            <div className="grid grid-cols-2 gap-2">
              {!shows.length && <Link href="/library" className="btn-ghost">去选片库添加自己的视频</Link>}
              {shows.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setShowId(s.id)}
                  className={`rounded-lg border p-3 text-left text-sm transition ${
                    showId === s.id ? "border-amber-500 bg-amber-500/10" : "border-[var(--border)] hover:border-zinc-600"
                  }`}
                >
                  <div className="font-medium">《{s.title}》</div>
                  <div className={`mt-1 text-xs ${s.ready ? "text-emerald-400" : "text-zinc-600"}`}>
                    {s.ready ? `✓ ${s.shot_count} 个镜头可用` : "未打标（可先写脚本）"}
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {step === 2 && (
          <div>
            <p className="mb-3 text-sm text-zinc-400">选择二创范式</p>
            <div className="flex flex-col gap-2">
              {templates.map((t) => (
                <button
                  key={t.id}
                  onClick={() => setTemplateId(t.id)}
                  className={`rounded-lg border p-3 text-left text-sm transition ${
                    templateId === t.id ? "border-amber-500 bg-amber-500/10" : "border-[var(--border)] hover:border-zinc-600"
                  }`}
                >
                  <div className="font-medium">{t.name}</div>
                  <div className="mt-1 text-xs text-zinc-500">{t.description}</div>
                  <div className="mt-1 text-xs text-zinc-600">{t.structure}</div>
                </button>
              ))}
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="flex flex-col gap-3">
            <div>
              <label className="mb-1 block text-sm text-zinc-400">
                创意角度（视频的灵魂，≤100 字）
              </label>
              <textarea
                className="input h-20 resize-none"
                placeholder="例：跟着画面变化介绍调色步骤"
                value={angle}
                maxLength={100}
                onChange={(e) => setAngle(e.target.value)}
              />
              <div className="mt-1 text-right text-xs text-zinc-600">{angle.length}/100</div>
            </div>
            <div>
              <label className="mb-1 block text-sm text-zinc-400">项目名称（可选）</label>
              <input className="input" value={name} placeholder="留空自动命名"
                onChange={(e) => setName(e.target.value)} />
            </div>
            {error && <div className="text-sm text-red-400">{error}</div>}
          </div>
        )}

        <div className="mt-5 flex justify-between">
          <button className="btn-ghost" disabled={step === 1} onClick={() => setStep(step - 1)}>
            上一步
          </button>
          {step < 3 ? (
            <button className="btn-primary" disabled={step === 1 && !showId} onClick={() => setStep(step + 1)}>
              下一步
            </button>
          ) : (
            <button className="btn-primary" disabled={!angle.trim() || busy} onClick={create}>
              {busy ? "创建中..." : "创建并进入工作台 →"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Home() {
  return (
    <Suspense>
      <HomeInner />
    </Suspense>
  );
}
