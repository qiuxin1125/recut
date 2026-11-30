"use client";

import { useEffect, useState } from "react";
import { api, Show, Template } from "@/lib/api";

const TAXONOMY = [
  { level: "情绪", tags: ["喜", "怒", "哀", "惧", "爱", "恶", "欲"], color: "bg-rose-950/40 text-rose-300 border-rose-900/50" },
  { level: "动作", tags: ["对话", "打斗", "独处", "行走", "对峙", "回忆"], color: "bg-blue-950/40 text-blue-300 border-blue-900/50" },
  { level: "场景", tags: ["室内", "外景", "特写"], color: "bg-emerald-950/40 text-emerald-300 border-emerald-900/50" },
];

export default function KnowledgePage() {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [shows, setShows] = useState<Show[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    api.templates().then(setTemplates).catch(() => {});
    api.shows().then(setShows).catch(() => {});
  }, []);

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-2xl font-bold">知识库</h1>
      <p className="mt-1 text-sm text-zinc-500">
        二创范式 + 剧目元数据 + 标签体系，为脚本生成与镜头检索提供 RAG 上下文
      </p>

      <h2 className="mb-3 mt-6 text-lg font-semibold">二创范式库（{templates.length}）</h2>
      <div className="grid grid-cols-2 gap-3">
        {templates.map((t) => (
          <div key={t.id} className="card cursor-pointer hover:border-zinc-600"
            onClick={() => setOpen(open === t.id ? null : t.id)}>
            <div className="flex items-center justify-between">
              <span className="font-semibold">{t.name}</span>
              <span className="text-xs text-zinc-600">
                {t.rhythm.avg_shot_sec}s/镜头 · {t.rhythm.words_per_min}字/分
              </span>
            </div>
            <p className="mt-1 text-xs text-zinc-400">{t.description}</p>
            <p className="mt-2 text-xs leading-5 text-zinc-500">📐 {t.structure}</p>
            {open === t.id && (
              <pre className="mt-3 max-h-64 overflow-y-auto whitespace-pre-wrap border-t border-[var(--border)] pt-3 text-xs leading-5 text-zinc-400">
                {t.body_md}
              </pre>
            )}
          </div>
        ))}
      </div>

      <h2 className="mb-3 mt-8 text-lg font-semibold">标签体系（三级）</h2>
      <div className="card">
        {TAXONOMY.map((row) => (
          <div key={row.level} className="flex items-center gap-3 py-2">
            <span className="w-12 text-sm text-zinc-400">{row.level}</span>
            <div className="flex flex-wrap gap-1.5">
              {row.tags.map((t) => (
                <span key={t} className={`badge border ${row.color}`}>{t}</span>
              ))}
            </div>
          </div>
        ))}
        <p className="mt-2 text-xs text-zinc-600">
          打标策略：多模态模型推断 + 用户校正；标签写入向量库 metadata 用于检索过滤
        </p>
      </div>

      <h2 className="mb-3 mt-8 text-lg font-semibold">剧目元数据（{shows.length}）</h2>
      <div className="card overflow-x-auto p-0">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-[var(--border)] text-left text-xs text-zinc-500">
              <th className="px-4 py-2.5">剧名</th>
              <th className="px-4 py-2.5">年代/类型</th>
              <th className="px-4 py-2.5">豆瓣</th>
              <th className="px-4 py-2.5">经典桥段</th>
              <th className="px-4 py-2.5">素材库</th>
            </tr>
          </thead>
          <tbody>
            {shows.map((s) => (
              <tr key={s.id} className="border-b border-[var(--border)]/50 align-top">
                <td className="px-4 py-2.5 font-medium">《{s.title}》</td>
                <td className="px-4 py-2.5 text-zinc-400">{s.year} · {s.genre}</td>
                <td className={`px-4 py-2.5 ${s.douban_score <= 5 ? "text-red-400" : "text-emerald-400"}`}>
                  {s.douban_score}
                </td>
                <td className="px-4 py-2.5 text-xs text-zinc-500">
                  {(s.meta.bridges ?? []).slice(0, 3).join("、")}
                </td>
                <td className="px-4 py-2.5 text-xs">
                  {s.ready
                    ? <span className="text-emerald-400">{s.shot_count} 镜头</span>
                    : <span className="text-zinc-600">未入库</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
