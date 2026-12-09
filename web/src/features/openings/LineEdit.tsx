// Editing my repertoire lines at a position: change my move, add or extend a line, cut a line short, take a move out.
// Used on the repertoire board and while drilling.
import { Chess } from "chess.js";
import type { ReactNode } from "react";
import { api, type RepertoireItem, type RepUndo, type Side } from "../../api";
import { formatLine, moveLabel } from "../../components/PieceBoard";
import { isPrefix } from "../../lib/lines";

const plural = (n: number) => `${n} line${n === 1 ? "" : "s"}`;
const key = (p: string[]) => p.join(" ");

/** The last move of `path`, numbered: "5...Bg6". */
export function pathLabel(path: string[]): string {
  if (!path.length) return "start";
  const c = new Chess();
  let san = "";
  for (const u of path) {
    try { san = c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san; } catch { return u; }
  }
  return moveLabel(path.length, san);
}

/** Where `path` stands in my lines (`mine`: my lines of this colour). */
export function editState(mine: RepertoireItem[], color: Side, path: string[]) {
  const isMine = (k: number) => (k % 2 === 0) === (color === "white");     // the move at index k is mine
  const paths = mine.map((i) => i.path.split(" "));
  const through = mine.filter((_, n) => isPrefix(path, paths[n]));
  /** My lines' moves after `at`, as paths. */
  const nextAt = (at: string[]) => [...new Set(paths.filter((q) => q.length > at.length && isPrefix(at, q)).map((q) => q[at.length]))]
    .map((u) => [...at, u]);
  const inRep = !path.length || through.length > 0;
  // off my lines: where the board left them, and my move there if the board changed it
  const off = inRep ? -1 : path.findIndex((_, k) => !paths.some((q) => isPrefix(path.slice(0, k + 1), q)));
  const next = inRep ? nextAt(path) : [];
  return {
    inRep, through, off, next,
    endsWithMine: path.length > 0 && isMine(path.length - 1),
    myTurn: isMine(path.length),
    myOld: off >= 0 && isMine(off) ? nextAt(path.slice(0, off)) : [],
    extending: inRep ? undefined : mine.filter((_, n) => paths[n].length < path.length && isPrefix(paths[n], path))
      .sort((a, b) => b.path.length - a.path.length)[0],
  };
}

/** The shortest start of a line that none of my other lines shares (null: it's all in longer lines of mine). */
export function ownStart(mine: RepertoireItem[], line: RepertoireItem): string[] | null {
  const p = line.path.split(" ");
  const others = mine.filter((i) => i.id !== line.id).map((i) => i.path.split(" "));
  for (let k = 1; k <= p.length; k++) if (!others.some((q) => isPrefix(p.slice(0, k), q))) return p.slice(0, k);
  return null;
}

export type Edited = { text: string; undo: RepUndo; goTo?: string[] };

/** The edits themselves: each says what it did and how to undo it. */
export const lineEdits = {
  async add(color: Side, path: string[], keepBoth = false): Promise<Edited> {
    const r = await api.addRepertoire({ color, path, source: "current", keep_both: keepBoth });
    return { undo: r.undo, text: r.extended ? `Extended ${formatLine(r.extended.split(" "))} to ${formatLine(r.san_line.split(" "))}.`
      : `Added ${formatLine(r.san_line.split(" "))}.` };
  },
  /** My move at the end of `old` becomes the one `path` plays there. */
  async replace(color: Side, old: string[], path: string[]): Promise<Edited> {
    const r = await api.repEdit({ op: "replace", color, path: old, new_path: path });
    return { undo: r.undo, text: `${pathLabel(old)} is now ${pathLabel(path.slice(0, old.length))}: ${plural(r.removed.length)} through ${pathLabel(old)} removed.` };
  },
  /** Take out the last move of `path` and everything after it. */
  async remove(color: Side, path: string[]): Promise<Edited> {
    const r = await api.repEdit({ op: "remove", color, path });
    return { undo: r.undo, goTo: path.slice(0, -1),
      text: `Removed ${pathLabel(path)} and what follows (${plural(r.removed.length)})${r.kept ? `; ${formatLine(r.kept.split(" "))} stays as a line` : ""}.` };
  },
};

/** What can be changed at this position. `children`: more buttons for the row. `quiet`: hide the buttons. */
export function LineEdit({ color, mine, path, onEdited, quiet = false, children }: {
  color: Side; mine: RepertoireItem[]; path: string[]; onEdited: (e: Edited) => void; quiet?: boolean; children?: ReactNode;
}) {
  const s = editState(mine, color, path);
  const run = (p: Promise<Edited>) => p.then(onEdited);
  return (
    <>
      {s.inRep && s.myTurn && s.next.length > 0 && (
        <p className="small muted">Your move here: <strong>{s.next.map(pathLabel).join(" or ")}</strong>. To change it, play another
          move on the board.</p>
      )}
      {s.myOld.length > 0 && (
        <p className="small">You've left your lines with {pathLabel(path.slice(0, s.off + 1))}, where you play {s.myOld.map(pathLabel).join(" or ")}.
          {!s.endsWithMine && " End the line on your own move, then replace your move with this or keep both."}</p>
      )}
      {!quiet && <div className="row wrap">
        {!s.inRep && s.endsWithMine && s.myOld.map((old) => (
          <button key={key(old)} className="primary" onClick={() => run(lineEdits.replace(color, old, path))}
            title={`Removes the ${plural(mine.filter((i) => isPrefix(old, i.path.split(" "))).length)} through ${pathLabel(old)} and adds this one`}>
            Replace {pathLabel(old)} with {pathLabel(path.slice(0, old.length))}</button>
        ))}
        {!s.inRep && s.endsWithMine && (
          <button className={s.myOld.length ? "" : "primary"} onClick={() => run(lineEdits.add(color, path, s.myOld.length > 0))}>
            {s.myOld.length ? "Keep both: add as another line" : s.extending ? `Extend your line ${formatLine(s.extending.san_line.split(" "))}`
              : "Add this line to my repertoire"}</button>
        )}
        {!s.inRep && !s.endsWithMine && !s.myOld.length && <span className="small muted">End the line on your own move to add it.</span>}
        {s.inRep && s.endsWithMine && s.next.length === 1 && (
          <button className="small-btn" onClick={() => run(lineEdits.remove(color, s.next[0]))}
            title={`Keeps the line up to ${pathLabel(path)} and drops ${pathLabel(s.next[0])} and what follows`}>
            End the line at {pathLabel(path)}</button>
        )}
        {s.inRep && path.length > 0 && (
          <button className="small-btn" onClick={() => run(lineEdits.remove(color, path))}
            title={`Takes ${pathLabel(path)} out of your lines, with the ${plural(s.through.length)} through it`}>
            Remove {pathLabel(path)} and what follows</button>
        )}
        {children}
      </div>}
    </>
  );
}
