import { Chess } from "chess.js";
import { useEffect, useState } from "react";
import { api, type Candidate, type SetupInfo, type Side, type Suggestions } from "../../api";
import { formatLine } from "../../components/PieceBoard";
import { useFilterKey, useFilters } from "../../filters";

interface Props {
  color: Side;
  path: string[];
  title: string;
  limit?: number;
  onExplore: (color: Side, path: string[]) => void;
}

const COMPONENT_LABELS: Record<string, string> = {
  sound: "Engine",
  results: "Results",
  fit: "Fit",
  load: "Easy to learn",
};

/** SAN line → UCI path, trimmed so it ends on a move by `color` (what a repertoire entry stores). */
function lineToPath(line: string, color: Side): string[] {
  const game = new Chess();
  const path: string[] = [];
  for (const tok of line.split(/\s+/)) {
    const san = tok.includes(".") ? tok.split(".").pop()! : tok;
    if (!san) continue;
    const mv = game.move(san);
    path.push(mv.from + mv.to + (mv.promotion ?? ""));
  }
  const mineLast = (len: number) => (len % 2 === 1) === (color === "white");
  while (path.length && !mineLast(path.length)) path.pop();
  return path;
}

export function SuggestionPanel({ color, path, title, limit = 3, onExplore }: Props) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [data, setData] = useState<Suggestions | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [showAll, setShowAll] = useState(false);
  const [adopted, setAdopted] = useState<Set<string>>(new Set());

  useEffect(() => {
    let alive = true;
    setState("loading");
    api
      .openingSuggestions(color, path, filters)
      .then((d) => alive && (setData(d), setState("ready")))
      .catch(() => alive && setState("error"));
    return () => {
      alive = false;
    };
  }, [color, path.join(","), key]);

  const adopt = async (c: Candidate, setup?: SetupInfo) => {
    const paths = setup ? setup.lines.map((l) => lineToPath(l, color)) : [[...path, c.uci]];
    for (const p of paths) {
      await api.addRepertoire({ color, path: p, name: setup?.name, source: "adopted" });
    }
    setAdopted(new Set([...adopted, setup ? `${c.uci}|${setup.name}` : c.uci]));
  };

  if (state === "loading")
    return (
      <div className="suggest">
        <h3>{title}</h3>
        <p className="muted small">Working out the options… (the engine may need a few seconds for new positions)</p>
      </div>
    );
  if (state === "error" || !data)
    return (
      <div className="suggest">
        <h3>{title}</h3>
        <p className="muted small">Couldn't load suggestions.</p>
      </div>
    );
  if (!data.my_turn) return null;

  const shown = showAll ? data.candidates : data.candidates.slice(0, limit);
  const prefix = data.node.san_path;

  return (
    <div className="suggest">
      <h3>{title}</h3>
      <div className="cands">
        {shown.map((c, i) => (
          <article key={c.uci} className={`cand${c.is_current ? " current" : ""}`}>
            <header>
              <span className="cand-rank">#{i + 1}</span>
              <strong className="cand-move">{formatLine([...prefix, c.san]).split(" ").slice(-1)[0]}</strong>
              {c.is_current && <span className="badge">You play this most</span>}
              {(c.adopted || adopted.has(c.uci)) && <span className="badge good">✓ In repertoire</span>}
              <span className="cand-score" title="Overall fit score (0–100)">{c.overall ?? "–"}</span>
            </header>
            <div className="comp-row" aria-label="Score breakdown">
              {Object.entries(c.components).map(([k, v]) => (
                <span key={k} className="comp">
                  <span className="comp-label">{COMPONENT_LABELS[k] ?? k}</span>
                  <span className="comp-bar"><span style={{ width: `${Math.round((v ?? 0) * 100)}%` }} /></span>
                </span>
              ))}
            </div>
            <ul className="why">
              {c.why.map((w) => <li key={w}>{w}</li>)}
            </ul>
            {c.setups.map((s) => (
              <details key={s.name} className="setup">
                <summary>
                  {s.name} <span className="muted small">· {s.load} theory</span>
                </summary>
                <p className="small">{s.plans}</p>
                <ol className="lines">
                  {s.lines.map((l) => <li key={l}><code>{l}</code></li>)}
                </ol>
                <button className="small-btn" disabled={adopted.has(`${c.uci}|${s.name}`)} onClick={() => adopt(c, s)}>
                  {adopted.has(`${c.uci}|${s.name}`) ? "Added to repertoire" : "Adopt these lines"}
                </button>
              </details>
            ))}
            <div className="row">
              <button className="small-btn" onClick={() => onExplore(color, [...path, c.uci])}>Explore</button>
              {!c.setups.length && (
                <button className="small-btn" disabled={c.adopted || adopted.has(c.uci)} onClick={() => adopt(c)}>
                  Adopt move
                </button>
              )}
            </div>
          </article>
        ))}
      </div>
      {data.candidates.length > limit && (
        <button className="link" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Show fewer" : `Show all ${data.candidates.length} options`}
        </button>
      )}
    </div>
  );
}
