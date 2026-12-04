// A puzzle-library session for one theme, or a random mix ("mix": any of the chosen themes, or all of them): the
// opponent's move is played, you find the rest of the line. Every puzzle counts toward its theme's mastery (in a mix,
// the theme it was drawn from, shown once you've answered); the next one comes by itself. Puzzles follow your library rating.
import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type LibPuzzle, type MasteryStatus } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { AutoNextBar, MasteryBar, useAutoNext } from "../../components/Mastery";
import { InlineLoading } from "../../components/Loading";
import { playSound, useResultFlash } from "../../lib/feedback";

type Phase = "loading" | "intro" | "solve" | "solved" | "failed" | "error";

const apply = (fen: string, uci: string) => {
  const g = new Chess(fen);
  g.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
  return g.fen();
};
const isMate = (fen: string, uci: string) => {
  try { const g = new Chess(fen); g.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }); return g.isCheckmate(); } catch { return false; }
};
const sanOf = (fen: string, uci: string) => {
  try { return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san; } catch { return uci; }
};

/** The themes picked for a mix, from the URL (?themes=fork,pin); empty means every theme of the group. */
export function mixThemes(): string[] {
  const q = window.location.hash.split("?")[1] ?? "";
  return (new URLSearchParams(q).get("themes") ?? "").split(",").filter(Boolean);
}

export function LibrarySession({ theme, back, backLabel, group = "tactics" }: {
  theme: string; back: string; backLabel: string; group?: "tactics" | "endgame";
}) {
  const mix = theme === "mix";
  const [themes] = useState(mixThemes);
  const [p, setP] = useState<LibPuzzle | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [fen, setFen] = useState("");
  const [idx, setIdx] = useState(1);
  const [lastMove, setLastMove] = useState<string | null>(null);
  const [wrong, setWrong] = useState<string | null>(null);
  const [mastery, setMastery] = useState<MasteryStatus | null>(null);
  const [rating, setRating] = useState<{ now: number; change: number | null } | null>(null);
  const [event, setEvent] = useState<MasteryStatus["event"]>(null);
  const [session, setSession] = useState({ n: 0, solved: 0 });
  const [analysing, setAnalysing] = useState(false);
  const timers = useRef<number[]>([]);
  const started = useRef(Date.now());
  const flashCls = useResultFlash(phase === "solved" ? true : phase === "failed" ? false : null, p?.id);
  const clear = () => { timers.current.forEach(clearTimeout); timers.current = []; };

  const load = useCallback(async () => {
    clear();
    setPhase("loading"); setWrong(null); setLastMove(null); setEvent(null); setAnalysing(false);
    try {
      const pz = mix ? await api.practiceLibraryMix(themes, group) : await api.practiceLibraryNext(theme);
      setP(pz); setMastery(pz.status); setRating((r) => ({ now: pz.my_rating, change: r?.change ?? null }));
      setFen(pz.fen); setIdx(1); setPhase("intro");
      timers.current.push(window.setTimeout(() => {         // the opponent's move that sets the puzzle
        setFen(apply(pz.fen, pz.moves[0])); setLastMove(pz.moves[0]); setPhase("solve"); started.current = Date.now();
      }, 650));
    } catch {
      setPhase("error");
    }
  }, [theme, mix, themes, group]);
  useEffect(() => { load(); return clear; }, [load]);
  const auto = useAutoNext(load);

  const record = async (solved: boolean) => {
    if (!p) return;
    setSession((s) => ({ n: s.n + 1, solved: s.solved + (solved ? 1 : 0) }));
    const r = await api.practiceLibraryResult(p.id, { theme: p.set, solved, seconds: (Date.now() - started.current) / 1000 }).catch(() => null);
    if (r) { setMastery(r); setRating({ now: r.my_rating, change: r.rating_change }); setEvent(r.event ?? null); }
    if (!(r?.event === "mastered" || r?.event === "lost")) auto.start(solved ? 2 : 5);
  };

  const onMove = (uci: string) => {
    if (!p || phase !== "solve") return;
    const expected = p.moves[idx];
    const ok = uci === expected || (uci.slice(0, 4) === expected.slice(0, 4) && expected.length === 4) || isMate(fen, uci);
    if (!ok) {
      setWrong(uci);
      setPhase("failed");
      record(false);
      return;
    }
    const f1 = apply(fen, uci);
    setFen(f1); setLastMove(uci);
    if (idx + 1 >= p.moves.length || isMate(fen, uci)) {
      setPhase("solved");
      record(true);
      return;
    }
    playSound("tick");
    const reply = p.moves[idx + 1];
    timers.current.push(window.setTimeout(() => { setFen(apply(f1, reply)); setLastMove(reply); setIdx(idx + 2); }, 380));
  };

  const showSolution = () => {
    if (!p) return;
    if (phase === "solve") { setPhase("failed"); record(false); }
    auto.stop();
    clear();
    let f = apply(p.fen, p.moves[0]);
    setFen(f); setWrong(null); setLastMove(p.moves[0]);
    p.moves.slice(1).forEach((u, i) => {
      timers.current.push(window.setTimeout(() => { f = apply(f, u); setFen(f); setLastMove(u); }, 750 * (i + 1)));
    });
  };

  if (phase === "error") {
    return (
      <section className="page"><a className="back" href={back}>← {backLabel}</a>
        <p className="callout">No puzzles for this set yet, or the server isn't reachable. <button className="link" onClick={load}>Try again</button></p>
      </section>
    );
  }

  const solver = p ? (p.fen.split(" ")[1] === "w" ? "black" : "white") : "white";
  const arrows: BoardArrow[] = [];
  if (wrong && p) {
    arrows.push({ from: wrong.slice(0, 2), to: wrong.slice(2, 4), kind: "bad" });
    arrows.push({ from: p.moves[idx].slice(0, 2), to: p.moves[idx].slice(2, 4), kind: "good" });
  }
  const done = phase === "solved" || phase === "failed";
  const wrongSan = wrong && p ? sanOf(p.moves.slice(0, idx).reduce(apply, p.fen), wrong) : null;   // from where it was played

  const header = (
      <header className="page-head compact">
        <div>
          <a className="back" href={back}>← {backLabel}</a>
          <h1>{mix ? "Random mix" : p?.set_title ?? "Puzzles"}</h1>
          <p className="small muted">{mix ? `${themes.length ? `${themes.length} theme${themes.length === 1 ? "" : "s"}` : `Every ${group === "endgame" ? "endgame set" : "theme"}`}, picked at random near your library rating: the theme shows once you've answered.`
            : "From the Lichess puzzle database, picked near your library rating."}
            {session.n > 0 && ` This session: ${session.solved} of ${session.n} solved.`}</p>
        </div>
        {mastery && (!mix || done) && <div className="drill-mastery">{mix && p && <span className="small muted">Counts toward {p.set_title}</span>}<MasteryBar s={mastery} /></div>}
      </header>
  );

  if (analysing && p && done) {
    // the solution as the main line, opened at my first move; a wrong move of mine beside it
    const extra = wrong ? [[...p.moves.slice(0, idx), wrong]] : [];
    return (
      <section className="page wide drill">
        {header}
        <AnalysisBoard id={`lib-an-${p.id}`} startFen={p.fen} base={p.moves} extra={extra} orientation={solver}
          startAt={wrong ? idx : 1} startTab="engine" onClose={() => setAnalysing(false)}>
          <div className={`banner ${phase === "solved" ? "good" : "bad"}`}>
            <strong>{phase === "solved" ? "✓ Solved" : `✗ Not ${wrongSan ?? "this time"}`}</strong>
            <span className="small muted">Puzzle rating {p.rating}</span>
          </div>
          <p className="small muted">Main line: the solution{wrong ? `, opened where you played ${wrongSan} (in the tree too)` : ""}.
            {" "}Drag pieces for either side to try other lines.</p>
          <div className="row"><button className="primary" onClick={load}>Next puzzle</button></div>
        </AnalysisBoard>
      </section>
    );
  }

  return (
    <section className="page wide drill">
      {header}

      {!p || phase === "loading" ? <InlineLoading label="Finding a puzzle…" /> : (
        <div className="study">
          <div className={`study-board ${flashCls}`}>
            <PieceBoard id={`lib-${p.id}`} fen={fen} orientation={solver} movableColor={solver} askPromotion drawable
              lastMove={lastMove} arrows={arrows} onMove={phase === "solve" ? onMove : undefined} />
          </div>
          <aside className="study-side">
            <div className="card-head">
              <h2>{solver === "white" ? "White" : "Black"} to move</h2>
              {rating && (
                <span className="lib-rating" title="Your library rating: it moves with every puzzle, and puzzles are picked near it">
                  {rating.now}{rating.change !== null && rating.change !== 0 && (
                    <span className={rating.change > 0 ? "good-ink" : "bad-ink"}> {rating.change > 0 ? "+" : ""}{rating.change}</span>
                  )}
                </span>
              )}
            </div>
            <p className="prompt">{phase === "intro" ? "Watch the opponent's move…" : phase === "solve" ? "Find the best move." : ""}</p>
            {phase === "solve" && <button className="link small" onClick={showSolution}>Show the solution</button>}

            {done && (
              <div className={`banner ${phase === "solved" ? "good" : "bad"}`}>
                <strong>{phase === "solved" ? "✓ Solved" : `✗ Not ${wrongSan ?? "this time"}`}</strong>
                {phase === "failed" && wrong && <span className="small">The move was {sanOf(p.moves.slice(0, idx).reduce(apply, p.fen), p.moves[idx])} (green).</span>}
                <span className="small muted">Puzzle rating {p.rating} · {p.themes.filter((t) => !["short", "long", "veryLong", "oneMove", "middlegame", "endgame", "opening", "master", "masterVsMaster", "superGM", "crushing", "advantage", "equality", "mate"].includes(t)).slice(0, 4).join(", ")}</span>
                {event === "mastered" && <span className="mastered-note">🎯 Set mastered: 8 of the last 10 solved. A short review comes back in a week.</span>}
                {event === "kept" && <span className="small good-ink">Review passed: still mastered.</span>}
                {event === "lost" && <span className="small bad-ink">Review missed: back to practising.</span>}
                <div className="row wrap">
                  <button className="small-btn" onClick={showSolution}>Replay the solution</button>
                  <button className="small-btn" onClick={() => { auto.stop(); clear(); setAnalysing(true); }}>Analyse with the engine</button>
                  {p.game_url && <a className="small" href={p.game_url} target="_blank" rel="noreferrer">The game on Lichess ↗</a>}
                </div>
                <AutoNextBar auto={auto} onNext={load} label="Next puzzle" />
              </div>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}
