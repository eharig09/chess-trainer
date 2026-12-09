import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type SafetyItem, type SafetyResult } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { PageLoading, InlineLoading } from "../../components/Loading";
import { formatTc } from "../../filters";
import { useResultFlash } from "../../lib/feedback";

type Phase = "ask" | "reply" | "done";

function after(fen: string, ucis: string[]): string {
  const c = new Chess(fen);
  for (const u of ucis) {
    try { c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }); } catch { break; }
  }
  return c.fen();
}

/** "Is my move safe?": the move I played in one of my games, drawn on the board. Safe, or show the punishment. */
export function SafetyCheck({ onExit }: { onExit: () => void }) {
  const [item, setItem] = useState<SafetyItem | null>(null);
  const [next, setNext] = useState<Promise<SafetyItem> | null>(null);
  const [phase, setPhase] = useState<Phase>("ask");
  const [res, setRes] = useState<SafetyResult | null>(null);
  const [step, setStep] = useState(0);         // plies of the refutation shown on the board
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tally, setTally] = useState({ n: 0, ok: 0 });
  const [today, setToday] = useState<{ done: number; goal: number } | null>(null);
  const [analysing, setAnalysing] = useState(false);
  const started = useRef(Date.now());
  const shown = useRef<{ game_id: string; ply: number }[]>([]);
  const flash = useResultFlash(res ? res.correct : null, res);

  const load = useCallback(async () => {
    setPhase("ask"); setRes(null); setStep(0); setError(null); setAnalysing(false);
    try {
      const p = next ?? api.safetyPosition(shown.current);
      setItem(null);
      const it = await p;
      setItem(it);
      started.current = Date.now();
      shown.current = [...shown.current, { game_id: it.game_id, ply: it.ply }].slice(-60);
      setNext(api.safetyPosition(shown.current));       // fetch the following one while this is being answered
    } catch {
      setError("No positions available yet: sync and analyse some games first.");
    }
  }, [next]);

  useEffect(() => {
    load();
    api.safetySummary().then((s) => setToday({ done: s.today.safety, goal: s.daily.safety })).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submit = async (saidUnsafe: boolean, reply: string | null) => {
    if (!item || busy) return;
    setBusy(true);
    try {
      const r = await api.safetyAnswer({ game_id: item.game_id, ply: item.ply, said_unsafe: saidUnsafe, reply_uci: reply,
        seconds: (Date.now() - started.current) / 1000 });
      setRes(r);
      setPhase("done");
      setStep(0);
      setTally((t) => ({ n: t.n + 1, ok: t.ok + (r.correct ? 1 : 0) }));
      setToday((t) => (t ? { ...t, done: t.done + 1 } : t));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || (tag === "BUTTON" && e.key === "Enter")) return;   // a focused button handles Enter
      if (analysing) return;               // the analysis board has its own keys
      if (phase === "done" && e.key.toLowerCase() === "a") setAnalysing(true);
      else if (phase === "ask" && e.key.toLowerCase() === "s") submit(false, null);
      else if (phase === "ask" && e.key.toLowerCase() === "n") setPhase("reply");
      else if (phase === "done" && e.key === "Enter") load();
      else if (phase === "done" && res?.line && e.key === "ArrowRight") setStep((k) => Math.min(res.line!.length, k + 1));
      else if (phase === "done" && res?.line && e.key === "ArrowLeft") setStep((k) => Math.max(0, k - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (error) return <section className="page"><p className="callout">{error}</p><button onClick={onExit}>Back</button></section>;
  if (!item) return <PageLoading label="Loading a move from your games…" board />;

  const them = item.color === "white" ? "black" : "white";
  const afterMine = after(item.fen, [item.move.uci]);
  let fen = item.fen;
  let lastMove: string | null = item.last_move?.uci ?? null;
  const arrows: BoardArrow[] = [];
  if (phase === "ask") {
    arrows.push({ from: item.move.uci.slice(0, 2), to: item.move.uci.slice(2, 4), kind: "info" });
  } else if (phase === "reply") {
    fen = afterMine; lastMove = item.move.uci;
  } else if (res) {
    const line = res.line ?? [];
    fen = after(afterMine, line.slice(0, step));
    lastMove = step > 0 ? line[step - 1] : item.move.uci;
    if (step === 0) {
      const first = line[0] ?? res.their_best?.uci;
      if (first) arrows.push({ from: first.slice(0, 2), to: first.slice(2, 4), kind: res.unsafe ? "bad" : "faint" });
    }
    if (res.reply && !res.reply.ok && step === 0 && res.reply.uci !== line[0])
      arrows.push({ from: res.reply.uci.slice(0, 2), to: res.reply.uci.slice(2, 4), kind: "faint" });
  }
  const g = item.game;
  const pct = (x: number | null | undefined) => (x == null ? "?" : `${Math.round(x)}%`);

  // a safe move I called unsafe: what's wrong with the reply I showed. Its win% is for that reply only, so it's named
  // only when the reply is clearly worse for them than their best one
  const notPunished = (r: SafetyResult) => {
    const { reply, their_best: best, win_after } = r;
    if (!reply) return "Nothing punishes it.";
    if (reply.uci === best?.uci) return `${reply.san} is their best reply, but it doesn't punish your move.`;
    if (reply.my_win_after != null && win_after != null && reply.my_win_after - win_after >= 5)
      return `${reply.san} would be a mistake by them: ${reply.answer ? `you answer ${reply.answer} and` : "you'd"} have about ${pct(reply.my_win_after)}.`;
    return `${reply.san} doesn't punish it.`;
  };

  const banner = res && (
    <div className={`banner ${res.correct ? "good" : "bad"}`}>
      <strong>{res.correct ? "✓ " : "✗ "}{res.unsafe ? `${item.move.label} wasn't safe` : `${item.move.label} was safe`}</strong>
      {res.unsafe ? (
        <>
          <span>
            {res.reply?.ok ? `Yes: ${res.reply.san} punishes it.` : res.said_unsafe
              ? res.reply ? `${res.reply.san} isn't the punishment.` : "You sensed it but didn't find the reply."
              : "It looked fine, but it wasn't."}
            {" "}They had <strong>{res.line_text ?? res.line_san?.join(" ")}</strong>
            {res.motifs?.length ? ` (${res.motifs.join(", ").toLowerCase()})` : ""}.
          </span>
          <span className="small">Your winning chances if both sides play well: {pct(res.win_before)} before {item.move.label}, {pct(res.win_after)} after.
            {res.better && <> Better was <strong>{res.better.san}</strong>.</>}</span>
          <span className="small muted">In the game: {res.opponent_found ? `they found it (${res.opponent_played})` : `they missed it and played ${res.opponent_played}`}.</span>
        </>
      ) : (
        <>
          <span>
            {res.said_unsafe ? notPunished(res) : "Right: nothing punishes it."}
            {res.their_best && res.reply?.uci !== res.their_best.uci && <> Their best reply is {res.their_best.san}.</>}
          </span>
          <span className="small">Your winning chances if both sides play well: {pct(res.win_before)} before {item.move.label}, {pct(res.win_after)} after.
            {" "}Something stays attacked, but it's defended well enough.</span>
        </>
      )}
    </div>
  );

  const head = (
    <header className="page-head">
      <div>
        <h1>Is my move safe?</h1>
        <p className="muted small">
          Moves you played in your games. Before a move leaves your hand: what can they do to me now?
          {tally.n > 0 && ` This sitting: ${tally.ok}/${tally.n} right.`}
          {today && ` Today: ${today.done}/${today.goal}.`}
        </p>
      </div>
      <button onClick={onExit}>End</button>
    </header>
  );

  if (analysing && res) {
    // my move, then their refutation (or best reply) as the main line; my wrong reply and the better move beside it
    const main = [item.move.uci, ...(res.line?.length ? res.line : res.their_best ? [res.their_best.uci] : [])];
    const extra: string[][] = [];
    if (res.reply && res.reply.uci !== main[1]) extra.push([item.move.uci, res.reply.uci]);
    if (res.better && res.better.uci !== item.move.uci) extra.push([res.better.uci]);
    return (
      <section className="page wide">
        {head}
        <AnalysisBoard id={`safe-${item.game_id}-${item.ply}`} startFen={item.fen} base={main} extra={extra}
          orientation={item.color} startAt={1} startTab="engine" onClose={() => setAnalysing(false)}>
          {banner}
          <p className="small muted">Main line: your move and {res.unsafe ? "the punishment" : "their best reply"}.
            {extra.length > 0 && ` Also in the tree: ${[res.reply && res.reply.uci !== main[1] ? `your reply ${res.reply.san}` : null,
              res.better && res.better.uci !== item.move.uci ? `the better move ${res.better.san}` : null].filter(Boolean).join(" and ")}.`}
            {" "}Drag pieces for either side to try your own lines.</p>
          <div className="row">
            <button className="primary" onClick={load}>Next move</button>
            <a className="small" href={`#/games/${item.game_id}`}>Open the game</a>
          </div>
        </AnalysisBoard>
      </section>
    );
  }

  return (
    <section className="page wide">
      {head}

      <div className="study" style={{ marginTop: "1rem" }}>
        <div className={`study-board ${flash}`}>
          <PieceBoard drawable id={`safe-${item.game_id}-${item.ply}-${phase}-${step}`} fen={fen} orientation={item.color}
            arrows={arrows} lastMove={lastMove} movableColor={phase === "reply" ? them : undefined} askPromotion
            onMove={phase === "reply" && !busy ? (u) => submit(true, u) : undefined} />
          <p className="small muted">
            From your game vs {g.opponent}{g.opp_elo ? ` (${g.opp_elo})` : ""} · {g.date} · {formatTc(g.time_control)}.
            You're {item.color}.{item.last_move && <> Their last move: <strong>{item.last_move.label}</strong>.</>}
          </p>
        </div>

        <aside className="study-side">
          {phase === "ask" && (
            <>
              <h2 style={{ margin: 0 }}>You're about to play <strong>{item.move.label}</strong> (blue arrow). Is it safe?</h2>
              <p className="small">Check what it leaves attacked or undefended, and their checks, captures and threats
                after it. If it isn't safe, you'll show their reply.</p>
              <div className="row">
                <button className="primary" onClick={() => submit(false, null)} disabled={busy}>Safe</button>
                <button className="primary" onClick={() => setPhase("reply")} disabled={busy}>Not safe</button>
              </div>
              <p className="small muted">Keys: S safe, N not safe, Enter for the next move.</p>
            </>
          )}
          {phase === "reply" && (
            <>
              <h2 style={{ margin: 0 }}>Show how {them === "white" ? "White" : "Black"} punishes {item.move.label}</h2>
              <p className="small">Play their move on the board.</p>
              <div className="row">
                {busy ? <InlineLoading label="Checking…" /> : <>
                  <button onClick={() => submit(true, null)}>I can't find it</button>
                  <button className="link small" onClick={() => setPhase("ask")}>Back</button>
                </>}
              </div>
            </>
          )}
          {phase === "done" && res && (
            <>
              {banner}
              {res.line && res.line.length > 1 && (
                <div className="row small">
                  <button onClick={() => setStep(0)} disabled={step === 0}>⏮</button>
                  <button onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>←</button>
                  <span className="muted">{step === 0 ? "after your move" : `${step}/${res.line.length}: ${res.line_san?.[step - 1] ?? ""}`}</span>
                  <button onClick={() => setStep(Math.min(res.line!.length, step + 1))} disabled={step >= res.line.length}>→</button>
                </div>
              )}
              <div className="row">
                <button className="primary" onClick={load} autoFocus>Next move</button>
                <button onClick={() => setAnalysing(true)} title="Explore the position with the engine (A)">Analyse with the engine</button>
                <a className="small" href={`#/games/${item.game_id}`}>Open the game</a>
              </div>
              <p className="small muted">Keys: ←/→ step through the line, A analyse, Enter next move.</p>
            </>
          )}
        </aside>
      </div>
    </section>
  );
}
