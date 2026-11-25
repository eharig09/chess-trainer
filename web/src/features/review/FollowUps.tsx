// "Train on this game": what the review found, as training. Tactics you missed or allowed, where you left your
// repertoire, the ending that slipped, the win you didn't convert. Each links to its trainer and shows on Today until done.
import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { api, type GameFollowUps } from "../../api";

const KIND_LABEL = { puzzles: "Tactics", repertoire: "Repertoire", endgame: "Endgame", convert: "Conversion" } as const;

export function FollowUpsCard({ gameId, refresh, done }: { gameId: string; refresh: string; done: boolean }) {
  const [f, setF] = useState<GameFollowUps | null>(null);
  useEffect(() => { api.reviewFollowups(gameId).then(setF).catch(() => setF(null)); }, [gameId, refresh]);
  if (!f || f.locked) return null;
  const left = f.items.filter((x) => !x.done).length;
  return (
    <div className={`card followups${done ? " ready" : ""}`}>
      <div className="card-head">
        <h2>Train on this game</h2>
        {f.items.length > 0 && <span className="small muted">{left ? `${left} of ${f.items.length} to do` : "✓ all done"}</span>}
      </div>
      {f.items.length === 0 ? (
        <p className="small muted">Nothing extra to train from this game: no missed tactics, no exit from your repertoire,
          no ending that slipped.</p>
      ) : (
        <>
          <p className="small muted">What this game showed, ready to practise. These stay on <a href="#/today">Today</a> until
            you've done them; after that the usual reviews take over.</p>
          <ul className="followup-items">
            {f.items.map((it) => (
              <li key={it.href} className={it.done ? "done" : ""}>
                <div className="fu-main">
                  <span className="fu-kind">{KIND_LABEL[it.kind]}</span>
                  <a href={it.href}><strong>{it.title}</strong></a>
                  <span className="small muted">{it.detail}{it.where ? ` (${it.where})` : ""}</span>
                  {it.lesson && <a className="small" href={it.lesson.href}>Related lesson: {it.lesson.title} →</a>}
                </div>
                {it.done ? <span className="fu-done" title="Practised since the review"><Check size={16} /></span>
                  : it.total > 1 ? <span className="small muted num">{it.left} left</span> : null}
              </li>
            ))}
          </ul>
        </>
      )}
      {f.journal_cards > 0 && <p className="small muted">Plus {f.journal_cards} error card{f.journal_cards === 1 ? "" : "s"} from this
        game in your <a href="#/journal">journal</a>.</p>}
    </div>
  );
}
