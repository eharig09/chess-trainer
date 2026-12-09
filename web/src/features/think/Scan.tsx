import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ScanItem, type ScanMark, type ScanResult } from "../../api";
import { PieceBoard, type SquareMark, type SquareTag } from "../../components/PieceBoard";
import { PageLoading } from "../../components/Loading";
import { useResultFlash } from "../../lib/feedback";

const SESSION = 8;
const TAG: Record<ScanMark, SquareTag> = { loose: { text: "L", color: "#c27c0e" }, hanging: { text: "H", color: "#c8382b" } };
const NEXT: Record<string, ScanMark | null> = { none: "loose", loose: "hanging", hanging: null };   // what a click does
type Marks = Record<string, ScanMark>;

/** A position on a short timer: mark every loose piece (one click) and every hanging one (two clicks), yours and theirs. */
export function Scan({ onExit }: { onExit: () => void }) {
  const [item, setItem] = useState<ScanItem | null>(null);
  const [next, setNext] = useState<Promise<ScanItem> | null>(null);
  const [picked, setPicked] = useState<Marks>({});
  const [res, setRes] = useState<ScanResult | null>(null);
  const [left, setLeft] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [log, setLog] = useState<ScanResult[]>([]);
  const started = useRef(Date.now());
  const shown = useRef<{ game_id: string; ply: number }[]>([]);
  const sent = useRef(false);
  const pickedRef = useRef<Marks>({});
  pickedRef.current = picked;
  const flash = useResultFlash(res ? res.correct : null, res);

  const load = useCallback(async () => {
    setRes(null); setPicked({}); setError(null);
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
    const next = NEXT[picked[sq] ?? "none"];
    const { [sq]: _old, ...rest } = picked;
    setPicked(next ? { ...rest, [sq]: next } : rest);
  };
  const marks: Record<string, SquareMark> = {};
  const tags: Record<string, SquareTag> = {};
  const n = { loose: 0, hanging: 0 };
  if (res) {
    // the truth on every square that had something to mark: green when marked right, orange when not
    for (const p of res.pieces) { marks[p.square] = res.found.includes(p.square) ? "good" : "miss"; tags[p.square] = TAG[p.kind]; }
    res.extra.forEach((s) => (marks[s] = "bad"));
  } else {
    for (const [s, k] of Object.entries(picked)) { marks[s] = k === "loose" ? "loose" : "hang"; tags[s] = TAG[k]; n[k]++; }
  }
  const nPicked = n.loose + n.hanging;
  const kindOf = (s: string) => res?.pieces.find((p) => p.square === s);
  const named = (s: string) => { const p = kindOf(s); return p ? `${p.mine ? "your" : "their"} ${p.name} ${s}` : s; };
  const looseList = res ? res.pieces.filter((p) => p.kind === "loose") : [];
  const total = res ? res.pieces.length : 0;

  const toMove = item.fen.split(" ")[1] === "w" ? "White" : "Black";
  const sessionDone = res && log.length >= SESSION;
  const clean = log.filter((r) => r.correct).length;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Scan: anything loose?</h1>
          <p className="muted small">Mark the pieces, yours and theirs, that a tactic could pick up. Click once for <strong>loose</strong>
            (nothing defends it, nothing attacks it yet), twice for <strong>hanging</strong> (attacked and undefended, or attacked by a
            cheaper piece), a third time to clear.
            Pawns and kings don't count. Position {Math.min(log.length + (res ? 0 : 1), SESSION)} of {SESSION}.</p>
        </div>
        <button onClick={onExit}>End</button>
      </header>

      <div className="study" style={{ marginTop: "1rem" }}>
        <div className={`study-board ${flash}`}>
          <PieceBoard id={`scan-${item.game_id}-${item.ply}`} fen={item.fen} orientation={item.color} marks={marks} tags={tags}
            lastMove={item.last_move?.uci ?? null} onSquareClick={onSquare} />
          <p className="small muted">From your game vs {item.game.opponent} · {item.game.date}. You're {item.color}; {toMove} to move.</p>
        </div>

        <aside className="study-side">
          {!res ? (
            <>
              <div className="tiles compact">
                <div className="tile"><span className={`tile-num ${left <= 3 ? "bad-ink" : ""}`}>{left}s</span><span className="tile-label">left</span></div>
                <div className="tile"><span className="tile-num">{n.loose}</span><span className="tile-label">loose</span></div>
                <div className="tile"><span className="tile-num">{n.hanging}</span><span className="tile-label">hanging</span></div>
              </div>
              <p className="small">Look at every piece once: who defends it, who attacks it. Then press Done (or Enter).</p>
              <button className="primary" onClick={submit}>{nPicked ? "Done" : "Nothing loose"}</button>
            </>
          ) : (
            <>
              <div className={`banner ${res.correct ? "good" : "bad"}`}>
                <strong>{res.correct ? (total ? "✓ All marked right" : "✓ Nothing loose here")
                  : total === 0 ? "✗ Nothing was loose" : `✗ ${res.found.length} of ${total} marked right`}</strong>
                {res.details.length ? (
                  <ul className="plain small">{res.details.map((d) => <li key={d}>{d}</li>)}</ul>
                ) : total > 0 && <span className="small">Nothing was hanging here.</span>}
                {looseList.length > 0 && <span className="small">Loose: {looseList.map((p) => named(p.square)).join(", ")}.</span>}
                {res.wrong.length > 0 && <span className="small">Right piece, wrong mark (orange): {res.wrong.map((s) =>
                  `${s} is ${kindOf(s)?.kind}`).join(", ")}.</span>}
                {res.missed.length > 0 && <span className="small">Missed (orange): {res.missed.map(named).join(", ")}.</span>}
                {res.extra.length > 0 && <span className="small">Neither (red): {res.extra.join(", ")}: something defends it.</span>}
                <span className="small muted">L = loose, H = hanging.</span>
              </div>
              {sessionDone ? (
                <div className="card">
                  <h2>Scan done: {clean}/{log.length} clean</h2>
                  <p className="small">Missed pieces: {log.reduce((a, r) => a + r.missed.length, 0)} · wrong mark:{" "}
                    {log.reduce((a, r) => a + r.wrong.length, 0)} · marked but defended: {log.reduce((a, r) => a + r.extra.length, 0)}.</p>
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
