"use client";

import { useEffect, useRef, useState } from "react";
import { sourceUrl } from "@/lib/api";

export function ShotPreview({ episodeId, start, end, done }: {
  episodeId: number; start: number; end: number; done: () => void;
}) {
  const [failed, setFailed] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => { panel.current?.scrollIntoView({ block: "nearest" }); }, []);

  return <div ref={panel} className="rounded-lg border border-[var(--border)] bg-zinc-950 p-3">
    <div className="mb-2 flex items-center justify-between gap-3 text-sm text-zinc-300">
      <span>原片 {start.toFixed(1)}–{end.toFixed(1)} 秒</span>
      <button type="button" className="btn-ghost" onClick={done}>关闭试看</button>
    </div>
    {failed ? <p role="alert" className="text-sm text-amber-200">
      浏览器无法播放这份素材。可将视频转成 H.264 MP4 后重新上传。
    </p> : <video aria-label="原片镜头预览" controls playsInline preload="metadata" autoPlay
      className="max-h-64 w-full rounded"
      src={`${sourceUrl(episodeId)}#t=${start},${end}`}
      onError={() => setFailed(true)}
      onLoadedMetadata={event => { event.currentTarget.currentTime = start; }}
      onPlay={event => {
        const player = event.currentTarget;
        if (player.currentTime < start || player.currentTime >= end) player.currentTime = start;
      }}
      onTimeUpdate={event => {
        const player = event.currentTarget;
        if (player.currentTime >= end) player.pause();
      }} />}
  </div>;
}
