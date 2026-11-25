// Mastery: the last attempts as dots (clean / not), a bar toward the bar set for mastery, and the state.
// Plus the countdown that moves a practice session on by itself.
import { Check, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { MasteryStatus } from "../api";

export function stateLabel(s: MasteryStatus): { text: string; cls: string } {
  if (s.state === "review") return { text: `Review due · ${s.review?.done ?? 0}/${s.review?.size ?? 3}`, cls: "due" };
  if (s.state === "mastered") return { text: "Mastered", cls: "good" };
  if (s.state === "practising") return { text: "Practising", cls: "" };
  return { text: "New", cls: "muted" };
}

export function MasteryBar({ s, compact = false }: { s: MasteryStatus; compact?: boolean }) {
  const slots = Array.from({ length: s.window }, (_, i) => s.recent_list[i]);
  const st = stateLabel(s);
  const toGo = Math.max(0, s.need - s.clean);
  return (
    <div className={`mastery${compact ? " compact" : ""}${s.mastered ? " is-mastered" : ""}`}>
      <div className="mastery-top">
        <span className={`badge ${st.cls}`}>{s.mastered && <Check size={11} />} {st.text}</span>
        <span className="small muted mastery-text">
          {s.mastered ? (s.review_due ? `${s.review?.pass} of ${s.review?.size} clean keeps it` : s.next_review ? `next review ${s.next_review}` : "")
            : s.recent ? `${s.clean} of the last ${s.recent} clean · ${toGo ? `${toGo} more to master` : "mastered at 10 attempts"}`
              : `${s.need} clean out of ${s.window} to master`}
        </span>
      </div>
      <div className="mastery-track" role="img" aria-label={`${s.clean} clean of the last ${s.recent}; ${s.need} of ${s.window} needed`}>
        <span className="mastery-fill" style={{ width: `${Math.round(100 * Math.min(1, s.clean / s.need))}%` }} />
        <span className="mastery-mark" style={{ left: `${(100 * s.need) / s.window}%` }} aria-hidden />
      </div>
      {!compact && (
        <div className="mastery-dots" aria-hidden>
          {slots.map((v, i) => <span key={i} className={`mdot${v === 1 ? " ok" : v === 0 ? " miss" : ""}`} />)}
          <span className="small muted">last {s.window}, oldest first</span>
        </div>
      )}
    </div>
  );
}

/** Counts down and calls onNext; pausing (or any manual action) stops it. */
export function useAutoNext(onNext: () => void) {
  const [left, setLeft] = useState<number | null>(null);
  const [paused, setPaused] = useState(false);
  const cb = useRef(onNext);
  cb.current = onNext;
  useEffect(() => {
    if (left === null || paused) return;
    if (left <= 0) { setLeft(null); cb.current(); return; }
    const t = window.setTimeout(() => setLeft((x) => (x === null ? null : x - 1)), 1000);
    return () => window.clearTimeout(t);
  }, [left, paused]);
  return {
    left, paused,
    start: (seconds: number) => { setPaused(false); setLeft(seconds); },
    stop: () => setLeft(null),
    toggle: () => setPaused((p) => !p),
  };
}

export function AutoNextBar({ auto, onNext, label = "Next" }: { auto: ReturnType<typeof useAutoNext>; onNext: () => void; label?: string }) {
  return (
    <div className="auto-next">
      <button className="primary" onClick={() => { auto.stop(); onNext(); }} autoFocus>
        {label}{auto.left !== null && !auto.paused ? ` in ${auto.left}` : ""}
      </button>
      {auto.left !== null && (
        <button className="small-btn" onClick={auto.toggle} title={auto.paused ? "Carry on to the next one" : "Stay on this position"}>
          {auto.paused ? <><Play size={13} /> Resume</> : <><Pause size={13} /> Stay here</>}
        </button>
      )}
    </div>
  );
}
