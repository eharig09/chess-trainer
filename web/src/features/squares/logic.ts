import type { SquareStat } from "../../api";
import { ALL_SQUARES } from "../../components/Board";

/**
 * Sampling weight per square. Squares I miss or answer slowly come up more often.
 * - error rate uses a smoothed estimate so one early miss doesn't dominate
 * - slowness is relative to my own average correct-answer time
 */
export function squareWeights(stats: Record<string, SquareStat>, focusWeak: boolean): Record<string, number> {
  const w: Record<string, number> = {};
  if (!focusWeak) {
    ALL_SQUARES.forEach((s) => (w[s] = 1));
    return w;
  }
  const timed = Object.values(stats).filter((s) => s.avg_ms);
  const avgMs = timed.length ? timed.reduce((a, s) => a + (s.avg_ms ?? 0), 0) / timed.length : 0;
  for (const sq of ALL_SQUARES) {
    const s = stats[sq];
    if (!s) {
      w[sq] = 1.5; // unseen: mildly prioritised
      continue;
    }
    const err = (s.attempts - s.correct + 0.5) / (s.attempts + 3);
    const slow = avgMs && s.avg_ms ? Math.max(0, s.avg_ms / avgMs - 1) : 0;
    w[sq] = 0.4 + 5 * err + 2 * slow;
  }
  return w;
}

export function pickSquare(weights: Record<string, number>, avoid?: string): string {
  const entries = Object.entries(weights).filter(([s]) => s !== avoid);
  const total = entries.reduce((a, [, v]) => a + v, 0);
  let r = Math.random() * total;
  for (const [s, v] of entries) {
    if ((r -= v) <= 0) return s;
  }
  return entries[entries.length - 1][0];
}

/** Sequential blue ramp (light -> dark = low -> high). Dark theme gets its own steps. */
const RAMP_LIGHT = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"];
const RAMP_DARK = ["#1f2a3a", "#184f95", "#1c5cab", "#256abf", "#3987e5", "#6da7ec", "#b7d3f6"];

export function rampColor(t: number, dark: boolean): { fill: string; ink: string } {
  const ramp = dark ? RAMP_DARK : RAMP_LIGHT;
  const i = Math.max(0, Math.min(ramp.length - 1, Math.round(t * (ramp.length - 1))));
  const strong = dark ? i >= 5 : i >= 3;
  return { fill: ramp[i], ink: strong === dark ? "#10213a" : "#ffffff" };
}

export const rampStops = (dark: boolean) => (dark ? RAMP_DARK : RAMP_LIGHT);
