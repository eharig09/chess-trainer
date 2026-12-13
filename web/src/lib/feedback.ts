// Feedback for training moments: a short flash around the board, and sounds.
// Sounds are synthesised with Web Audio, so there are no files to load: wooden knocks for moves on the board, bell
// chimes for right answers (climbing a step with each one in a row), a soft low tone for wrong ones.
import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "trainer.sound";
const MOVES_KEY = "trainer.sound.moves";
const VOLUME_KEY = "trainer.sound.volume";
const EVENT = "trainer-sound-change";

/** On unless turned off: a browser that never chose gets sounds. */
export const soundOn = () => localStorage.getItem(KEY) !== "0";
/** Knocks when pieces move on a board (only while sounds are on). */
export const moveSoundsOn = () => localStorage.getItem(MOVES_KEY) !== "0";

export type Volume = "quiet" | "medium" | "loud";
const VOLUME_GAIN: Record<Volume, number> = { quiet: 0.6, medium: 1.1, loud: 1.7 };
export const soundVolume = (): Volume => {
  const v = localStorage.getItem(VOLUME_KEY);
  return v === "quiet" || v === "loud" ? v : "medium";
};

function changed() {
  window.dispatchEvent(new Event(EVENT));
  if (master) master.gain.value = VOLUME_GAIN[soundVolume()];
}

export function setSoundOn(on: boolean) {
  localStorage.setItem(KEY, on ? "1" : "0");
  changed();
  if (on) playSound("good");
}

export function setMoveSounds(on: boolean) {
  localStorage.setItem(MOVES_KEY, on ? "1" : "0");
  changed();
  if (on) playMoveSound("move");
}

export function setSoundVolume(v: Volume) {
  localStorage.setItem(VOLUME_KEY, v);
  changed();
  playSound("good");
}

export interface SoundPrefs { on: boolean; moves: boolean; volume: Volume }
const prefs = (): SoundPrefs => ({ on: soundOn(), moves: moveSoundsOn(), volume: soundVolume() });

/** The sound settings, kept in step across every component that shows them. */
export function useSoundPrefs(): SoundPrefs {
  const [p, setP] = useState(prefs);
  useEffect(() => {
    const sync = () => setP(prefs());
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return p;
}

/** The on/off setting alone (the speaker button). */
export function useSoundSetting(): [boolean, (on: boolean) => void] {
  return [useSoundPrefs().on, setSoundOn];
}

// ---- the synth ----

let ctx: AudioContext | null = null;
let master: GainNode | null = null;
let room: GainNode | null = null;     // send to a short reverb, for the chimes
let noise: AudioBuffer | null = null;

function audio(): AudioContext {
  if (ctx) return ctx;
  const ac = new AudioContext();
  const comp = ac.createDynamicsCompressor();
  comp.threshold.value = -14;
  comp.ratio.value = 4;
  comp.connect(ac.destination);
  master = ac.createGain();
  master.gain.value = VOLUME_GAIN[soundVolume()];
  master.connect(comp);

  // a small room: decaying noise as the impulse response
  const len = Math.floor(ac.sampleRate * 1.1);
  const ir = ac.createBuffer(2, len, ac.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const d = ir.getChannelData(ch);
    for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3.2);
  }
  const verb = ac.createConvolver();
  verb.buffer = ir;
  room = ac.createGain();
  room.gain.value = 0.22;
  room.connect(verb).connect(master);

  noise = ac.createBuffer(1, ac.sampleRate, ac.sampleRate);
  const n = noise.getChannelData(0);
  for (let i = 0; i < n.length; i++) n[i] = Math.random() * 2 - 1;
  ctx = ac;
  return ac;
}

// Browsers start audio suspended until the page is used: wake it on the first click or key.
if (typeof window !== "undefined") {
  const wake = () => { if (ctx?.state === "suspended") ctx.resume().catch(() => {}); };
  window.addEventListener("pointerdown", wake, { capture: true });
  window.addEventListener("keydown", wake, { capture: true });
}

function env(ac: AudioContext, t: number, peak: number, attack: number, decay: number, to: AudioNode): GainNode {
  const g = ac.createGain();
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(peak, t + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, t + attack + decay);
  g.connect(to);
  return g;
}

/** A burst of filtered noise: the click of wood on wood. */
function click(ac: AudioContext, t: number, freq: number, q: number, peak: number, decay: number) {
  const src = ac.createBufferSource();
  src.buffer = noise;
  const bp = ac.createBiquadFilter();
  bp.type = "bandpass";
  bp.frequency.value = freq;
  bp.Q.value = q;
  src.connect(bp).connect(env(ac, t, peak, 0.001, decay, master!));
  src.start(t, Math.random() * 0.5);
  src.stop(t + decay + 0.05);
}

/** A pitched tone that drops quickly: the body of the knock. */
function thump(ac: AudioContext, t: number, from: number, to: number, peak: number, decay: number, type: OscillatorType = "sine") {
  const osc = ac.createOscillator();
  osc.type = type;
  osc.frequency.setValueAtTime(from, t);
  osc.frequency.exponentialRampToValueAtTime(to, t + decay * 0.6);
  osc.connect(env(ac, t, peak, 0.002, decay, master!));
  osc.start(t);
  osc.stop(t + decay + 0.05);
}

/** A piece set down on the board. */
function knock(ac: AudioContext, t: number, pitch = 1, weight = 1) {
  click(ac, t, 1900 * pitch, 1.4, 0.27 * weight, 0.045);
  thump(ac, t, 520 * pitch, 330 * pitch, 0.14 * weight, 0.06, "triangle");
  thump(ac, t, 190 * pitch, 95 * pitch, 0.25 * weight, 0.1);
}

/** A struck bell: fundamental plus a few inharmonic partials, into the room. */
function bell(ac: AudioContext, t: number, freq: number, peak: number, decay: number) {
  const out = env(ac, t, peak, 0.004, decay, master!);
  out.connect(room!);
  for (const [mult, amp] of [[1, 1], [2.0, 0.32], [3.01, 0.14], [4.17, 0.06]] as const) {
    const osc = ac.createOscillator();
    osc.type = "sine";
    osc.frequency.value = freq * mult;
    const g = ac.createGain();
    g.gain.value = amp;
    osc.connect(g).connect(out);
    osc.start(t);
    osc.stop(t + decay + 0.1);
  }
}

const semis = (f: number, n: number) => f * Math.pow(2, n / 12);
const SCALE = [0, 2, 4, 5, 7, 9, 11, 12];   // a right answer in a row climbs the major scale

let streak = 0;
let lastGood = 0;
const lastPlayed: Record<string, number> = {};

/** Skip a sound already played in the last moment (two boards showing the same move, a double render). */
function fresh(kind: string): boolean {
  const now = performance.now();
  if (now - (lastPlayed[kind] ?? -1e9) < 60) return false;
  lastPlayed[kind] = now;
  return true;
}

export type SoundKind = "tick" | "good" | "bad" | "done";

export function playSound(kind: SoundKind) {
  if (!soundOn() || !fresh(kind)) return;
  try {
    const ac = audio();
    if (ac.state === "suspended") ac.resume().catch(() => {});
    const t = ac.currentTime + 0.01;
    if (kind === "tick") {
      click(ac, t, 3200, 2, 0.45, 0.025);
      thump(ac, t, 1250, 1100, 0.12, 0.04);
    } else if (kind === "good") {
      const now = performance.now();
      streak = now - lastGood < 45_000 ? Math.min(streak + 1, SCALE.length - 1) : 0;
      lastGood = now;
      const base = semis(659.3, SCALE[streak]);       // E5, then up the scale
      bell(ac, t, base, 0.2, 0.5);
      bell(ac, t + 0.085, semis(base, 7), 0.19, 0.9);
      if (streak >= 3) bell(ac, t + 0.17, semis(base, 12), 0.08, 1.0);   // a sparkle on top once you're rolling
    } else if (kind === "bad") {
      streak = 0;
      lastGood = 0;
      thump(ac, t, 233, 196, 0.2, 0.22);
      thump(ac, t + 0.13, 185, 147, 0.22, 0.32);
      click(ac, t, 700, 0.8, 0.12, 0.06);
    } else {
      [523.3, 659.3, 784, 1046.5].forEach((f, i) => bell(ac, t + i * 0.085, f, 0.13, 0.9));
      bell(ac, t + 0.36, 1568, 0.07, 1.4);
      bell(ac, t + 0.36, 2093, 0.04, 1.6);
    }
  } catch {
    /* no audio available: feedback stays visual */
  }
}

export type MoveSound = "move" | "capture" | "check" | "castle" | "promote";

export function playMoveSound(kind: MoveSound, delayMs = 0) {
  if (!soundOn() || !moveSoundsOn() || !fresh(`m:${kind}`)) return;
  try {
    const ac = audio();
    if (ac.state === "suspended") ac.resume().catch(() => {});
    const t = ac.currentTime + 0.005 + delayMs / 1000;
    const pitch = 0.94 + Math.random() * 0.12;           // no two knocks quite alike
    if (kind === "move") knock(ac, t, pitch);
    else if (kind === "capture") {
      knock(ac, t, pitch * 1.12, 1.25);
      click(ac, t + 0.022, 2600, 1.8, 0.2, 0.035);      // the taken piece clattering
      thump(ac, t + 0.022, 300, 180, 0.1, 0.07, "triangle");
    } else if (kind === "castle") {
      knock(ac, t, pitch);
      knock(ac, t + 0.1, pitch * 0.9, 0.85);
    } else if (kind === "check") {
      knock(ac, t, pitch, 1.1);
      bell(ac, t + 0.03, 1318.5, 0.07, 0.45);
    } else {
      knock(ac, t, pitch);
      [784, 988, 1318.5].forEach((f, i) => bell(ac, t + 0.05 + i * 0.06, f, 0.07, 0.5));
    }
  } catch {
    /* no audio */
  }
}

const placement = (fen: string) => fen.split(" ").slice(0, 2).join(" ");

/** The sound for going from one position to the next, or null when the second isn't one legal move after the first
 *  (a new puzzle, a jump through a game, a step back). */
export function moveSoundBetween(before: string, after: string, hint?: string | null): MoveSound | null {
  if (placement(before) === placement(after)) return null;
  try {
    const game = new Chess(before);
    const want = placement(after);
    const moves = game.moves({ verbose: true });
    if (hint) moves.sort((a, b) => Number(b.lan === hint) - Number(a.lan === hint));
    for (const m of moves) {
      game.move(m);
      const hit = placement(game.fen()) === want;
      game.undo();
      if (!hit) continue;
      if (m.san.includes("+") || m.san.includes("#")) return "check";
      if (m.isPromotion()) return "promote";
      if (m.isKingsideCastle() || m.isQueensideCastle()) return "castle";
      if (m.isCapture() || m.isEnPassant()) return "capture";
      return "move";
    }
  } catch {
    /* a position chess.js won't load (no kings in a drill): no sound */
  }
  return null;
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
