const API = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    headers: init?.body instanceof FormData ? undefined : { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

/** 后端本地绝对路径 → /media 静态服务 URL */
export function mediaUrl(absPath?: string | null): string {
  if (!absPath) return "";
  const path = absPath.replaceAll("\\", "/");
  const media = path.match(/(?:^|\/)media\/((?:frames|uploads|audio|renders)\/.+)$/);
  return media ? `${API}/media/${media[1].split("/").map(encodeURIComponent).join("/")}` : absPath;
}

export interface Episode {
  id: number; show_id: number; episode_no: number;
  video_path: string; duration_sec: number | null; tag_status: string;
}
export interface Show {
  id: number; title: string; year: number; genre: string;
  douban_score: number; category: string;
  meta: { synopsis?: string; bridges?: string[]; cast?: string[]; tags?: string[] };
  episodes: Episode[]; episode_count: number; tagged_count: number;
  shot_count: number; ready: boolean;
}
export interface Template {
  id: string; name: string; description: string; structure: string;
  rhythm: { avg_shot_sec: number; words_per_min: number }; body_md: string;
}
export interface ShotReference {
  shot_id: number; episode_id?: number; episode_no: number | null; start: number; end: number;
  description: string; thumb_path: string;
}
export interface Candidate extends ShotReference {
  emotion: string; scene: string; action: string; score: number;
  reason?: string;
}
export type LibraryShot = Omit<ShotReference, "episode_no">;
export const sourceUrl = (episodeId: number) => `${API}/api/episodes/${episodeId}/source`;
export interface Segment {
  id: number; seq: number; section: string; text: string; cue_text: string;
  picked_shot_ids: number[]; candidates: Candidate[];
  selected_shots: ShotReference[];
  audio_path: string | null; audio_duration: number | null; voice: string | null;
}
export interface ExportRecord {
  id: number; output_path: string; srt_path: string; kind: string;
  resolution: string; duration_sec: number; created_at: string;
}
export interface Project {
  id: number; name: string; show_id: number; template_id: string;
  creative_angle: string; script_md: string | null; status: string;
  show?: { id: number; title: string }; show_title?: string;
  segments: Segment[]; exports: ExportRecord[]; segment_count?: number;
}
export interface Task {
  id: string; kind: string; status: "queued" | "running" | "done" | "failed";
  progress: number; message: string; error: string | null; result: Record<string, unknown>;
}
export interface Health {
  status: string;
  providers: { llm: string; vision: string; tts: string; vector_store: string };
}

export const api = {
  health: () => http<Health>("/api/health"),
  demo: () => http<{id: number}>("/api/demo", { method: "POST" }),
  shows: (category?: string) =>
    http<Show[]>(`/api/shows${category ? `?category=${category}` : ""}`),
  show: (id: number) => http<Show>(`/api/shows/${id}`),
  createLibrary: (title: string) =>
    http<Show>("/api/shows", { method: "POST", body: JSON.stringify({ title, category: "personal" }) }),
  episodeShots: (id: number) => http<LibraryShot[]>(`/api/episodes/${id}/shots`),
  browseShots: (showId: number, episodeId: number | undefined, offset: number) =>
    http<{items: ShotReference[]; more: boolean}>(
      `/api/shows/${showId}/shots?offset=${offset}${episodeId ? `&episode_id=${episodeId}` : ""}`),
  annotateShot: (id: number, description: string) =>
    http<{description: string}>(`/api/shots/${id}/description`, {
      method: "PUT", body: JSON.stringify({ description }),
    }),
  recommendAngles: (id: number) =>
    http<{ angles: string[]; provider: string }>(`/api/shows/${id}/recommend-angles`, { method: "POST" }),
  addEpisode: (showId: number, form: FormData) =>
    http<Episode>(`/api/shows/${showId}/episodes`, { method: "POST", body: form }),
  tagEpisode: (episodeId: number) =>
    http<{ task_id: string }>(`/api/episodes/${episodeId}/tag`, { method: "POST" }),
  task: (id: string) => http<Task>(`/api/tasks/${id}`),
  templates: () => http<Template[]>("/api/templates"),
  projects: () => http<Project[]>("/api/projects"),
  createProject: (body: { name: string; show_id: number; template_id: string; creative_angle: string }) =>
    http<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  project: (id: number) => http<Project>(`/api/projects/${id}`),
  generateScript: (id: number) =>
    http<Project & { provider: string }>(`/api/projects/${id}/script/generate`, { method: "POST" }),
  saveScript: (id: number, script_md: string) =>
    http<Project>(`/api/projects/${id}/script`, { method: "PUT", body: JSON.stringify({ script_md }) }),
  matchAll: (id: number) => http<Project>(`/api/projects/${id}/match`, { method: "POST" }),
  matchSegment: (segId: number, refresh = false) =>
    http<Segment>(`/api/segments/${segId}/match?refresh=${refresh}`, { method: "POST" }),
  updateSegment: (segId: number, body: Partial<Pick<Segment, "picked_shot_ids" | "cue_text" | "text">>) =>
    http<Segment>(`/api/segments/${segId}`, { method: "PUT", body: JSON.stringify(body) }),
  ttsAll: (id: number, voice: string, speed: number) =>
    http<{ task_id: string }>(`/api/projects/${id}/tts`, { method: "POST", body: JSON.stringify({ voice, speed }) }),
  ttsSegment: (segId: number, voice: string, speed: number) =>
    http<Segment>(`/api/segments/${segId}/tts`, { method: "POST", body: JSON.stringify({ voice, speed }) }),
  uploadRecording: (segId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return http<Segment>(`/api/segments/${segId}/recording`, { method: "POST", body: form });
  },
  render: (id: number, mode: "preview" | "export") =>
    http<{ task_id: string }>(`/api/projects/${id}/render`, { method: "POST", body: JSON.stringify({ mode }) }),
};

/** 轮询任务直到结束 */
export async function pollTask(
  taskId: string,
  onProgress?: (t: Task) => void,
  intervalMs = 1200,
): Promise<Task> {
  for (;;) {
    const t = await api.task(taskId);
    onProgress?.(t);
    if (t.status === "done" || t.status === "failed") return t;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

export const VOICES = [
  { id: "male_calm", label: "男声·沉稳" },
  { id: "female_lively", label: "女声·活泼" },
  { id: "neutral_story", label: "中性·叙事" },
];

export const CATEGORIES = [
  { id: "old_new_take", label: "旧剧新说" },
  { id: "must_say", label: "新剧必说" },
  { id: "so_bad_so_good", label: "烂剧妙说" },
];

export const STATUS_LABEL: Record<string, string> = {
  drafting: "撰写中", matching: "选片中", voicing: "配音中",
  rendering: "渲染中", done: "已完成",
};
