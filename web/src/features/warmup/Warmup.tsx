// Five minutes before a serious game: the thinking routine, three quick shots on my most-missed motifs, and a
// clock plan from my own numbers. Nothing is recorded: it's a warm-up, not a test.
import { useEffect, useState } from "react";
import type { Puzzle } from "../../api";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { useResultFlash } from "../../lib/feedback";
import { LastMove, useLastMoveReplay } from "../../components/LastMove";
import { InlineLoading, PageLoading } from "../../components/Loading";

interface WarmupData {
  motifs: { key: string; label: string; missed: number; n: number; rate: number }[];
  puzzles: Puzzle[];
  clock: { at20: number | null; at30: number | null; rushed: number; lost_on_time: number; games: number };
}

const ROUTINE: [string, string][] = [
  ["Opponent", "What did the last move change?"],
  ["Tactics", "Do either side have checks, captures, or direct threats?"],
  ["Candidates", "What are two or three reasonable moves?"],
  ["Check", "Before moving, is anything hanging or tactically vulnerable?"],
];
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function Warmup() {
  const [d, setD] = useState<WarmupData | null>(null);
  const [error, setError] = useState(false);
  const [i, setI] = useState(0);
  const [right, setRight] = useState(0);
  const [started] = useState(Date.now());
  const [now, setNow] = useState(Date.now());
  useEffect(() => { fetch("/api/tactics/warmup").then((r) => r.json()).then(setD).catch(() => setError(true)); }, []);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);

  if (error) return <section className="page"><p className="callout">Couldn't load the warm-up.</p></section>;
  if (!d) return <PageLoading label="Getting your warm-up ready…" board />;
  const done = i >= d.puzzles.length;
  const elapsed = (now - started) / 1000;

  return (
    <section className="page wide warmup">
      <header className="page-head">
        <div>
          <h1>Warm-up before a serious game</h1>
          <p className="muted">About five minutes: three quick shots on what you miss most, the routine to use on every move, and a
            plan for your clock. Nothing here is recorded.</p>
        </div>
        <span className={`timer-pill${elapsed > 360 ? " over" : ""}`} title="Time in the warm-up">⏱ {mmss(elapsed)}</span>
      </header>

      {d.puzzles.length === 0 ? (
        <>
          <p className="muted">No suitable positions right now.</p>
          <Notes d={d} />
        </>
      ) : done ? (
        <div className="study">
          <div className="study-board">
            <div className="banner good warmup-done">
              <strong>{right} of {d.puzzles.length} found. You're warmed up.</strong>
              <span>Play your game: 15+10 or slower, and use the routine on every move. Afterwards, review it here before turning on
                the engine.</span>
              <div className="row">
                <a className="button primary" href="https://lichess.org/" target="_blank" rel="noreferrer">Open Lichess ↗</a>
                <a className="button" href="#/today">Back to today's session</a>
              </div>
            </div>
          </div>
          <aside className="study-side"><Notes d={d} /></aside>
        </div>
      ) : (
        <Shot key={d.puzzles[i].id} p={d.puzzles[i]} n={i + 1} of={d.puzzles.length}
          onNext={(ok) => { setRight((r) => r + (ok ? 1 : 0)); setI(i + 1); }}>
          <Notes d={d} />
        </Shot>
      )}
    </section>
  );
}

/** The routine to use in the game, and the clock plan from my own numbers. */
function Notes({ d }: { d: WarmupData }) {
  const c = d.clock;
  return (
    <>
      <div className="card warmup-card">
        <h3>Every move, in the game</h3>
        <ol className="routine-list">
          {ROUTINE.map(([k, v]) => <li key={k}><strong>{k}:</strong> {v}</li>)}
        </ol>
        {d.motifs.length > 0 && (
          <p className="small muted">Your most-missed shots: {d.motifs.map((m) => `${m.label.toLowerCase()} (${m.missed} missed)`).join(", ")}.
            Look for them on every move, for both sides.</p>
        )}
      </div>
      <div className="card warmup-card">
        <h3>Your clock</h3>
        {c.games ? (
          <ul className="plain small">
            {c.at20 !== null && (
              <li>In rapid you keep <strong>{c.at20}%</strong> of your time at move 20 and <strong>{c.at30 ?? "–"}%</strong> at move 30.{" "}
                {c.at20 >= 50 ? "A healthy pace: keep it." : "That's fast: aim to keep at least half your time at move 20."}</li>
            )}
            {c.rushed > 0 && <li>You rushed <strong>{c.rushed}</strong> critical moments (only one good move, played in seconds). When a
              position feels sharp, that's where the time goes.</li>}
            {c.lost_on_time > 0 && <li>{c.lost_on_time} of {c.games} rapid games were lost on time.</li>}
          </ul>
        ) : <p className="muted small">No rapid games with clock times yet.</p>}
      </div>
    </>
  );
}

function Shot({ p, n, of, onNext, children }: { p: Puzzle; n: number; of: number; onNext: (ok: boolean) => void; children: React.ReactNode }) {
  const [res, setRes] = useState<{ ok: boolean; san: string; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const flashCls = useResultFlash(res ? (res.san ? res.ok : null) : null);
  const lm = useLastMoveReplay(p.fen, p.prev_fen, p.prev_uci);
  const side = p.solver === "white" ? "White" : "Black";
  const play = async (uci: string) => {
    if (busy || res) return;
    if (uci.slice(0, 4) === p.line[0].slice(0, 4)) {
      setRes({ ok: true, san: p.line_san[0], text: `Yes: ${p.line_san.join(" ")}.` });
      return;
    }
    setBusy(true);
    try {
      const r = await fetch(`/api/tactics/puzzle/${p.id}/check`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fen: p.fen, uci }),
      }).then((x) => x.json());
      setRes(r.ok ? { ok: true, san: r.san, text: `${r.san} works too. The game line was ${p.line_san.join(" ")}.` }
        : { ok: false, san: r.san, text: `Not ${r.san}. The shot was ${p.line_san.join(" ")}.` });
    } finally {
      setBusy(false);
    }
  };
  const arrows: BoardArrow[] = res ? [{ from: p.line[0].slice(0, 2), to: p.line[0].slice(2, 4), kind: "good" }] : [];
  return (
    <div className="study">
      <div className={`study-board ${flashCls}`}>
        <PieceBoard id={`wu-${p.id}`} fen={lm.boardFen} orientation={p.solver} movableColor={p.solver} askPromotion drawable
          lastMove={lm.lastMove} arrows={lm.replaying ? [] : arrows} onMove={!res && !busy && !lm.replaying ? play : undefined} />
      </div>
      <aside className="study-side">
        <span className="eyebrow">Three quick shots · {n} of {of}</span>
        <h2 style={{ margin: 0 }}>{side} to move</h2>
        {p.prev_san && <LastMove san={p.prev_san} onReplay={lm.replay} />}
        <p className="prompt">Find the shot. {p.motif_labels?.length ? <span className="muted small">({p.motif_labels[0].toLowerCase()})</span> : null}</p>
        {busy && <InlineLoading label="Checking…" />}
        {res ? (
          <div className={`banner ${res.ok ? "good" : "bad"}`}>
            <strong>{res.ok ? "✓ " : "✗ "}{res.text}</strong>
            <div className="row"><button className="primary" onClick={() => onNext(res.ok)} autoFocus>Next</button></div>
          </div>
        ) : (
          <button className="link small" onClick={() => setRes({ ok: false, san: "", text: `The shot was ${p.line_san.join(" ")}.` })}>Show it</button>
        )}
        {children}
      </aside>
    </div>
  );
}
