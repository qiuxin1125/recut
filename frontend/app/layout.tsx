import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "recut — 二创视频生产平台",
  description: "从创意角度到可发布初剪稿的 AI 流水线",
};

const NAV = [
  { href: "/", label: "创作工作台", icon: "🎬" },
  { href: "/library", label: "选片库", icon: "📚" },
  { href: "/knowledge", label: "知识库", icon: "🧠" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="flex min-h-screen flex-col md:flex-row">
        <aside className="flex flex-wrap items-center gap-2 border-b border-[var(--border)] bg-[var(--panel)] px-4 py-3 md:fixed md:inset-y-0 md:left-0 md:w-52 md:flex-col md:items-stretch md:border-b-0 md:border-r md:py-6">
          <Link href="/" className="flex items-center gap-2 px-2 md:mb-6">
            <span className="text-2xl">✂️</span>
            <span className="text-xl font-bold tracking-tight">
              re<span className="text-amber-500">cut</span>
            </span>
          </Link>
          <nav className="flex flex-wrap gap-1 md:flex-col">
            {NAV.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white"
              >
                <span>{n.icon}</span>
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="mt-auto hidden px-2 text-xs leading-5 text-zinc-500 md:block">
            二创视频生产平台 v0.1
            <br />
            脚本 → 选片 → 配音 → 成片
          </div>
        </aside>
        <main className="min-w-0 flex-1 px-4 py-4 md:ml-52 md:px-8 md:py-6">{children}</main>
      </body>
    </html>
  );
}
