import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type RepertoireItem, type Side } from "../../api";
import { formatLine, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { addPath, emptyTree, nodeAt, START_FEN, type LineNode, type LineTree } from "../../lib/lines";
import { useResultFlash } from "../../lib/feedback";
import { InlineLoading } from "../../components/Loading";

function fenAfter(path: string[]): string {
  const c = new Chess(START_FEN);
  for (const u of path) c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
  return c.fen();
}

function sanLine(path: string[]): string {
  const c = new Chess(START_FEN);
  return path.map((u) => c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san).join(" ");
}

/** Play my side of one repertoire line from memory; the opponent's moves come from the line.
 *  With `practice`, drill that one line (from the explorer) without recording anything.
 *  With `only`, drill that one line of my repertoire (a follow-up from a game review), recorded as usual.
 *  With `random`, drill any of my lines on demand, due or not: a clean run leaves its schedule alone, a slip brings it back tomorrow. */
export function RepertoireDrill({ color, onExit, practice, only, random }: {
  color: Side; onExit: () => void; practice?: { path: string[]; name?: string | null }; only?: RepertoireItem; random?: boolean;
}) {
  const [items, setItems] = useState<RepertoireItem[]>([]);
  const [line, setLine] = useState<RepertoireItem | null>(null);
  const [due, setDue] = useState(0);
  const [path, setPath] = useState<string[]>([]);
  const [mistakes, setMistakes] = useState(0);
  const [wrong, setWrong] = useState<{ uci: string; expected: string[]; alt?: boolean } | null>(null);
  const [result, setResult] = useState<{ ok: boolean; due: string } | null>(null);
  const [empty, setEmpty] = useState(false);
  const [anyLine, setAnyLine] = useState(!!random);   // practice from all my lines, not just the due ones
  const flashCls = useResultFlash(result ? result.ok : wrong && !wrong.alt ? false : null, result ?? wrong);
  const timer = useRef<number | null>(null);
  const lastId = useRef<number | undefined>(undefined);   // the line just drilled: the next one comes from another branch

  useEffect(() => { api.repertoire(color).then(setItems); }, [color]);
  const tree: LineTree = useMemo(() => {
    let t = emptyTree();
    for (const i of items) t = addPath(t, START_FEN, i.path.split(" "));
    return t;
  }, [items]);

  const next = useCallback(async () => {
    setPath([]); setMistakes(0); setWrong(null); setResult(null);
    if (practice) {
      setLine({ id: -1, color, path: practice.path.join(" "), san_line: sanLine(practice.path), name: practice.name ?? null, source: "current" } as RepertoireItem);
      return;
    }
    if (only) { setLine(only); return; }
    const r = await api.repDrillNext(color, lastId.current, anyLine);
    lastId.current = r.line?.id;
    setDue(r.due);
    setLine(r.line);
    setEmpty(!r.line);
  }, [color, anyLine]);
  useEffect(() => { next(); }, [next]);

  const target = line ? line.path.split(" ") : [];
  const myTurn = (path.length % 2 === 0) === (color === "white");
  const done = !!line && path.length >= target.length;

  // the opponent's moves come from the line being drilled
  useEffect(() => {
    if (!line || done || myTurn || wrong) return;
    timer.current = window.setTimeout(() => setPath((p) => [...p, target[p.length]]), 450);
    return () => { if (timer.current) window.clearTimeout(timer.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [line, path, myTurn, wrong, done]);

  useEffect(() => {
    if (!line || !done || result) return;
    if (practice) { setResult({ ok: mistakes === 0, due: "" }); return; }
    api.repDrillDone(line.id, mistakes === 0, anyLine).then((r) => setResult({ ok: mistakes === 0,
      due: anyLine && mistakes === 0 ? "" : r.due ?? "" }));
  }, [done]); // eslint-disable-line react-hooks/exhaustive-deps

  if (empty) return (
    <div className="card">
      <p>{anyLine ? `You have no ${color} lines yet.` : `No ${color} lines are due for a drill today.`}</p>
      {!anyLine && <p className="small muted">You can still practise: any of your lines, in random order. A clean run won't change
        when a line is next due; a slip brings it back tomorrow.</p>}
      <div className="row">
        {!anyLine && <button className="primary" onClick={() => setAnyLine(true)}>Practise random {color} lines</button>}
        <button onClick={onExit}>Back</button>
      </div>
    </div>
  );
  if (!line) return <InlineLoading label="Loading…" />;

  const node = nodeAt(tree, path) as LineNode | LineTree | null;
  const allowed = (node?.children ?? []).map((c) => c.uci);
  const play = (uci: string) => {
    if (!myTurn || done || wrong) return;
    if (uci === target[path.length]) { setPath([...path, uci]); return; }
    if (allowed.includes(uci)) {
      // another move from my repertoire: fine, but this drill follows the line being practised
      setWrong({ uci, expected: [target[path.length]], alt: true });
      return;
    }
    setMistakes(mistakes + 1);
    setWrong({ uci, expected: [target[path.length]] });
  };
  const fen = fenAfter(path);
  const arrows: BoardArrow[] = wrong ? [
    { from: wrong.uci.slice(0, 2), to: wrong.uci.slice(2, 4), kind: allowed.includes(wrong.uci) ? "info" : "bad" },
    ...wrong.expected.map((u) => ({ from: u.slice(0, 2), to: u.slice(2, 4), kind: "good" as const })),
  ] : [];
  const sanOf = (u: string) => {
    try { return new Chess(fen).move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san; } catch { return u; }
  };

  return (
    <div className="study">
      <div className={`study-board ${flashCls}`}>
        <PieceBoard drawable id={`drill-${line.id}`} fen={fen} orientation={color} movableColor={color}
          lastMove={path[path.length - 1] ?? null} arrows={arrows} onMove={myTurn && !done && !wrong ? play : undefined} />
        <p className="small muted">{formatLine(line.san_line.split(" ").slice(0, path.length))}</p>
      </div>
      <aside className="study-side">
        <div className="row spread">
          <h2 style={{ margin: 0 }}>{line.name ?? "Repertoire line"}</h2>
          <button onClick={onExit}>Back</button>
        </div>
        <p className="small muted">{practice ? "Practice from the explorer: nothing is recorded."
          : only ? "The line you left in your game."
          : anyLine ? `Random practice from all your ${color} lines (${due} due). A clean run won't change when a line is next due; a slip brings it back tomorrow.`
          : `${due} line${due === 1 ? "" : "s"} due.`}{" "}
          Play your moves from memory; your opponent follows the line.</p>
        {!done && !wrong && <p className="prompt">{myTurn ? "Your move." : "Opponent is moving…"}</p>}
        {wrong && (
          <div className={`banner ${allowed.includes(wrong.uci) ? "" : "bad"}`}>
            <strong>{allowed.includes(wrong.uci) ? `${sanOf(wrong.uci)} is in another of your lines` : `✗ ${sanOf(wrong.uci)} isn't your move here`}</strong>
            <span>This line plays <strong>{sanOf(wrong.expected[0])}</strong> (green).</span>
            <button className="primary" onClick={() => { setPath([...path, wrong.expected[0]]); setWrong(null); }}>Continue</button>
          </div>
        )}
        {done && result && (
          <div className={`banner ${result.ok ? "good" : "bad"}`}>
            <strong>{result.ok ? "✓ Line played from memory" : `Line finished with ${mistakes} slip${mistakes === 1 ? "" : "s"}`}</strong>
            {result.due && <span className="small">Next drill of this line: {result.due}.</span>}
            {anyLine && result.ok && <span className="small">Practice only: its schedule is unchanged.</span>}
            <div className="row">
              <button className="primary" onClick={next} autoFocus>{practice || only ? "Again" : "Next line"}</button>
              <button onClick={onExit}>Done</button>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
