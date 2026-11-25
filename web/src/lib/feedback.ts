// Feedback for training moments: a short flash around the board and (optional) sounds.
// Sounds are synthesised with Web Audio, so there are no files to load; they're off until you turn them on.
import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "trainer.sound";
const EVENT = "trainer-sound-change";

export const soundOn = () => localStorage.getItem(KEY) === "1";

export function setSoundOn(on: boolean) {
  localStorage.setItem(KEY, on ? "1" : "0");
  window.dispatchEvent(new Event(EVENT));
  if (on) playSound("tick");
}

/** The sound setting, kept in step across every component that shows a toggle. */
export function useSoundSetting(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(soundOn);
  useEffect(() => {
    const sync = () => setOn(soundOn());
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return [on, setSoundOn];
}

export type SoundKind = "tick" | "good" | "bad" | "done";

let ctx: AudioContext | null = null;

function note(ac: AudioContext, freq: number, start: number, dur: number, type: OscillatorType, vol: number) {
  const osc = ac.createOscillator();
  const gain = ac.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, start);
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(vol, start + 0.012);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(gain).connect(ac.destination);
  osc.start(start);
  osc.stop(start + dur + 0.02);
}

export function playSound(kind: SoundKind) {
  if (!soundOn()) return;
  try {
    ctx ??= new AudioContext();
    if (ctx.state === "suspended") void ctx.resume();
    const t = ctx.currentTime + 0.01;
    if (kind === "tick") note(ctx, 880, t, 0.08, "triangle", 0.05);
    else if (kind === "good") { note(ctx, 659, t, 0.14, "triangle", 0.08); note(ctx, 988, t + 0.09, 0.22, "triangle", 0.08); }
    else if (kind === "bad") { note(ctx, 247, t, 0.16, "sine", 0.1); note(ctx, 196, t + 0.12, 0.26, "sine", 0.1); }
    else { [523, 659, 784, 1047].forEach((f, i) => note(ctx!, f, t + i * 0.09, 0.3, "triangle", 0.07)); }
  } catch {
    /* no audio available: feedback stays visual */
  }
}

/** A class to put on the board's wrapper ("flash-good" / "flash-bad") for a moment, plus the sound. */
export function useFlash(): [string, (kind: "good" | "bad") => void] {
  const [cls, setCls] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const flash = useCallback((kind: "good" | "bad") => {
    window.clearTimeout(timer.current);
    setCls("");
    // next frame, so the same kind twice in a row restarts the animation
    requestAnimationFrame(() => setCls(`flash-${kind}`));
    timer.current = window.setTimeout(() => setCls(""), 900);
    playSound(kind);
  }, []);
  return [cls, flash];
}

/** Flash (and sound) whenever a drill's result appears: ok goes from nothing to true/false, or the key changes
 *  while ok is set (a new answer). Returns the class for the board's wrapper. */
export function useResultFlash(ok: boolean | null | undefined, key: unknown = null): string {
  const [cls, flash] = useFlash();
  const prev = useRef<{ ok: boolean | null | undefined; key: unknown }>({ ok: null, key });
  useEffect(() => {
    const p = prev.current;
    if ((ok === true || ok === false) && (p.ok == null || p.key !== key)) flash(ok ? "good" : "bad");
    prev.current = { ok, key };
  }, [ok, key, flash]);
  return cls;
}
