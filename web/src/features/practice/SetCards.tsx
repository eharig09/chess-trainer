// Cards for practice sets (endgame topics, puzzle themes): title, what it is, and the mastery bar.
import type { LibSet } from "../../api";
import { MasteryBar } from "../../components/Mastery";

export function SetCard({ title, about, s, href, n }: { title: string; about?: string; s: LibSet["status"]; href: string; n?: number }) {
  return (
    <a className={`set-card state-${s.state}`} href={href}>
      <span className="set-title">{n !== undefined && <span className="set-no">{n}</span>}{title}</span>
      {about && <span className="small muted set-about">{about}</span>}
      <MasteryBar s={s} compact />
    </a>
  );
}

export function LibrarySets({ sets, hrefFor }: { sets: LibSet[]; hrefFor: (id: string) => string }) {
  return (
    <div className="set-grid">
      {sets.map((x) => <SetCard key={x.id} title={x.title} about={`${x.count.toLocaleString()} puzzles`} s={x.status} href={hrefFor(x.id)} />)}
    </div>
  );
}
