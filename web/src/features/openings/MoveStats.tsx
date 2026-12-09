// What happens from a position: my results, the engine, club players, and which moves are in my repertoire.
// Shared by the explorer and the repertoire page.
import { BookMarked, Cpu } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, type RepertoireItem, type Side, type TreeNode } from "../../api";
import { moveLabel, type BoardArrow } from "../../components/PieceBoard";
import { WdlBar } from "../../components/WdlBar";
import { useFilterKey, useFilters } from "../../filters";

export interface MoveRow {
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

export const compact = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n));
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v)}%`);

/** The opening-tree data for a position (my games with the current filters, engine, Lichess club players). */
export function useOpeningNode(color: Side, path: string[]) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [node, setNode] = useState<TreeNode | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    setError(null);
    api.openingTree(color, path, filters).then((n) => alive && setNode(n)).catch((e) => alive && setError(String(e)));
    return () => { alive = false; };
  }, [color, path.join(","), key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { node, error };
}

/** Moves in my repertoire from the position the node describes. */
export function repMovesAt(items: RepertoireItem[], at: string[]): Set<string> {
  const out = new Set<string>();
  for (const it of items) {
    const p = it.path.split(" ");
    if (p.length > at.length && at.every((u, i) => p[i] === u)) out.add(p[at.length]);
  }
  return out;
}

/** One row per move (mine, the engine's, club players'), repertoire moves first when it's my move. */
export function useMoveRows(node: TreeNode | null, color: Side, repMoves: Set<string>): MoveRow[] {
  return useMemo(() => {
    if (!node) return [];
    const map = new Map<string, MoveRow>();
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
      // Lichess writes castling as king-takes-rook (e1h1); the rest of the app uses the king's square (e1g1)
      const uci = m.san.startsWith("O-O") ? m.uci.slice(0, 2) + (m.san.startsWith("O-O-O") ? "c" : "g") + m.uci[3] : m.uci;
      const r = get(uci, m.san);
      const total = m.white + m.draws + m.black;
      const wins = color === "white" ? m.white : m.black;
      r.expGames = total;
      r.expScore = total ? (100 * (wins + m.draws / 2)) / total : null;
      r.exp = { w: wins, d: m.draws, l: total - wins - m.draws };
    }
    const rows = [...map.values()].sort((a, b) => b.myGames - a.myGames || (b.expGames ?? 0) - (a.expGames ?? 0) || (b.engine ?? 0) - (a.engine ?? 0));
    return node.my_turn && repMoves.size ? [...rows.filter((r) => repMoves.has(r.uci)), ...rows.filter((r) => !repMoves.has(r.uci))] : rows;
  }, [node, color, repMoves]);
}

/** The engine's move (blue) and the hovered row's move (amber), only for moves in this table. */
export function moveArrows(node: TreeNode | null, rows: MoveRow[], hoverUci: string | null): BoardArrow[] {
  const best = node?.engine?.lines[0];
  return [
    ...(best && best.uci !== hoverUci ? [{ from: best.uci.slice(0, 2), to: best.uci.slice(2, 4), kind: "info" as const }] : []),
    ...(hoverUci && rows.some((r) => r.uci === hoverUci) ? [{ from: hoverUci.slice(0, 2), to: hoverUci.slice(2, 4), kind: "hover" as const }] : []),
  ];
}

export function PositionHeader({ node, color, title, sub }: { node: TreeNode; color: Side; title?: string; sub?: React.ReactNode }) {
  return (
    <header className="pos-head">
      <h2 className="opening-name">
        {title ?? (node.opening ? node.opening.name : node.path.length ? "Unnamed position" : "Starting position")}
        {node.opening && <span className="eco">{node.opening.eco}</span>}
      </h2>
      {sub}
      <div className="pos-stats">
        <div className="pos-stat">
          <span className="pos-label">Your games as {color}</span>
          {node.stats.games ? (
            <>
              <WdlBar w={node.stats.win} d={node.stats.draw} l={node.stats.loss} />
              <span className="small"><strong>{pct(node.stats.score)}</strong> score · {node.stats.games} game{node.stats.games === 1 ? "" : "s"}
                <span className="muted"> ({node.stats.win}W {node.stats.draw}D {node.stats.loss}L)</span></span>
            </>
          ) : <span className="small muted">Not reached with the current filters</span>}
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
  );
}

/** "Your repertoire here: 2...d5" when it's my move and my lines continue from this position. */
export function RepHere({ node, rows, repMoves }: { node: TreeNode; rows: MoveRow[]; repMoves: Set<string> }) {
  if (!node.my_turn || !repMoves.size) return null;
  const names = rows.filter((r) => repMoves.has(r.uci)).map((r) => moveLabel(node.path.length + 1, r.san));
  return (
    <p className="rep-here"><BookMarked size={15} /> Your repertoire here: <strong>{names.join(", ") || [...repMoves].join(", ")}</strong></p>
  );
}

export function MoveStatsTable({ node, rows, repMoves, hoverUci, onHover, onPlay, legend = true }: {
  node: TreeNode; rows: MoveRow[]; repMoves: Set<string>; hoverUci: string | null;
  onHover: (uci: string | null) => void; onPlay: (uci: string) => void; legend?: boolean;
}) {
  const best = node.engine?.lines[0];
  const plyNext = node.path.length + 1;
  return (
    <>
      <div className={`xp-table${node.explorer ? "" : " no-club"}`} role="table" aria-label="Moves from this position">
        <div className="xp-row xp-headrow" role="row">
          <span role="columnheader">{node.my_turn ? "Your move" : "Their move"}</span>
          <span role="columnheader" title="Your games with this move: wins, draws, losses (from your side)">You</span>
          <span role="columnheader" className="num" title="Engine win chance for you after this move, and how far it is behind the best move">Engine</span>
          {node.explorer && <span role="columnheader" title="Lichess players rated 1200–1600, blitz + rapid, from your side">Club players</span>}
        </div>
        {rows.map((r) => {
          const drop = best && r.engine !== null ? best.win - r.engine : null;
          return (
            <div key={r.uci} role="row" tabIndex={0} className={`xp-row${hoverUci === r.uci ? " hover" : ""}${best?.uci === r.uci ? " is-best" : ""}`}
              onClick={() => onPlay(r.uci)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPlay(r.uci); } }}
              onMouseEnter={() => onHover(r.uci)} onMouseLeave={() => onHover(null)}
              onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) onHover(r.uci); }} onBlur={() => onHover(null)}>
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
      {legend && (
        <p className="small muted xp-legend">
          <span className="wdl-key w" /> win <span className="wdl-key d" /> draw <span className="wdl-key l" /> loss, from your side.
          The blue arrow is the engine's move; hover or focus a row to see it on the board, click or press Enter to play it.
        </p>
      )}
    </>
  );
}
