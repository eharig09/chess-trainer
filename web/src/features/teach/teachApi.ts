// Teaching toolkit API (server/teaching_api.py).
import type { Side } from "../../api";

export interface PositionItem {
  type: "position";
  fen: string;
  orientation: Side;
  prompt: string;
  answer: string;
  line?: string[];
  source?: string;
  motifs?: string[];
  study_id?: string;
}
export interface MiniGameItem { type: "minigame"; game: string; prompt: string; source?: string }
export type LessonItem = PositionItem | MiniGameItem;

export interface Section {
  key: string;
  title: string;
  minutes: number;
  purpose: string;
  notes: string;
  questions: string[];
  items: LessonItem[];
}
export interface Lesson {
  id: number;
  title: string;
  concept: string | null;
  format: "ten" | "full";
  audience: string;
  sections: Section[];
  created_at: string;
  updated_at: string;
  log?: { kind: string; ts: string; detail: { success?: string; takeaway?: string; student?: string } }[];
}
export interface LessonRow {
  id: number; title: string; concept: string | null; format: "ten" | "full"; n_items: number;
  created_at: string; updated_at: string; last_practiced: string | null; times: number;
}
export interface MiniGameInfo { title: string; how: "endgame" | "checks" | "undefended" | "play"; text: string; plays: number; family?: string }
export interface TeachOverview {
  lessons: LessonRow[];
  formats: Record<string, { title: string; minutes: number }>;
  concepts: Record<string, { title: string; idea: string; game: string }>;
  minigames: Record<string, MiniGameInfo>;
  questions: string[];
}
export interface OpeningStart { name: string; fen: string; moves: string; side?: Side }
export interface MiniGameRound {
  game: string;
  how: MiniGameInfo["how"];
  study_id?: string;
  fen?: string;
  source?: string;
  side?: Side;
  checks?: { uci: string; san: string }[];
  undefended?: string[];
  hanging?: string[];
  starts?: OpeningStart[];
  start?: OpeningStart;
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return r.json();
}

export const teachApi = {
  overview: () => req<TeachOverview>("GET", "/api/teach"),
  library: (kind: "puzzle" | "journal" | "endgame", concept?: string | null) =>
    req<PositionItem[]>("GET", `/api/teach/library?kind=${kind}${concept ? `&concept=${concept}` : ""}`),
  create: (format: "ten" | "full", concept?: string | null, title?: string) =>
    req<{ id: number }>("POST", "/api/teach/lessons", { format, concept: concept ?? null, title }),
  lesson: (id: number) => req<Lesson>("GET", `/api/teach/lessons/${id}`),
  save: (l: Lesson) => req<{ ok: boolean }>("PUT", `/api/teach/lessons/${l.id}`,
    { title: l.title, concept: l.concept, format: l.format, audience: l.audience, sections: l.sections }),
  remove: (id: number) => req<{ ok: boolean }>("DELETE", `/api/teach/lessons/${id}`),
  copy: (id: number) => req<{ id: number }>("POST", `/api/teach/lessons/${id}/copy`),
  practiced: (id: number, d: { success: string; takeaway: string; student: string; minutes: number }) =>
    req<{ ok: boolean }>("POST", `/api/teach/lessons/${id}/practiced`, d),
  minigame: (key: string) => req<MiniGameRound>("POST", `/api/teach/minigame/${key}`),
  engineMove: (fen: string, level: number) => req<{ uci: string | null; san?: string }>("POST", "/api/teach/engine-move", { fen, level }),
};

export const go = {
  home: () => { window.location.hash = "#/teach"; },
  edit: (id: number) => { window.location.hash = `#/teach/lesson/${id}`; },
  present: (id: number) => { window.location.hash = `#/teach/lesson/${id}/present`; },
  game: (key: string) => { window.location.hash = `#/teach/game/${key}`; },
};
