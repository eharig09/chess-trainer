import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type RepertoireItem, type RepMoment, type Side } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { formatLine, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { START_FEN } from "../../lib/lines";
import { useResultFlash } from "../../lib/feedback";
import { InlineLoading } from "../../components/Loading";

const mv = (c: Chess, u: string) => c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
const epd3 = (fen: string) => fen.split(" ").slice(0, 3).join(" ");

function fenAfter(path: string[]): string {
  const c = new Chess(START_FEN);
  for (const u of path) mv(c, u);
  return c.fen();
}

function sanLine(path: string[]): string {
  const c = new Chess(START_FEN);
  return path.map((u) => mv(c, u).san).join(" ");
}

const moveNo = (ply: number, san: string) => `${Math.floor(ply / 2) + 1}${ply % 2 === 0 ? "." : "..."}${san}`;

/** Every position in my lines (matched by position, so any move order reaching it counts): my moves there and the
 *  names of the lines through it. */
function positionIndex(items: RepertoireItem[]): Map<string, { moves: Set<string>; names: Set<string> }> {
  const idx = new Map<string, { moves: Set<string>; names: Set<string> }>();
  const at = (fen: string) => {
    const k = epd3(fen);
    if (!idx.has(k)) idx.set(k, { moves: new Set(), names: new Set() });
    return idx.get(k)!;
  };
  for (const i of items) {
    const c = new Chess(START_FEN);
    const name = i.chapter ?? i.name;
    for (const u of i.path.split(" ")) {
      const e = at(c.fen());
      e.moves.add(u);
      if (name) e.names.add(name);
      try { mv(c, u); } catch { break; }
    }
    if (name) at(c.fen()).names.add(name);
  }
  return idx;
}

type Wrong = { uci: string; expected: string; kind: "slip" | "mine" | "transpose"; why?: string; into?: string };

/** Play my side of one repertoire line from memory; the opponent's moves come from the line.
 *  Other move orders the engine check found harmless are accepted and the drill follows them back to the line;
 *  a move from another of my lines, or one that transposes into my lines, is pointed out but isn't a slip.
 *  With `practice`, drill that one line (from the explorer) without recording anything.
 *  With `only`, drill that one line of my repertoire (a follow-up from a game review), recorded as usual.
 *  With `random`, drill any of my lines on demand, due or not: a clean run leaves its schedule alone, a slip brings it back tomorrow.
 *  With `queue`, drill those lines (a chapter) one after another, due ones first: a due line is recorded as usual, the
 *  others as practice. `onRequeue` drills the slipped ones again. */
export type QueueLine = RepertoireItem & { is_due?: boolean };
export function RepertoireDrill({ color, onExit, practice, only, random, queue, onRequeue }: {
  color: Side; onExit: () => void; practice?: { path: string[]; name?: string | null }; only?: RepertoireItem; random?: boolean;
  queue?: { title: string; lines: QueueLine[] }; onRequeue?: (lines: QueueLine[]) => void;
}) {
  const [items, setItems] = useState<RepertoireItem[]>([]);
  const [moments, setMoments] = useState<{ lines: Record<string, RepMoment[]>; pending: number }>({ lines: {}, pending: 0 });
  const [line, setLine] = useState<RepertoireItem | null>(null);
  const [seq, setSeq] = useState<string[]>([]);       // the line as it is being played (another order spliced in)
  const [due, setDue] = useState(0);
  const [waiting, setWaiting] = useState(0);          // due lines held over for a later day (cap a day)
  const [cap, setCap] = useState(12);
  const [extra, setExtra] = useState(false);          // keep going past today's share
  const [path, setPath] = useState<string[]>([]);
  const [mistakes, setMistakes] = useState(0);
  const [wrong, setWrong] = useState<Wrong | null>(null);
  const [note, setNote] = useState<{ kind: "key" | "order"; text: string } | null>(null);
  const [result, setResult] = useState<{ ok: boolean; due: string } | null>(null);
  const [empty, setEmpty] = useState(false);
  const [anyLine, setAnyLine] = useState(!!random);   // practice from all my lines, not just the due ones
  const [offLine, setOffLine] = useState<{ at: string[]; uci: string; expected: string }[]>([]);   // my moves off the line
  const [explore, setExplore] = useState<{ at: number } | null>(null);   // the line on an analysis board, opened this many moves in
  const flashCls = useResultFlash(result ? result.ok : wrong?.kind === "slip" ? false : null, result ?? wrong);
  const timer = useRef<number | null>(null);
  const lastId = useRef<number | undefined>(undefined);   // the line just drilled: the next one comes from another branch
  // a chapter drill: due lines first, each group in random order
  const [order] = useState<QueueLine[]>(() => {
    const mix = (ls: QueueLine[]) => ls.map((l) => [Math.random(), l] as const).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
    const ls = queue?.lines ?? [];
    return [...mix(ls.filter((l) => l.is_due !== false)), ...mix(ls.filter((l) => l.is_due === false))];
  });
  const pos = useRef(0);
  const [tally, setTally] = useState<{ clean: number; slipped: QueueLine[] }>({ clean: 0, slipped: [] });
  const [finished, setFinished] = useState(false);
  const isPractice = (l: RepertoireItem) => anyLine || (!!queue && (l as QueueLine).is_due === false);

  useEffect(() => { api.repertoire(color).then(setItems); api.repMoments(color).then(setMoments).catch(() => {}); }, [color]);
  const index = useMemo(() => positionIndex(items), [items]);

  const begin = (l: RepertoireItem | null) => { setLine(l); setSeq(l ? l.path.split(" ") : []); };
  const next = useCallback(async () => {
    setPath([]); setMistakes(0); setWrong(null); setResult(null); setNote(null); setOffLine([]); setExplore(null);
    if (practice) {
      begin({ id: -1, color, path: practice.path.join(" "), san_line: sanLine(practice.path), name: practice.name ?? null, source: "current" } as RepertoireItem);
      return;
    }
    if (only) { begin(only); return; }
    if (queue) {
      if (pos.current >= order.length) { setFinished(true); setLine(null); return; }
      begin(order[pos.current++]);
      return;
    }
    const r = await api.repDrillNext(color, lastId.current, anyLine, extra);
    lastId.current = r.line?.id;
    setDue(r.due); setWaiting(r.waiting ?? 0); setCap(r.cap ?? 12);
    begin(r.line);
    setEmpty(!r.line);
  }, [color, anyLine, extra]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { next(); }, [next]);

  const myTurn = (path.length % 2 === 0) === (color === "white");
  const done = !!line && seq.length > 0 && path.length >= seq.length;
  const lineMoments = line ? moments.lines[line.path] ?? [] : [];

  // the opponent's moves come from the line being drilled
  useEffect(() => {
    if (!line || done || myTurn || wrong) return;
    timer.current = window.setTimeout(() => setPath((p) => [...p, seq[p.length]]), 450);
    return () => { if (timer.current) window.clearTimeout(timer.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [line, path, myTurn, wrong, done]);

  useEffect(() => {
    if (!line || !done || result) return;
    if (practice) { setResult({ ok: mistakes === 0, due: "" }); return; }
    const ok = mistakes === 0, prac = isPractice(line);
    if (queue) setTally((t) => ok ? { ...t, clean: t.clean + 1 } : { ...t, slipped: [...t.slipped, line] });
    api.repDrillDone(line.id, ok, prac).then((r) => setResult({ ok, due: prac && ok ? "" : r.due ?? "" }));
  }, [done]); // eslint-disable-line react-hooks/exhaustive-deps

  const lines = (n: number) => `${n} line${n === 1 ? "" : "s"}`;
  if (queue && finished) return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>{queue.title}</h2>
      <p><strong>{tally.clean} of {lines(order.length)} played from memory.</strong></p>
      {tally.slipped.length > 0 ? <>
        <p className="small muted">Slipped (each comes back for a drill tomorrow):</p>
        <ul className="plain small">{tally.slipped.map((l) => <li key={l.id}>{formatLine(l.san_line.split(" "))}</li>)}</ul>
      </> : <p className="small muted">A clean chapter.</p>}
      <div className="row">
        {tally.slipped.length > 0 && onRequeue &&
          <button className="primary" onClick={() => onRequeue(tally.slipped.map((l) => ({ ...l, is_due: false })))}>
            Drill the {lines(tally.slipped.length)} I slipped on again</button>}
        <button className={tally.slipped.length ? "" : "primary"} onClick={onExit}>Back to the chapters</button>
      </div>
    </div>
  );
  if (empty) return (
    <div className="card">
      <p>{anyLine ? `You have no ${color} lines yet.`
        : waiting ? `That's today's share of your ${color} lines done.` : `No ${color} lines are due for a drill today.`}</p>
      {!anyLine && waiting > 0 && <p className="small muted">{lines(waiting)} more {waiting === 1 ? "is" : "are"} due but
        held over: you drill {cap} lines a day, the ones you slipped on first, so a big batch spreads over the next few days.
        You can keep going now if you have the time.</p>}
      {!anyLine && !waiting && <p className="small muted">You can still practise: any of your lines, in random order. A clean
        run won't change when a line is next due; a slip brings it back tomorrow.</p>}
      <div className="row">
        {!anyLine && waiting > 0 && <button className="primary" onClick={() => setExtra(true)}>Keep going: {lines(waiting)} waiting</button>}
        {!anyLine && <button className={waiting ? "" : "primary"} onClick={() => setAnyLine(true)}>Practise random {color} lines</button>}
        <button onClick={onExit}>Back</button>
      </div>
    </div>
  );
  if (!line) return <InlineLoading label="Loading…" />;

  const fen = fenAfter(path);
  const sanOf = (u: string) => { try { return mv(new Chess(fen), u).san; } catch { return u; } };
  const here = lineMoments.find((m) => epd3(m.epd + " 0 1") === epd3(fen));

  const play = (uci: string) => {
    if (!myTurn || done || wrong) return;
    const k = path.length;
    const expected = seq[k];
    const offTheLine = (w: Wrong) => { setWrong(w); setOffLine([...offLine, { at: path, uci, expected }]); };
    if (uci === expected) {
      setPath([...path, uci]);
      setNote(here?.kind === "key" && here.why ? { kind: "key", text: here.why } : null);
      return;
    }
    const alt = here?.alts.find((a) => a.uci === uci);
    if (alt) {
      // another order the engine check found harmless: follow it back to the line
      setSeq([...seq.slice(0, k), ...alt.seq, ...seq.slice(k + alt.seq.length)]);
      setPath([...path, uci]);
      setNote({ kind: "order", text: `${alt.san} first is a different move order (the line plays ${sanOf(expected)} here). It's fine, and it comes back to the line.` });
      return;
    }
    if (index.get(epd3(fen))?.moves.has(uci)) { offTheLine({ uci, expected, kind: "mine" }); return; }
    let after = "";
    try { const c = new Chess(fen); mv(c, uci); after = epd3(c.fen()); } catch { /* illegal moves never arrive */ }
    const into = index.get(after);
    if (into) {
      offTheLine({ uci, expected, kind: "transpose", into: [...into.names][0] });
      return;
    }
    const bad = here?.bad.find((b) => b.uci === uci);
    setMistakes(mistakes + 1);
    offTheLine({ uci, expected, kind: "slip",
      why: bad ? `${bad.san} here ${bad.reply ? `allows ${bad.reply}` : "is worse"}: about ${(bad.loss / 100).toFixed(1)} pawns worse.`
        : here?.kind === "key" ? here.why ?? undefined : undefined });
  };

  const arrows: BoardArrow[] = wrong ? [
    { from: wrong.uci.slice(0, 2), to: wrong.uci.slice(2, 4), kind: wrong.kind === "slip" ? "bad" : "info" },
    { from: wrong.expected.slice(0, 2), to: wrong.expected.slice(2, 4), kind: "good" },
  ] : [];
  const keys = lineMoments.filter((m) => m.kind === "key");
  const linePath = line.path.split(" ");
  const keyBefore = (m: RepMoment) => linePath.slice(0, m.ply).join(" ");     // the position where the key move is played
  const keyPaths = new Set(keys.map((m) => linePath.slice(0, m.ply + 1).join(" ")));

  if (explore) {
    // the line as played is the main line; the repertoire's own order (if I took another) and my moves off it beside it
    const extra = [...(seq.join(" ") !== line.path ? [linePath] : []), ...offLine.map((w) => [...w.at, w.uci])];
    const sanAt = (at: string[], u: string) => { try { return mv(new Chess(fenAfter(at)), u).san; } catch { return u; } };
    return (
      <AnalysisBoard id={`rep-${line.id}-${line.path}`} startFen={START_FEN} base={seq} extra={extra} orientation={color}
        startAt={explore.at} startTab="main" mainLabel="Line" onClose={() => setExplore(null)}
        closeLabel={done ? "← Back to the result" : "← Back to the drill"}
        markClass={(p) => (keyPaths.has(p.join(" ")) ? "key-move" : "")}
        arrowsAt={(at) => keys.filter((m) => keyBefore(m) === at.join(" "))
          .map((m) => ({ from: m.uci.slice(0, 2), to: m.uci.slice(2, 4), kind: "good" as const }))}>
        {({ path: at, goTo }) => {
          const here = at.join(" ");
          const current = keys.find((m) => keyBefore(m) === here || linePath.slice(0, m.ply + 1).join(" ") === here);
          return (
            <>
              <h2 style={{ margin: 0 }}>{line.chapter ?? line.name ?? "Repertoire line"}</h2>
              <p className="small muted">Main line: this line{seq.join(" ") !== line.path ? " in the order you played it (the repertoire's order is beside it)" : ""}
                {offLine.length ? ", with your moves off it in the tree" : ""}. Drag pieces for either side to try other moves;
                the Engine lines tab shows what the engine thinks of the position.</p>
              {current && (
                <p className="small drill-note key"><strong>Key move: {moveNo(current.ply, current.san)}!</strong> {current.why}</p>
              )}
              {keys.length > 0 ? (
                <div className="small">
                  <strong>Key moves</strong> <span className="muted">(click one to see it on the board, green arrow)</span>
                  <ul className="plain key-jumps">{keys.map((m) => (
                    <li key={m.ply} className={current === m ? "on" : ""}>
                      <button className="link" onClick={() => goTo(linePath.slice(0, m.ply))}><strong>{moveNo(m.ply, m.san)}</strong></button> {m.why}
                    </li>
                  ))}</ul>
                </div>
              ) : <p className="small muted">{moments.pending > 0 ? "The engine is still checking your lines for key moves." : "No key moves in this line: other orders and moves here cost little."}</p>}
              {offLine.length > 0 && (
                <div className="small">
                  <strong>Your moves off the line</strong>
                  <ul className="plain key-jumps">{offLine.map((w, i) => (
                    <li key={i}>
                      <button className="link" onClick={() => goTo([...w.at, w.uci])}><strong>{moveNo(w.at.length, sanAt(w.at, w.uci))}</strong></button>
                      {" "}instead of <button className="link" onClick={() => goTo([...w.at, w.expected])}>{sanAt(w.at, w.expected)}</button>
                    </li>
                  ))}</ul>
                </div>
              )}
              <div className="row">
                {done ? <>
                  <button className="primary" onClick={next}>{practice || only ? "Again" : queue && pos.current >= order.length ? "Finish" : "Next line"}</button>
                  <button onClick={onExit}>Done</button>
                </> : <button className="primary" onClick={() => setExplore(null)}>Back to the drill</button>}
              </div>
            </>
          );
        }}
      </AnalysisBoard>
    );
  }

  return (
    <div className="study">
      <div className={`study-board ${flashCls}`}>
        <PieceBoard drawable id={`drill-${line.id}`} fen={fen} orientation={color} movableColor={color}
          lastMove={path[path.length - 1] ?? null} arrows={arrows} onMove={myTurn && !done && !wrong ? play : undefined} />
        <p className="small muted">{formatLine(path.length ? sanLine(path).split(" ") : [])}</p>
      </div>
      <aside className="study-side">
        <div className="row spread">
          <h2 style={{ margin: 0 }}>{queue?.title ?? line.chapter ?? line.name ?? "Repertoire line"}</h2>
          <button onClick={onExit}>Back</button>
        </div>
        <p className="small muted">{practice ? "Practice from the explorer: nothing is recorded."
          : queue ? `Chapter drill: line ${pos.current} of ${order.length}. ${isPractice(line)
            ? "This line isn't due, so it's practice: a clean run won't change when it's next due; a slip brings it back tomorrow."
            : "This line is due, so it's recorded as usual."}`
          : only ? "The line you left in your game."
          : anyLine ? `Random practice from all your ${color} lines (${due} due). A clean run won't change when a line is next due; a slip brings it back tomorrow.`
          : extra ? `Keeping going past today's share: ${lines(waiting)} held over.`
          : `${lines(due)} left in today's share${waiting ? ` (${waiting} more wait for the next days: ${cap} a day)` : ""}.`}{" "}
          Play your moves from memory; your opponent follows the line. Harmless move orders are accepted.</p>
        {!practice && !lineMoments.length && moments.pending > 0 &&
          <p className="small muted">The engine is still checking your lines, so other move orders in this one aren't recognised yet.</p>}
        {!done && !wrong && <p className="prompt">{myTurn ? "Your move." : "Opponent is moving…"}</p>}
        {note && !wrong && (
          <p className={`small drill-note ${note.kind}`}>
            {note.kind === "key" ? <><strong>✓ Key move.</strong> {note.text}</> : <><strong>Different order.</strong> {note.text}</>}
          </p>
        )}
        {wrong && (
          <div className={`banner ${wrong.kind === "slip" ? "bad" : ""}`}>
            <strong>{wrong.kind === "mine" ? `${sanOf(wrong.uci)} is in another of your lines`
              : wrong.kind === "transpose" ? `${sanOf(wrong.uci)} transposes into ${wrong.into ? `your ${wrong.into} line` : "another of your lines"}`
              : `✗ ${sanOf(wrong.uci)} isn't your move here`}</strong>
            {wrong.why && <span>{wrong.why}</span>}
            <span>This line plays <strong>{sanOf(wrong.expected)}</strong> (green){wrong.kind !== "slip" ? ", so the drill continues with that. Not counted as a slip." : "."}</span>
            <div className="row">
              <button className="primary" onClick={() => { setPath([...path, wrong.expected]); setWrong(null); setNote(null); }}>Continue</button>
              <button onClick={() => setExplore({ at: path.length })}>Explore the line</button>
            </div>
          </div>
        )}
        {done && result && (
          <div className={`banner ${result.ok ? "good" : "bad"}`}>
            <strong>{result.ok ? "✓ Line played from memory" : `Line finished with ${mistakes} slip${mistakes === 1 ? "" : "s"}`}</strong>
            {result.due && <span className="small">Next drill of this line: {result.due}.</span>}
            {isPractice(line) && result.ok && <span className="small">Practice only: its schedule is unchanged.</span>}
            {keys.length > 0 && (
              <div className="small">
                <strong>Key moves in this line</strong>
                <ul className="plain">{keys.map((m) => <li key={m.ply}>
                  <button className="link" title="See it on the board" onClick={() => setExplore({ at: m.ply })}><strong>{moveNo(m.ply, m.san)}</strong></button> {m.why}
                </li>)}</ul>
              </div>
            )}
            <div className="row">
              <button className="primary" onClick={next} autoFocus>{practice || only ? "Again" : queue && pos.current >= order.length ? "Finish" : "Next line"}</button>
              <button onClick={() => setExplore({ at: offLine[0]?.at.length ?? 0 })}>Explore the line</button>
              <button onClick={onExit}>Done</button>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
