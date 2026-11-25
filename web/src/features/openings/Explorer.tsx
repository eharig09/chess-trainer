import { useEffect, useMemo, useState } from "react";
import { api, type Side, type TreeNode } from "../../api";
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
  myLoss: number | null;
  engine: number | null;
  expGames: number | null;
  expScore: number | null;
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
        map.set(uci, { uci, san, myGames: 0, myScore: null, myLoss: null, engine: null, expGames: null, expScore: null });
      return map.get(uci)!;
    };
    for (const c of node.children) {
      const r = get(c.uci, c.san);
      r.myGames = c.games;
      r.myScore = c.score;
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
    }
    return [...map.values()].sort((a, b) => b.myGames - a.myGames || (b.expGames ?? 0) - (a.expGames ?? 0) || (b.engine ?? 0) - (a.engine ?? 0));
  }, [node, color]);

  const best = node?.engine?.lines[0];
  const arrows: BoardArrow[] = [
    ...(best && best.uci !== hoverUci ? [{ from: best.uci.slice(0, 2), to: best.uci.slice(2, 4), kind: "info" as const }] : []),
    ...(hoverUci ? [{ from: hoverUci.slice(0, 2), to: hoverUci.slice(2, 4), kind: "hover" as const }] : []),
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
            <h2 className="opening-name">
              {node.opening ? `${node.opening.name}` : path.length ? "Unnamed position" : "Starting position"}
              {node.opening && <span className="muted small"> · {node.opening.eco}</span>}
            </h2>
            <p className="small">
              {node.stats.games ? (
                <>
                  You reached this position in <strong>{node.stats.games}</strong> games (as {color}): {node.stats.win}W{" "}
                  {node.stats.draw}D {node.stats.loss}L, score <strong>{pct(node.stats.score)}</strong>.
                </>
              ) : (
                "You haven't reached this position as " + color + " (with the current filters)."
              )}{" "}
              {node.engine && <>Engine: <strong>{pct(node.engine.win)}</strong> win chance for you.</>}
            </p>
            <p className="small muted">{node.my_turn ? "Your move." : "Opponent's move: what you've faced."} The blue arrow is the engine's choice; hover a move to see it on the board.</p>

            <table className="table moves">
              <thead>
                <tr>
                  <th>Move</th>
                  <th className="num" title="Your games with this move">Games</th>
                  <th className="num" title="Your score with this move">Score</th>
                  {node.my_turn && <th className="num" title="Average win chance lost when you played it">Loss</th>}
                  <th className="num" title="Engine win chance for you after this move">Engine</th>
                  {node.explorer && <th className="num" title="Lichess players rated 1200–1600, blitz + rapid: your score · games">Club players</th>}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.uci} className="clickable-row" onClick={() => go(r.uci)}
                    onMouseEnter={() => setHoverUci(r.uci)} onMouseLeave={() => setHoverUci(null)}>
                    <td><strong>{moveLabel(plyNext, r.san)}</strong>{best?.uci === r.uci && <span className="tag info">engine</span>}</td>
                    <td className="num">{r.myGames || "–"}</td>
                    <td className="num">{r.myGames ? pct(r.myScore) : "–"}</td>
                    {node.my_turn && <td className="num">{r.myLoss === null ? "–" : `${r.myLoss.toFixed(1)}%`}</td>}
                    <td className="num">{pct(r.engine)}</td>
                    {node.explorer && (
                      <td className="num">{r.expGames ? <>{pct(r.expScore)} <span className="muted">· {compact(r.expGames)}</span></> : "–"}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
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
