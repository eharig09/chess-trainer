import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ScanItem, type ScanResult } from "../../api";
import { PieceBoard, type SquareMark } from "../../components/PieceBoard";
import { PageLoading } from "../../components/Loading";
import { useResultFlash } from "../../lib/feedback";

const SESSION = 8;

/** A position on a short timer: click every hanging piece, yours and theirs. */
export function Scan({ onExit }: { onExit: () => void }) {
  const [item, setItem] = useState<ScanItem | null>(null);
  const [next, setNext] = useState<Promise<ScanItem> | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [res, setRes] = useState<ScanResult | null>(null);
  const [left, setLeft] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [log, setLog] = useState<ScanResult[]>([]);
  const started = useRef(Date.now());
  const shown = useRef<{ game_id: string; ply: number }[]>([]);
  const sent = useRef(false);
  const pickedRef = useRef<string[]>([]);
  pickedRef.current = picked;
  const flash = useResultFlash(res ? res.correct : null, res);

  const load = useCallback(async () => {
    setRes(null); setPicked([]); setError(null);
    try {
      const p = next ?? api.scanPosition(shown.current);
      setItem(null);
      const it = await p;
      setItem(it);
      setLeft(it.seconds);
      sent.current = false;
      started.current = Date.now();
      shown.current = [...shown.current, { game_id: it.game_id, ply: it.ply }].slice(-60);
      setNext(api.scanPosition(shown.current));
    } catch {
      setError("No positions available yet: sync some games first.");
    }
  }, [next]);
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = useCallback(async () => {
    if (!item || sent.current) return;
    sent.current = true;
    const r = await api.scanAnswer({ game_id: item.game_id, ply: item.ply, picked: pickedRef.current,
      seconds: (Date.now() - started.current) / 1000 });
    setRes(r);
    setLog((l) => [...l, r]);
  }, [item]);

  // the clock: when it runs out, what's picked is the answer
  useEffect(() => {
    if (!item || res) return;
    if (left <= 0) { submit(); return; }
    const t = window.setTimeout(() => setLeft((s) => s - 1), 1000);
    return () => window.clearTimeout(t);
  }, [item, res, left, submit]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || (e.target as HTMLElement)?.tagName === "BUTTON") return;   // a focused button handles it
      if (!res && item) submit();
      else if (res && log.length < SESSION) load();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (error) return <section className="page"><p className="callout">{error}</p><button onClick={onExit}>Back</button></section>;
  if (!item) return <PageLoading label="Loading a position…" board />;

  const onSquare = (sq: string) => {
    if (res) return;
    const c = new Chess(item.fen);
    const p = c.get(sq as never) as { type: string } | undefined;
    if (!p || p.type === "k" || p.type === "p") return;
    setPicked(picked.includes(sq) ? picked.filter((x) => x !== sq) : [...picked, sq]);
  };
  const marks: Record<string, SquareMark> = {};
  if (res) {
    res.found.forEach((s) => (marks[s] = "good"));
    res.missed.forEach((s) => (marks[s] = "miss"));
    res.extra.forEach((s) => (marks[s] = "bad"));
  } else picked.forEach((s) => (marks[s] = "pick"));

  const toMove = item.fen.split(" ")[1] === "w" ? "White" : "Black";
  const sessionDone = res && log.length >= SESSION;
  const clean = log.filter((r) => r.correct).length;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Scan: anything hanging?</h1>
          <p className="muted small">Click every piece, yours or theirs, that is attacked and undefended, or attacked by a
            cheaper piece. Pawns and kings don't count. Position {Math.min(log.length + (res ? 0 : 1), SESSION)} of {SESSION}.</p>
        </div>
        <button onClick={onExit}>End</button>
      </header>

      <div className="study" style={{ marginTop: "1rem" }}>
        <div className={`study-board ${flash}`}>
          <PieceBoard id={`scan-${item.game_id}-${item.ply}`} fen={item.fen} orientation={item.color} marks={marks}
            lastMove={item.last_move?.uci ?? null} onSquareClick={onSquare} />
          <p className="small muted">From your game vs {item.game.opponent} · {item.game.date}. You're {item.color}; {toMove} to move.</p>
        </div>

        <aside className="study-side">
          {!res ? (
            <>
              <div className="tiles compact">
                <div className="tile"><span className={`tile-num ${left <= 3 ? "bad-ink" : ""}`}>{left}s</span><span className="tile-label">left</span></div>
                <div className="tile"><span className="tile-num">{picked.length}</span><span className="tile-label">picked</span></div>
              </div>
              <p className="small">Look at every piece once: who attacks it, who defends it. Then press Done (or Enter).</p>
              <button className="primary" onClick={submit}>{picked.length ? "Done" : "Nothing hanging"}</button>
            </>
          ) : (
            <>
              <div className={`banner ${res.correct ? "good" : "bad"}`}>
                <strong>{res.correct ? "✓ All found" : res.found.length + res.missed.length === 0 ? "✗ Nothing was hanging" : `✗ ${res.found.length} of ${res.found.length + res.missed.length} found`}</strong>
                {res.details.length ? (
                  <ul className="plain small">{res.details.map((d) => <li key={d}>{d}</li>)}</ul>
                ) : <span className="small">Nothing was hanging here.</span>}
                {res.missed.length > 0 && <span className="small">Missed (orange): {res.missed.join(", ")}.</span>}
                {res.extra.length > 0 && <span className="small">Not hanging (red): {res.extra.join(", ")}: defended well enough.</span>}
              </div>
              {sessionDone ? (
                <div className="card">
                  <h2>Scan done: {clean}/{log.length} clean</h2>
                  <p className="small">Missed pieces: {log.reduce((a, r) => a + r.missed.length, 0)} · wrongly picked: {log.reduce((a, r) => a + r.extra.length, 0)}.</p>
                  <div className="row">
                    <button className="primary" onClick={() => { setLog([]); load(); }}>Another {SESSION}</button>
                    <a className="button" href="#/think/safe">Now: is my move safe?</a>
                  </div>
                </div>
              ) : (
                <button className="primary" onClick={load} autoFocus>Next position</button>
              )}
            </>
          )}
        </aside>
      </div>
    </section>
  );
}
