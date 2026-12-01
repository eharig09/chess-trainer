// Display settings, remembered in this browser: appearance, board colours, coordinates, move animation.
// Applied as attributes on <html> (data-theme, data-board) so plain CSS does the work.
import { useEffect, useState } from "react";

export type Theme = "system" | "light" | "dark";
export type BoardTheme = "lab" | "wood" | "blue" | "green" | "slate" | "indigo";
export type Animation = "off" | "fast" | "normal" | "slow";

export interface Settings {
  theme: Theme;
  board: BoardTheme;
  coords: boolean;
  animation: Animation;
}

export const DEFAULTS: Settings = { theme: "system", board: "lab", coords: true, animation: "fast" };
export const ANIMATION_MS: Record<Animation, number> = { off: 0, fast: 150, normal: 250, slow: 400 };
export const BOARD_THEMES: { id: BoardTheme; label: string; light: string; dark: string }[] = [
  { id: "lab", label: "Lab", light: "#c8d3e2", dark: "#5d7896" },
  { id: "wood", label: "Wood", light: "#ecdcc0", dark: "#b08a64" },
  { id: "blue", label: "Blue", light: "#dee3e6", dark: "#8ca2ad" },
  { id: "green", label: "Green", light: "#eeeed2", dark: "#769656" },
  { id: "slate", label: "Slate", light: "#d9dde3", dark: "#7c8696" },
  { id: "indigo", label: "Indigo", light: "#e4e5f6", dark: "#8a8fcc" },
];

const KEY = "trainer.settings";
const EVENT = "trainer-settings-change";

export function loadSettings(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

export function applySettings(s: Settings = loadSettings()) {
  const root = document.documentElement;
  if (s.theme === "system") delete root.dataset.theme; else root.dataset.theme = s.theme;
  if (s.board === "lab") delete root.dataset.board; else root.dataset.board = s.board;
}

export function saveSettings(patch: Partial<Settings>) {
  const s = { ...loadSettings(), ...patch };
  localStorage.setItem(KEY, JSON.stringify(s));
  applySettings(s);
  window.dispatchEvent(new Event(EVENT));
}

export function useSettings(): [Settings, (patch: Partial<Settings>) => void] {
  const [s, setS] = useState(loadSettings);
  useEffect(() => {
    const on = () => setS(loadSettings());
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  return [s, saveSettings];
}

/** True when the app is showing its dark colours (chosen, or following the system). */
export function useIsDark(): boolean {
  const [s] = useSettings();
  const query = "(prefers-color-scheme: dark)";
  const [system, setSystem] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = (e: MediaQueryListEvent) => setSystem(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return s.theme === "dark" || (s.theme === "system" && system);
}
