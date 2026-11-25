import { useEffect, useState } from "react";
import { api, type Leak, type Meta, type OpeningRow, type OpeningSummary, type Side } from "../../api";
import { formatLine, moveLabel, PieceBoard } from "../../components/PieceBoard";
import { FilterBar, useFilterKey, useFilters } from "../../filters";
import { SuggestionPanel } from "./SuggestionPanel";
import { InlineLoading } from "../../components/Loading";

const SMALL_SAMPLE = 10;
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v)}%`);

interface Props {
  meta: Meta | null;
  onExplore: (color: Side, path: string[]) => void;
}

export function Report({ meta, onExplore }: Props) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [summary, setSummary] = useState<OpeningSummary | null>(null);
  const [leaks, setLeaks] = useState<Leak[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    setError(false);
    api.openingSummary(filters).then(setSummary).catch(() => setError(true));
    api.openingLeaks(filters).then(setLeaks).catch(() => setLeaks([]));
  }, [key]);

  const blackGroups = (summary?.black ?? []).filter((b) => b.games >= 3);

  return (
    <div className="report">
      <FilterBar meta={meta} />
      {error && <p className="callout">Couldn't load the opening report.</p>}
      {summary && (
        <p className="muted small">
          {summary.coverage.games} games match the filters. Engine evals at move 10 are available for{" "}
          {summary.coverage.with_eval10} of them so far; the rest fill in as the background analysis runs.
          {meta && !meta.explorer && " Add a Lichess token to compare with players at your rating (see README)."}
        </p>
      )}

      <nav className="jump-bar" aria-label="Sections">
        <button className="ghost" onClick={() => jump("rep-white")}>As White</button>
        {blackGroups.map((b) => (
          <button key={b.opp_move} className="ghost" onClick={() => jump(`rep-vs-${b.opp_move}`)}>vs 1.{b.opp_move}</button>
        ))}
        <button className="ghost" onClick={() => jump("rep-leaks")}>Lines to repair{leaks?.length ? ` (${leaks.length})` : ""}</button>
        <button className="ghost to-top" onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })} title="Back to the top">↑</button>
      </nav>

      <section id="rep-white">
        <h2>As White: your first move</h2>
        {summary && <OpeningTable rows={summary.white} onExplore={(r) => r.uci && onExplore("white", [r.uci])} />}
        <SuggestionPanel color="white" path={[]} title="Suggested first moves" onExplore={onExplore} />
      </section>

      <section>
        <h2>As Black: your reply to each first move</h2>
        {blackGroups.map((b) => (
          <div key={b.opp_move} className="group" id={`rep-vs-${b.opp_move}`}>
            <h3>
              vs 1.{b.opp_move} <span className="muted small">· {b.games} games · you score {pct(b.score)}</span>
            </h3>
            <OpeningTable
              rows={b.replies}
              prefix={`1.${b.opp_move} `}
              onExplore={(r) => b.opp_uci && r.uci && onExplore("black", [b.opp_uci, r.uci])}
            />
            {b.opp_uci && b.games >= 5 && (
              <SuggestionPanel color="black" path={[b.opp_uci]} title={`Suggested replies to 1.${b.opp_move}`}
                onExplore={onExplore} limit={3} />
            )}
          </div>
        ))}
      </section>

      <section id="rep-leaks">
        <h2>Lines to repair</h2>
        <p className="muted small">
          Moves in the first 12 where the engine says you lost at least 8% win chance. Repeated mistakes come first:
          they are gaps in your opening knowledge, not one-off slips.
        </p>
        {leaks === null ? (
          <InlineLoading label="Loading…" />
        ) : leaks.length === 0 ? (
          <p className="muted">Nothing yet for these filters. More will appear as the engine analysis runs.</p>
        ) : (
          <div className="leaks">
            {leaks.slice(0, 9).map((l) => <LeakCard key={l.fen + l.played_uci} leak={l} onExplore={onExplore} />)}
          </div>
        )}
      </section>
    </div>
  );
}

function OpeningTable({ rows, prefix = "1.", onExplore }: {
  rows: OpeningRow[];
  prefix?: string;
  onExplore: (r: OpeningRow) => void;
}) {
  const shown = rows.filter((r) => r.games >= 2 || rows.length <= 4);
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Move</th>
          <th className="num">Games</th>
          <th>W-D-L</th>
          <th className="num">Score</th>
          <th className="num" title="Engine win chance for you after move 10 (average)">Eval @10</th>
          <th className="num" title="Average win chance lost per move in your first 10 moves">Avg loss / move</th>
          <th>Most common</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {shown.map((r) => (
          <tr key={r.move}>
            <td><strong>{prefix}{r.move}</strong></td>
            <td className="num">
              {r.games}
              {r.games < SMALL_SAMPLE && <span className="tag" title="Fewer than 10 games: treat with caution">small</span>}
            </td>
            <td>{r.win}-{r.draw}-{r.loss}</td>
            <td className="num"><strong>{pct(r.score)}</strong></td>
            <td className="num">
              {pct(r.eval10)} {r.n_eval10 > 0 && <span className="muted small">({r.n_eval10})</span>}
            </td>
            <td className="num">{r.avg_loss === null ? "–" : `${r.avg_loss.toFixed(1)}%`}</td>
            <td className="small">{r.top_names[0]?.name ?? ""}</td>
            <td><button className="link" onClick={() => onExplore(r)}>Explore</button></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function LeakCard({ leak: l, onExplore }: { leak: Leak; onExplore: (c: Side, p: string[]) => void }) {
  const ply = l.path.length + 1;
  const tail = l.san_path.length > 12 ? l.san_path.slice(-6) : l.san_path;
  const tailStart = l.san_path.length - tail.length + 1;
  return (
    <article className="leak">
      <PieceBoard
        id={`leak-${l.fen}-${l.played_uci}`}
        fen={l.fen}
        orientation={l.color}
        showNotation={false}
        arrows={[
          { from: l.played_uci.slice(0, 2), to: l.played_uci.slice(2, 4), kind: "bad" },
          { from: l.best_uci.slice(0, 2), to: l.best_uci.slice(2, 4), kind: "good" },
        ]}
      />
      <div className="leak-body">
        <p className="small muted">{l.opening}</p>
        <p className="small">
          {tailStart > 1 && "… "}
          {formatLine(tail, tailStart)}
        </p>
        <p>
          You played <strong className="bad-ink">✗ {moveLabel(ply, l.played_san)}</strong>
          {l.repeated ? (
            <> <strong>{l.times_played} of {l.times_reached}</strong> times here</>
          ) : (
            " once"
          )}
          . Better: <strong className="good-ink">✓ {moveLabel(ply, l.best_san)}</strong>
        </p>
        <p className="small muted">Costs about {Math.round(l.avg_loss)}% win chance each time.</p>
        <button className="small-btn" onClick={() => onExplore(l.color, l.path)}>Explore position</button>
      </div>
    </article>
  );
}

function jump(id: string) {
  const el = document.getElementById(id);
  if (el) window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 64, behavior: "smooth" });
}
