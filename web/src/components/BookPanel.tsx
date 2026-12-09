// The opening book beside an analysis board, like Lichess's explorer: the moves played from the position shown, how often,
// and how they scored (White / draw / Black), from master games, club players near my level, or my own games. Moves
// from my repertoire are tagged (analysis/book.py). Hover a row for its arrow, click it to play the move.
import { BookMarked } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type BookData, type BookSource, type Side } from "../api";
import { InlineLoading } from "./Loading";
import { moveLabel, type BoardArrow } from "./PieceBoard";

const SOURCES: [BookSource, string, string][] = [
  ["masters", "Masters", "Over-the-board games of players rated 2200+ (Lichess masters database)"],
  ["club", "Club players", "Lichess blitz and rapid games of players rated 1200–1600"],
  ["mine", "My games", "Your own games from this position, any time control (transpositions included)"],
];
const KEY = "chess-lab.book-source";
const compact = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e4 ? `${Math.round(n / 1e3)}k` : n.toLocaleString());

/** White wins / draws / Black wins, Lichess style, with the percentages written in when there's room. */
export function ResultBar({ white, draws, black }: { white: number; draws: number; black: number }) {
  const n = white + draws + black;
  if (!n) return <span className="rbar empty" />;
  const seg = (x: number, cls: string) => {
    const p = (100 * x) / n;
    return x > 0 ? <span className={cls} style={{ width: `${p}%` }}>{p >= 22 ? `${Math.round(p)}%` : ""}</span> : null;
  };
  return (
    <span className="rbar" role="img" title={`White won ${white} · drawn ${draws} · Black won ${black}`}
      aria-label={`White won ${Math.round((100 * white) / n)}%, drawn ${Math.round((100 * draws) / n)}%, Black won ${Math.round((100 * black) / n)}%`}>
      {seg(white, "w")}{seg(draws, "d")}{seg(black, "b")}
    </span>
  );
}

export function BookPanel({ fen, color, path, onPlay, onArrows }: {
  fen: string; color: Side;
  /** The moves from the starting position, when the board started there: names the opening. */
  path?: string[] | null;
  onPlay: (uci: string) => void; onArrows?: (a: BoardArrow[]) => void;
}) {
  const [source, setSource] = useState<BookSource>(() => (localStorage.getItem(KEY) as BookSource) || "masters");
  const [data, setData] = useState<BookData | null>(null);
  const [failed, setFailed] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    setData(null); setFailed(false); setHover(null);
    api.book(fen, source, color, path ?? null).then((d) => alive && setData(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [fen, source, color, (path ?? []).join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { onArrows?.(hover ? [{ from: hover.slice(0, 2), to: hover.slice(2, 4), kind: "hover" }] : []); }, [hover]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onArrows?.([]), []); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = (s: BookSource) => { setSource(s); localStorage.setItem(KEY, s); };

  const ply = (() => { const f = fen.split(" "); return (Number(f[5]) - 1) * 2 + (f[1] === "b" ? 1 : 0); })();
  const rows = data?.moves ?? [];
  const total = rows.reduce((a, m) => a + m.white + m.draws + m.black, 0);
  const sum = rows.reduce((a, m) => ({ white: a.white + m.white, draws: a.draws + m.draws, black: a.black + m.black }), { white: 0, draws: 0, black: 0 });
  const rep = new Set(data?.rep ?? []);
  const repNames = rows.filter((m) => rep.has(m.uci)).map((m) => moveLabel(ply + 1, m.san));

  return (
    <div className="book">
      <div className="seg compact" role="group" aria-label="Book source">
        {SOURCES.map(([k, label, about]) => (
          <button key={k} aria-pressed={source === k} title={about} onClick={() => pick(k)}>{label}</button>
        ))}
      </div>
      {data?.opening && <p className="book-name"><strong>{data.opening.name}</strong> <span className="eco">{data.opening.eco}</span></p>}
      {repNames.length > 0 && <p className="book-rep-here small"><BookMarked size={13} /> Your repertoire here: <strong>{repNames.join(", ")}</strong></p>}
      {failed ? <p className="small bad-ink">Couldn't load the book.</p>
        : !data ? <InlineLoading label="Loading…" />
          : data.error ? <p className="small muted">{data.error}</p>
            : (
              <div className="book-table" role="table" aria-label="Moves played from this position">
                {rows.length > 0 && (
                  <div className="book-row head" role="row">
                    <span role="columnheader">Move</span><span role="columnheader" className="num">Games</span>
                    <span role="columnheader" title="White wins / draws / Black wins">Results</span>
                  </div>
                )}
                {rows.map((m) => {
                  const n = m.white + m.draws + m.black;
                  return (
                    <div key={m.uci} role="row" tabIndex={0} className={`book-row${hover === m.uci ? " hover" : ""}`}
                      onClick={() => onPlay(m.uci)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPlay(m.uci); } }}
                      onMouseEnter={() => setHover(m.uci)} onMouseLeave={() => setHover(null)}
                      onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) setHover(m.uci); }} onBlur={() => setHover(null)}>
                      <span role="cell" className="book-move">
                        <strong>{moveLabel(ply + 1, m.san)}</strong>
                        {rep.has(m.uci) && <span className="book-rep" title="In your repertoire" aria-label="in your repertoire"><BookMarked size={13} /></span>}
                      </span>
                      <span role="cell" className="num book-n" title={m.rating ? `Average rating ${m.rating}` : undefined}>
                        {n ? <>{compact(n)} <span className="muted">{Math.round((100 * n) / Math.max(1, total))}%</span></> : <span className="muted">–</span>}
                      </span>
                      <span role="cell"><ResultBar white={m.white} draws={m.draws} black={m.black} /></span>
                    </div>
                  );
                })}
                {total > 0 && rows.length > 1 && (
                  <div className="book-row total" role="row">
                    <span role="cell">Σ</span><span role="cell" className="num book-n">{compact(total)}</span>
                    <span role="cell"><ResultBar {...sum} /></span>
                  </div>
                )}
                {!rows.length && <p className="small muted">{source === "mine" ? "You haven't had this position in a game." : "No games from this position."}</p>}
              </div>
            )}
      <p className="small muted">{SOURCES.find(([k]) => k === source)![2]}. Click a move to play it.</p>
    </div>
  );
}
