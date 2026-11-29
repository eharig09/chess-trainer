// Lichess sync: "Sync Lichess" fetches games started after my newest one; "Full sweep" checks my whole Lichess
// history and imports any game that's missing (one that started earlier but finished later, say). With `auto`,
// a quick sync runs on its own when the last one is more than 30 minutes old.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type SyncResult } from "../api";

type Last = { ts: string; added: number; error: string | null } | null | undefined;

export function syncedAt(ts: string): string {
  const d = new Date(ts.replace(" ", "T") + "Z");
  if (Number.isNaN(d.getTime())) return ts;
  const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  return days === 0 ? `today ${time}` : days === 1 ? `yesterday ${time}` : `${d.toLocaleDateString(undefined, { month: "short", day: "numeric" })}, ${time}`;
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

function describe(r: SyncResult): string {
  const engine = r.engine_started ? (r.added ? "; engine analysis started" : " Engine analysis restarted for positions it hadn't finished.") : "";
  if (r.error) return `${r.full ? "Sweep" : "Sync"} failed: ${r.error}`;
  const pz = r.puzzles?.added ? ` ${plural(r.puzzles.added, "Lichess puzzle")} added to today's tactics.` : "";
  if (!r.full) return (r.added ? `${plural(r.added, "new game")} imported${engine}.` : pz ? "No new games." : "Up to date.") + pz;
  return (r.added
    ? `Checked all ${r.checked} games on Lichess: ${plural(r.added, "missing game")} imported${engine}.`
    : `Checked all ${r.checked} games on Lichess: nothing missing.${engine}`) + pz;
}

export function SyncControl({ last, onSynced, auto = false }: { last: Last; onSynced?: (r: SyncResult) => void; auto?: boolean }) {
  const [busy, setBusy] = useState<"quick" | "full" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const tried = useRef(false);

  const run = useCallback(async (full: boolean) => {
    setBusy(full ? "full" : "quick");
    setMsg(full ? "Checking your whole Lichess history…" : "Syncing with Lichess…");
    try {
      const r = await api.sync(full);
      setMsg(describe(r));
      onSynced?.(r);
    } catch {
      setMsg(`${full ? "Sweep" : "Sync"} failed: is the API server running?`);
    } finally {
      setBusy(null);
    }
  }, [onSynced]);

  useEffect(() => {
    if (!auto || last === undefined || tried.current) return;
    tried.current = true;
    const at = last ? Date.parse(last.ts.replace(" ", "T") + "Z") : 0;
    if (Date.now() - at > 30 * 60 * 1000) run(false);
  }, [auto, last, run]);

  return (
    <div className="sync">
      <div className="row">
        <button onClick={() => run(false)} disabled={busy !== null} title="Import games played since your newest one">
          {busy === "quick" ? "Syncing…" : "⟳ Sync Lichess"}</button>
        <button className="small-btn" onClick={() => run(true)} disabled={busy !== null}
          title="Check your whole Lichess history and import any game that's missing">
          {busy === "full" ? "Sweeping…" : "Full sweep"}</button>
      </div>
      <span className="small muted" role="status">
        {msg ?? (last ? `Last sync ${syncedAt(last.ts)}${last.error ? " (failed)" : ""}` : last === null ? "Never synced" : "")}
      </span>
    </div>
  );
}
