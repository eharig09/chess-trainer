import { useEffect, useState } from "react";
import { api, type RepExit } from "../../api";

/** Plan weeks 9–12: review only until the position became unfamiliar, then add one useful note. */
export function RepertoireCard({ gameId, onShow }: { gameId: string; onShow: (ply: number) => void }) {
  const [e, setE] = useState<RepExit | null>(null);
  const [field, setField] = useState("");
  const [text, setText] = useState("");
  const [saved, setSaved] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    api.repExit(gameId).then((x) => { setE(x); setField(x.default_field ?? "placement"); setSaved(!!x.noted); }).catch(() => setE(null));
  }, [gameId]);
  if (!e || e.kind === "unknown") return null;

  const where = e.ply ? e.ply - 1 : 0;
  let headline: string;
  switch (e.kind) {
    case "mine": headline = `You left your repertoire with ${e.played}. Your line plays ${e.expected?.join(" / ")}.`; break;
    case "theirs": headline = `Your opponent left your lines with ${e.played} (you prepared ${e.expected?.join(" / ")}).`; break;
    case "line_end": headline = `You followed your line to its end; from ${e.played} you were on your own.`; break;
    case "not_covered": headline = `Your repertoire doesn't cover this game (${e.played}).`; break;
    case "no_repertoire": headline = `You don't have a ${e.color} repertoire yet.`; break;
    default: headline = "The game stayed inside your repertoire.";
  }
  const save = async () => {
    if (!e.rep_path || !text.trim()) return;
    await api.addRepNote({ color: e.color, path: e.rep_path, field, text, game_id: gameId, ply: e.ply ?? null });
    setSaved(true);
  };
  return (
    <div className="card">
      <h3 style={{ margin: "0 0 0.3rem" }}>Repertoire check</h3>
      <p className="small" style={{ margin: 0 }}>{headline}</p>
      {e.kind === "no_repertoire" ? (
        <p className="small muted">Weeks 9–12 of your plan: choose one main first move and add your lines under Openings → My repertoire.</p>
      ) : e.rep_path ? (
        <>
          <div className="row">
            <button className="small-btn" onClick={() => onShow(where)}>Show the position</button>
            {!saved && !open && <button className="small-btn" onClick={() => { setOpen(true); onShow(where); }}>Add a note</button>}
            <a className="small" href="#/openings/repertoire">My repertoire</a>
          </div>
          {saved ? <p className="small good-ink">✓ Note added to your repertoire for this game.</p> : open && (
            <div className="rep-note-form">
              <select value={field} onChange={(x) => setField(x.target.value)} aria-label="Note type">
                {Object.entries(e.fields ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <textarea rows={2} className="lesson-input" value={text} onChange={(x) => setText(x.target.value)}
                placeholder={e.kind === "theirs" ? `e.g. Against ${e.played}: play ...d5 and ...Bf5` : e.kind === "mine"
                  ? `e.g. Remember ${e.expected?.[0] ?? "my move"} here, not ${e.played}` : "e.g. Typical plan from here"} />
              <button className="primary" disabled={!text.trim()} onClick={save}>Save note</button>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
