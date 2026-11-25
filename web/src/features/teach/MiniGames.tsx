// The plan's mini-games: pawn races, opposition and queen-vs-pawns (played with the endgame coach),
// find every check, spot the undefended pieces (positions from my games), and full games from a finished
// opening or without queens (against a weak engine, or two players on one board).
import { Chess } from "chess.js";
import { useEffect, useRef, useState } from "react";
import type { Side } from "../../api";
import { PieceBoard, type BoardArrow, type SquareMark } from "../../components/PieceBoard";
import { teachApi, type MiniGameInfo, type MiniGameRound } from "./teachApi";
import { PageLoading } from "../../components/Loading";

const sideName = (s: Side) => (s === "white" ? "White" : "Black");

export function MiniGame({ game }: { game: string }) {
  const [info, setInfo] = useState<MiniGameInfo | null>(null);
  const [round, setRound] = useState<MiniGameRound | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const next = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await teachApi.minigame(game);
      if (r.how === "endgame" && r.study_id) {
        window.location.hash = `#/endgames/study/${encodeURIComponent(r.study_id)}?mode=train`;
        return;
      }
      setRound(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    teachApi.overview().then((o) => {
      const g = o.minigames[game];
      setInfo(g ?? null);
      if (g && g.how !== "endgame") next();
    }).catch(() => setError("Couldn't load the mini-game."));
  }, [game]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error && !round) return (
    <section className="page"><a href="#/teach" className="back">← Teaching</a><p className="callout">{error}</p>
      <button onClick={next}>Try again</button></section>
  );
  if (!info) return <PageLoading label="Loading…" board />;

  return (
    <section className="page wide teach">
      <header className="page-head compact">
        <div>
          <a href="#/teach" className="back">← Teaching</a>
          <h1>{info.title}</h1>
          <p className="muted small">{info.text}</p>
        </div>
      </header>
      {info.how === "endgame" && (
        <div className="card" style={{ maxWidth: 640 }}>
          <p>Each round is a fresh position checked with the endgame tablebase, played against the coach. After it, use
            <strong> New position like this</strong> for another round.</p>
          {error && <p className="callout">{error}</p>}
          <button className="primary big" onClick={next} disabled={busy}>{busy ? "Finding a position…" : "Start"}</button>
        </div>
      )}
      {round?.how === "checks" && <ChecksGame key={round.fen} r={round} onNext={next} busy={busy} />}
      {round?.how === "undefended" && <UndefendedGame key={round.fen} r={round} onNext={next} busy={busy} />}
      {round?.how === "play" && round.start && <PlayGame key={game} game={game} r={round} />}
    </section>
  );
}

// ---------------------------------------------------------------- find every check
function ChecksGame({ r, onNext, busy }: { r: MiniGameRound; onNext: () => void; busy: boolean }) {
  const all = r.checks ?? [];
  const side = r.side ?? "white";
  const [found, setFound] = useState<string[]>([]);
  const [msg, setMsg] = useState<{ text: string; bad: boolean } | null>(null);
  const [done, setDone] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);
  const finished = done || found.length === all.length;

  const play = (uci: string) => {
    if (finished) return;
    const hit = all.find((c) => c.uci === uci || c.uci.slice(0, 4) === uci.slice(0, 4));
    const c = new Chess(r.fen!);
    let san = uci;
    try { san = c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] ?? "q" }).san; } catch { /* legal by now */ }
    if (!hit) {
      setMsg({ text: `${san} isn't a check.`, bad: true });
      setFlash(uci);
      window.setTimeout(() => setFlash(null), 900);
    } else if (found.includes(hit.uci)) {
      setMsg({ text: `${hit.san}: already found.`, bad: false });
    } else {
      setFound([...found, hit.uci]);
      setMsg({ text: `✓ ${hit.san}`, bad: false });
    }
  };
  const arrows: BoardArrow[] = [
    ...found.map((u) => ({ from: u.slice(0, 2), to: u.slice(2, 4), kind: "good" as const })),
    ...(finished ? all.filter((c) => !found.includes(c.uci)).map((c) => ({ from: c.uci.slice(0, 2), to: c.uci.slice(2, 4), kind: "bad" as const })) : []),
    ...(flash ? [{ from: flash.slice(0, 2), to: flash.slice(2, 4), kind: "bad" as const }] : []),
  ];
  const missed = all.filter((c) => !found.includes(c.uci));
  return (
    <div className="study">
      <div className="study-board">
        <PieceBoard id="mg-checks" fen={r.fen!} orientation={side} movableColor={side} arrows={arrows} onMove={play} drawable />
        <p className="small muted">{r.source}</p>
      </div>
      <aside className="study-side">
        <h2 style={{ margin: 0 }}>{sideName(side)} to move: find every check</h2>
        <p className="small">Play each check on the board; the piece goes back and the check is marked. Look at every
          piece, captures that check, and discovered checks.</p>
        <div className="tiles compact">
          <div className="tile"><span className="tile-num">{found.length}</span><span className="tile-label">checks found</span></div>
          {finished && <div className="tile"><span className="tile-num">{all.length}</span><span className="tile-label">in the position</span></div>}
        </div>
        {msg && !finished && <p className={msg.bad ? "bad-ink" : "good-ink"}>{msg.text}</p>}
        {finished ? (
          <div className={`banner ${missed.length ? "bad" : "good"}`}>
            <strong>{missed.length ? `You found ${found.length} of ${all.length}.` : `All ${all.length} checks!`}</strong>
            {missed.length > 0 && <span>Missed (red): {missed.map((c) => c.san).join(", ")}</span>}
            <span className="small">Teaching it: ask "Which pieces can reach the king's lines?" before any move is played.</span>
            <div className="row"><button className="primary" onClick={onNext} disabled={busy}>Next position</button></div>
          </div>
        ) : (
          <button onClick={() => setDone(true)}>I've found them all</button>
        )}
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------- spot the undefended pieces
function UndefendedGame({ r, onNext, busy }: { r: MiniGameRound; onNext: () => void; busy: boolean }) {
  const truth = new Set(r.undefended ?? []);
  const hanging = new Set(r.hanging ?? []);
  const side = r.side ?? "white";
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [checked, setChecked] = useState(false);
  const pieces = new Set(new Chess(r.fen!).board().flat().filter((p) => p && p.type !== "k").map((p) => p!.square as string));

  const toggle = (sq: string) => {
    if (checked || !pieces.has(sq)) return;
    const n = new Set(picked);
    if (n.has(sq)) n.delete(sq); else n.add(sq);
    setPicked(n);
  };
  const marks: Record<string, SquareMark> = {};
  if (!checked) picked.forEach((s) => { marks[s] = "pick"; });
  else {
    truth.forEach((s) => { marks[s] = picked.has(s) ? "good" : "miss"; });
    picked.forEach((s) => { if (!truth.has(s)) marks[s] = "bad"; });
  }
  const right = [...picked].filter((s) => truth.has(s)).length;
  const wrong = picked.size - right;
  const missed = [...truth].filter((s) => !picked.has(s));
  return (
    <div className="study">
      <div className="study-board">
        <PieceBoard id="mg-loose" fen={r.fen!} orientation={side} marks={marks} onSquareClick={toggle} />
        <p className="small muted">{r.source} · {sideName(side)} to move</p>
      </div>
      <aside className="study-side">
        <h2 style={{ margin: 0 }}>Click every undefended piece</h2>
        <p className="small">Both colours, not the kings: a piece is undefended when no piece of its own colour protects
          it. Undefended pieces are the ones that get forked, skewered or simply taken.</p>
        <p className="small muted">{picked.size} picked</p>
        {checked ? (
          <div className={`banner ${wrong || missed.length ? "bad" : "good"}`}>
            <strong>{right} of {truth.size} found{wrong ? `, ${wrong} defended piece${wrong > 1 ? "s" : ""} picked` : ""}.</strong>
            <span className="small">Green: found. Orange: missed{wrong ? ". Red: actually defended" : ""}.</span>
            {hanging.size > 0
              ? <span>Can simply be taken right now (attacked and undefended): <strong>{[...hanging].join(", ")}</strong>.</span>
              : <span>None of them is attacked yet, but each is a target for a fork or a double attack.</span>}
            <div className="row"><button className="primary" onClick={onNext} disabled={busy}>Next position</button></div>
          </div>
        ) : (
          <div className="row">
            <button className="primary" onClick={() => setChecked(true)}>Check</button>
            {picked.size > 0 && <button onClick={() => setPicked(new Set())}>Clear</button>}
          </div>
        )}
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------- play a game (from an opening, or without queens)
const LEVEL_NAMES = ["", "Beginner", "Casual", "Club", "Strong", "Very strong"];

function PlayGame({ game, r }: { game: string; r: MiniGameRound }) {
  const starts = r.starts ?? (r.start ? [r.start] : []);
  const [start, setStart] = useState(r.start!);
  const startTurn: Side = new Chess(start.fen).turn() === "w" ? "white" : "black";
  const [me, setMe] = useState<Side>(start.side ?? startTurn);
  const [opp, setOpp] = useState<"engine" | "human">("engine");
  const [level, setLevel] = useState(2);
  const [moves, setMoves] = useState<string[]>([]);
  const [thinking, setThinking] = useState(false);
  const token = useRef(0);

  const c = new Chess(start.fen);
  const sans: string[] = [];
  for (const u of moves) sans.push(c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san);
  const fen = c.fen();
  const turn: Side = c.turn() === "w" ? "white" : "black";
  const over = c.isGameOver();
  const result = c.isCheckmate() ? `Checkmate: ${turn === "white" ? "Black" : "White"} wins.`
    : c.isStalemate() ? "Stalemate: draw." : c.isThreefoldRepetition() ? "Draw by repetition."
    : c.isInsufficientMaterial() ? "Draw: not enough material." : c.isDraw() ? "Draw (fifty-move rule)." : null;

  useEffect(() => {
    if (opp !== "engine" || over || turn === me || thinking) return;
    const t = ++token.current;
    setThinking(true);
    teachApi.engineMove(fen, level).then((m) => {
      if (t === token.current && m.uci) setMoves((ms) => [...ms, m.uci!]);
    }).finally(() => { if (t === token.current) setThinking(false); });
  }, [fen, opp, me, level, over, turn, thinking]);

  const restart = (s = start, side?: Side) => {
    token.current++; setThinking(false); setStart(s); setMoves([]);
    if (side) setMe(side);
  };
  const undo = () => {
    token.current++;
    setThinking(false);
    setMoves((ms) => {
      if (opp === "human") return ms.slice(0, -1);
      // back to my previous turn: drop the engine's reply (if any) and my last move
      const sideAfter = (k: number): Side => ((startTurn === "white") === (k % 2 === 0) ? "white" : "black");
      let k = ms.length - 1;
      while (k > 0 && sideAfter(k) !== me) k--;
      return ms.slice(0, Math.max(0, k));
    });
  };
  const startPly = (new Chess(start.fen).turn() === "w" ? 0 : 1) + 2 * (Number(start.fen.split(" ")[5]) - 1);
  const movable: Side = opp === "human" ? turn : me;

  return (
    <div className="study">
      <div className="study-board">
        <PieceBoard id={`mg-play-${game}`} fen={fen} orientation={me} movableColor={movable} askPromotion drawable
          lastMove={moves[moves.length - 1] ?? null}
          onMove={!over && !thinking && (opp === "human" || turn === me) ? (u) => setMoves([...moves, u]) : undefined} />
        <p className="small muted">{start.name}{start.moves ? `: ${start.moves}` : ""}</p>
      </div>
      <aside className="study-side">
        {game === "opening" && starts.length > 1 && (
          <label className="field-block"><span>Start from</span>
            <select value={start.name} onChange={(e) => { const s = starts.find((x) => x.name === e.target.value)!; restart(s, s.side); }}>
              {starts.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}
            </select>
          </label>
        )}
        <div className="row wrap">
          <div className="seg" role="group" aria-label="Opponent">
            <button aria-pressed={opp === "engine"} onClick={() => setOpp("engine")}>vs engine</button>
            <button aria-pressed={opp === "human"} onClick={() => { token.current++; setThinking(false); setOpp("human"); }}>Two players</button>
          </div>
          <div className="seg" role="group" aria-label="Your side">
            {(["white", "black"] as Side[]).map((s) => (
              <button key={s} aria-pressed={me === s} onClick={() => { setMe(s); restart(); }}>{opp === "human" ? `${sideName(s)} at the bottom` : `I play ${s}`}</button>
            ))}
          </div>
        </div>
        {opp === "engine" && (
          <label className="field-block"><span>Engine strength: {LEVEL_NAMES[level]}</span>
            <input type="range" min={1} max={5} value={level} onChange={(e) => setLevel(+e.target.value)} />
          </label>
        )}
        <p className={result ? "banner good" : ""} style={{ margin: 0 }}>
          {result ?? (thinking ? "Engine is thinking…" : `${sideName(turn)} to move${c.inCheck() ? " (check)" : ""}.`)}
        </p>
        <div className="card game-moves">
          <p className="small game-text">
            {sans.length === 0 ? <span className="muted">Moves appear here.</span> : sans.map((s, i) => {
              const ply = startPly + i;
              return <span key={i}>{ply % 2 === 0 ? `${ply / 2 + 1}.` : i === 0 ? `${(ply + 1) / 2}…` : ""}{s} </span>;
            })}
          </p>
        </div>
        <div className="row">
          <button onClick={undo} disabled={!moves.length}>Take back</button>
          <button onClick={() => restart()}>Restart</button>
        </div>
        <p className="small muted">{game === "noqueens"
          ? "Without queens there are fewer early attacks: watch development, the centre and king safety."
          : "Ask before each move: what changed after their move? What does each side want to do next?"}</p>
      </aside>
    </div>
  );
}
