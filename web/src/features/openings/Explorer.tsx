import { useEffect, useMemo, useState } from "react";
import { BookMarked, Cpu } from "lucide-react";
import { api, type RepertoireItem, type Side, type TreeNode } from "../../api";
import { WdlBar } from "../../components/WdlBar";
import { DrawingBar, MoveAnnotation } from "../../components/Annotate";
import { MoveTree } from "../../components/MoveTree";
import { MovesPanel, Workspace } from "../../components/Workspace";
import { formatLine, moveLabel, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { isPrefix, nodeAt, START_FEN, type LineNode } from "../../lib/lines";
import { useDrawings } from "../../lib/useDrawings";
import { useLines } from "../../lib/useLines";
import { useFilterKey, useFilters } from "../../filters";
import { SuggestionPanel } from "./SuggestionPanel";
import { InlineLoading } from "../../components/Loading";

interface Props {
  color: Side;
  path: string[];
  onNavigate: (color: Side, path: string[]) => void;
}

interface Row {
  uci: string;
  san: string;
  myGames: number;
  myScore: number | null;
  my: { w: number; d: number; l: number } | null;
  myLoss: number | null;
  engine: number | null;
  expGames: number | null;
  expScore: number | null;
  exp: { w: number; d: number; l: number } | null;
}

const compact = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n));
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v)}%`);

export function Explorer({ color, path, onNavigate }: Props) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [node, setNode] = useState<TreeNode | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hoverUci, setHoverUci] = useState<string | null>(null);
  // clicking a row plays the move and replaces the table under the mouse, so no "mouse leave" ever fires:
  // forget the hovered move whenever the position changes, or its arrow stays on the new position
  useEffect(() => { setHoverUci(null); }, [color, path.join(",")]);
  // every line I explore is kept (one tree per colour); going back keeps the moves ahead until I try a new one
  const lines = useLines({ key: `openings-${color}`, startFen: START_FEN, navigate: (p) => onNavigate(color, p) });
  const pathKey = path.join(",");
  useEffect(() => { lines.goTo(path); }, [pathKey, color]);   // eslint-disable-line react-hooks/exhaustive-deps
  const drawings = useDrawings(lines.savedShapes, `${color}|${pathKey}`);
  const here = path.length ? (nodeAt(lines.tree, path) as LineNode | null) : null;

  useEffect(() => {
    let alive = true;
    setError(null);
    api
      .openingTree(color, path, filters)
      .then((n) => alive && setNode(n))
      .catch((e) => alive && setError(String(e)));
    return () => {
      alive = false;
    };
  }, [color, path.join(","), key]);

  const rows = useMemo<Row[]>(() => {
    if (!node) return [];
    const map = new Map<string, Row>();
    const get = (uci: string, san: string) => {
      if (!map.has(uci))
        map.set(uci, { uci, san, myGames: 0, myScore: null, my: null, myLoss: null, engine: null, expGames: null, expScore: null, exp: null });
      return map.get(uci)!;
    };
    for (const c of node.children) {
      const r = get(c.uci, c.san);
      r.myGames = c.games;
      r.myScore = c.score;
      r.my = { w: c.win, d: c.draw, l: c.loss };
      r.myLoss = node.my_turn ? c.avg_loss : null;
      r.engine = c.win_after;
    }
    for (const l of node.engine?.lines ?? []) get(l.uci, l.san).engine = l.win;
    for (const m of node.explorer?.moves ?? []) {
      const r = get(m.uci, m.san);
      const total = m.white + m.draws + m.black;
      r.expGames = total;
      const wins = color === "white" ? m.white : m.black;
      r.expScore = total ? (100 * (wins + m.draws / 2)) / total : null;
      r.exp = { w: wins, d: m.draws, l: total - wins - m.draws };
    }
    return [...map.values()].sort((a, b) => b.myGames - a.myGames || (b.expGames ?? 0) - (a.expGames ?? 0) || (b.engine ?? 0) - (a.engine ?? 0));
  }, [node, color]);

  // my repertoire: which moves from here are in my lines
  const [rep, setRep] = useState<RepertoireItem[]>([]);
  useEffect(() => { api.repertoire(color).then(setRep).catch(() => setRep([])); }, [color]);
  const shownPath = node?.path ?? [];
  const repMoves = useMemo(() => {
    const out = new Set<string>();
    for (const it of rep) {
      const p = it.path.split(" ");
      if (p.length > shownPath.length && shownPath.every((u, i) => p[i] === u)) out.add(p[shownPath.length]);
    }
    return out;
  }, [rep, shownPath.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => node?.my_turn && repMoves.size
    ? [...rows.filter((r) => repMoves.has(r.uci)), ...rows.filter((r) => !repMoves.has(r.uci))] : rows, [rows, repMoves, node]);
  const best = node?.engine?.lines[0];
  const arrows: BoardArrow[] = [
    ...(best && best.uci !== hoverUci ? [{ from: best.uci.slice(0, 2), to: best.uci.slice(2, 4), kind: "info" as const }] : []),
    ...(hoverUci && rows.some((r) => r.uci === hoverUci) ? [{ from: hoverUci.slice(0, 2), to: hoverUci.slice(2, 4), kind: "hover" as const }] : []),
  ];
  const go = (uci: string) => onNavigate(color, [...lines.path, uci]);
  const plyNext = path.length + 1;

  return (
    <Workspace
      nav={{ prev: lines.prev ? () => onNavigate(color, lines.prev!) : null, next: lines.next ? () => onNavigate(color, lines.next!) : null }}
      board={<PieceBoard id="explorer" fen={lines.fen} orientation={color} arrows={node && node.fen === lines.fen ? arrows : []} onMove={go}
        shapes={drawings.shapes} onShapesChange={drawings.setShapes} />}
      under={<DrawingBar d={drawings} onSave={lines.saveShapes} />}
      moves={
        <MovesPanel lines={lines} onNav={(p) => onNavigate(color, p)}
          onRemove={(p) => { lines.remove(p); if (isPrefix(p, path)) onNavigate(color, p.slice(0, -1)); }}
          head={
            <div className="seg compact" role="group" aria-label="Which side you play">
              {(["white", "black"] as Side[]).map((c) => (
                <button key={c} aria-pressed={color === c} onClick={() => onNavigate(c, [])}>I play {c}</button>
              ))}
            </div>
          }>
          <MoveTree tree={lines.tree} startFen={START_FEN} path={path} line={lines.line} marked={lines.marked}
            onSelect={(p) => onNavigate(color, p)} empty="Drag a piece or click a move in the table to start a line. Every line you try is kept." />
        </MovesPanel>
      }
      tools={[
        { key: "position", label: "This position", content: (
          <div className="pad">
            {error && <p className="callout">{error}</p>}
            {!node && !error && <InlineLoading label="Loading…" />}
            {node && (
              <>
            <header className="pos-head">
              <h2 className="opening-name">
                {node.opening ? node.opening.name : path.length ? "Unnamed position" : "Starting position"}
                {node.opening && <span className="eco">{node.opening.eco}</span>}
              </h2>
              <div className="pos-stats">
                <div className="pos-stat">
                  <span className="pos-label">Your games as {color}</span>
                  {node.stats.games ? (
                    <>
                      <WdlBar w={node.stats.win} d={node.stats.draw} l={node.stats.loss} />
                      <span className="small"><strong>{pct(node.stats.score)}</strong> score · {node.stats.games} game{node.stats.games === 1 ? "" : "s"}
                        <span className="muted"> ({node.stats.win}W {node.stats.draw}D {node.stats.loss}L)</span></span>
                    </>
                  ) : <span className="small muted">Not reached{filters.speeds.length ? " with these filters" : ""}</span>}
                </div>
                {node.engine && (
                  <div className="pos-stat engine-stat">
                    <span className="pos-label">Engine</span>
                    <span className={`eng-big ${node.engine.win >= 55 ? "good-ink" : node.engine.win <= 45 ? "bad-ink" : ""}`}>{pct(node.engine.win)}</span>
                    <span className="small muted">for you</span>
                  </div>
                )}
              </div>
            </header>
            {node.my_turn && repMoves.size > 0 && (
              <p className="rep-here"><BookMarked size={15} /> Your repertoire here:{" "}
                <strong>{rows.filter((r) => repMoves.has(r.uci)).map((r) => moveLabel(plyNext, r.san)).join(", ") || [...repMoves].join(", ")}</strong></p>
            )}

            <div className={`xp-table${node.explorer ? "" : " no-club"}`} role="table" aria-label="Moves from this position">
              <div className="xp-row xp-headrow" role="row">
                <span role="columnheader">{node.my_turn ? "Your move" : "Their move"}</span>
                <span role="columnheader" title="Your games with this move: wins, draws, losses (from your side)">You</span>
                <span role="columnheader" className="num" title="Engine win chance for you after this move, and how far it is behind the best move">Engine</span>
                {node.explorer && <span role="columnheader" title="Lichess players rated 1200–1600, blitz + rapid, from your side">Club players</span>}
              </div>
              {shown.map((r) => {
                const drop = best && r.engine !== null ? best.win - r.engine : null;
                return (
                  <div key={r.uci} role="row" tabIndex={0} className={`xp-row${hoverUci === r.uci ? " hover" : ""}${best?.uci === r.uci ? " is-best" : ""}`}
                    onClick={() => go(r.uci)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(r.uci); } }}
                    onMouseEnter={() => setHoverUci(r.uci)} onMouseLeave={() => setHoverUci(null)}
                    onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) setHoverUci(r.uci); }} onBlur={() => setHoverUci(null)}>
                    <span role="cell" className="xp-move">
                      <strong>{moveLabel(plyNext, r.san)}</strong>
                      <span className="xp-tags">
                        {best?.uci === r.uci && <span className="tag info" title="The engine's choice"><Cpu size={11} /> best</span>}
                        {repMoves.has(r.uci) && <span className="tag rep" title="In your repertoire"><BookMarked size={11} /> rep</span>}
                      </span>
                    </span>
                    <span role="cell" className="xp-wdl">
                      {r.my && r.myGames ? (
                        <>
                          <WdlBar w={r.my.w} d={r.my.d} l={r.my.l} small />
                          <span className="xp-sub" title={r.myLoss !== null ? `When you played it you lost ${r.myLoss.toFixed(1)}% win chance on average` : undefined}>
                            <strong>{pct(r.myScore)}</strong> · {r.myGames}</span>
                        </>
                      ) : <span className="muted xp-sub">–</span>}
                    </span>
                    <span role="cell" className="xp-eng num">
                      <strong>{pct(r.engine)}</strong>
                      {drop !== null && drop >= 1 && <span className={`xp-sub ${drop >= 8 ? "bad-ink" : "muted"}`}>−{Math.round(drop)}</span>}
                    </span>
                    {node.explorer && (
                      <span role="cell" className="xp-wdl">
                        {r.exp && r.expGames ? (
                          <>
                            <WdlBar w={r.exp.w} d={r.exp.d} l={r.exp.l} small />
                            <span className="xp-sub" title={`${r.expGames.toLocaleString()} games`}><strong>{pct(r.expScore)}</strong> · {compact(r.expGames)}</span>
                          </>
                        ) : <span className="muted xp-sub">–</span>}
                      </span>
                    )}
                  </div>
                );
              })}
              {!rows.length && <p className="small muted">No moves known from here yet.</p>}
            </div>
            <p className="small muted xp-legend">
              <span className="wdl-key w" /> win <span className="wdl-key d" /> draw <span className="wdl-key l" /> loss, from your side.
              The blue arrow is the engine's move; hover or focus a row to see it on the board, click or press Enter to play it.
            </p>
            {best && best.pv.length > 1 && (
              <p className="small muted">Engine line: {formatLine(best.pv, plyNext)}</p>
            )}

              </>
            )}
          </div>
        ) },
        { key: "notes", label: "Notes", badge: here?.comment || here?.glyph ? "•" : null, content: (
          <div className="pad">
            {here ? (
              <MoveAnnotation label={moveLabel(path.length, here.san)} glyph={here.glyph} comment={here.comment}
                onGlyph={(g) => lines.annotate(path, { glyph: g })} onComment={(c) => lines.annotate(path, { comment: c })}
                placeholder="Comment on this move (saved with your lines)" />
            ) : <p className="muted small">Play or pick a move, then comment on it here. Comments are saved with your lines.</p>}
          </div>
        ) },
        ...(node?.my_turn ? [{ key: "suggest", label: "Suggestions", content: (
          <div className="pad">
            <SuggestionPanel color={color} path={path} title="Suggested moves here" limit={4} onExplore={(c, p) => onNavigate(c, p)} />
          </div>
        ) }] : []),
      ]}
    />
  );

}
