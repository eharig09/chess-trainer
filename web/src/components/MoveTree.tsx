// Move list with variations: the main line in two columns, alternatives as indented inline lines underneath
// (nested sidelines in parentheses). Moves ahead of the current position on the line I'm following are
// shown faded, so it's clear what ▶ will replay.
import { ArrowUpDown, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, CornerDownRight, CornerLeftUp } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import {
  canPromote, countLines as countLeaves, isPrefix, nodeAt as nodeAtTree, plyOffset, samePath, type LineNode, type LineTree,
} from "../lib/lines";
import { useFlip } from "../lib/flip";
import { moveLabel } from "./PieceBoard";
import type { Lines } from "../lib/useLines";

interface Props {
  tree: LineTree;
  startFen: string;
  path: string[];
  line: string[];
  onSelect: (p: string[]) => void;
  /** Extra marks after a move (flags, ?? etc.). */
  decorate?: (p: string[], n: LineNode, ply: number) => ReactNode;
  cellClass?: (p: string[], n: LineNode, ply: number) => string;
  empty?: ReactNode;
  /** Path keys of positions with drawings: flagged with a dot. */
  marked?: Set<string>;
  /** Comment for a move, if it isn't stored on the node (e.g. a game move's note in a review). */
  commentFor?: (p: string[], n: LineNode) => string | undefined;
}

type Item =
  | { kind: "move"; node: LineNode; path: string[]; ply: number }
  | { kind: "comment"; text: string; key: string }
  | { kind: "vars"; parent: LineTree | LineNode; parentPath: string[]; ply: number };

export function MoveTree({ tree, startFen, path, line, onSelect, decorate, cellClass, empty, marked, commentFor }: Props) {
  const commentOf = (p: string[], n: LineNode) => commentFor?.(p, n) ?? n.comment;
  const box = useRef<HTMLDivElement>(null);
  const curKey = path.join(" ");
  useEffect(() => {
    const el = box.current?.querySelector(".mt-move.on") as HTMLElement | null;
    if (el && box.current) {
      const b = box.current.getBoundingClientRect(), r = el.getBoundingClientRect();
      if (r.top < b.top || r.bottom > b.bottom) box.current.scrollTop += r.top - b.top - b.height / 2;
    }
  }, [curKey]);

  const off = plyOffset(startFen);

  const btn = (p: string[], n: LineNode, ply: number, label: string) => {
    const on = samePath(p, path);
    const ahead = !on && p.length > path.length && isPrefix(path, p) && isPrefix(p, line);
    return (
      <button key={p.join(" ")} className={`mt-move${on ? " on" : ""}${ahead ? " ahead" : ""} ${cellClass?.(p, n, ply) ?? ""}`}
        onClick={() => onSelect(p)} title={on ? "Current position" : undefined}>
        {label}{n.glyph && <span className={`mt-glyph g${n.glyph.length}`}>{n.glyph}</span>}{decorate?.(p, n, ply)}{marked?.has(p.join(" ")) && <span className="mt-mark" title="Has arrows or marked squares"> •</span>}
      </button>
    );
  };

  // a variation, inline: "13.Nxa5 Nxa5 (13...Qd7 14.c3) 14.Bc2"
  const inline = (parentPath: string[], parent: LineTree | LineNode, index: number, ply: number): ReactNode[] => {
    const out: ReactNode[] = [];
    let prev: LineTree | LineNode = parent;
    let node: LineNode | undefined = parent.children[index];
    let p = parentPath;
    let needNumber = true;
    let first = true;
    while (node) {
      p = [...p, node.uci];
      const white = ply % 2 === 1;
      const label = white ? `${(ply + 1) / 2}.${node.san}` : needNumber ? `${ply / 2}...${node.san}` : node.san;
      out.push(btn(p, node, ply, label));
      needNumber = false;
      const cm = commentOf(p, node);
      if (cm) { out.push(<span key={`c${p.join(" ")}`} className="mt-comment">{cm}</span>); needNumber = true; }
      if (!first && prev.children.length > 1) {
        const pp = p.slice(0, -1);
        prev.children.slice(1).forEach((_, j) => {
          out.push(<span key={`v${p.join(" ")}-${j}`} className="mt-sub">({inline(pp, prev, j + 1, ply)})</span>);
        });
        needNumber = true;
      }
      first = false;
      prev = node;
      node = node.children[0];
      ply += 1;
    }
    return out;
  };

  // main line → items
  const items: Item[] = [];
  {
    let parent: LineTree | LineNode = tree;
    let p: string[] = [];
    let ply = off + 1;
    while (parent.children.length) {
      const n: LineNode = parent.children[0];
      const np = [...p, n.uci];
      items.push({ kind: "move", node: n, path: np, ply });
      const cm = commentOf(np, n);
      if (cm) items.push({ kind: "comment", text: cm, key: np.join(" ") });
      if (parent.children.length > 1) items.push({ kind: "vars", parent, parentPath: p, ply });
      parent = n;
      p = np;
      ply += 1;
    }
  }

  const rows: ReactNode[] = [];
  let row: { no: number; w: ReactNode; b: ReactNode } | null = null;
  const flush = () => {
    if (!row) return;
    const r = row;
    rows.push(
      <div key={`r${rows.length}`} className="mt-row">
        <span className="mt-no">{r.no}.</span>{r.w ?? <span className="mt-dots">…</span>}{r.b ?? <span className="mt-dots">…</span>}
      </div>);
    row = null;
  };
  for (const it of items) {
    if (it.kind === "move") {
      const white = it.ply % 2 === 1;
      if (white) {
        flush();
        row = { no: (it.ply + 1) / 2, w: btn(it.path, it.node, it.ply, it.node.san), b: null };
      } else {
        if (!row) row = { no: it.ply / 2, w: null, b: null };
        row.b = btn(it.path, it.node, it.ply, it.node.san);
        flush();
      }
    } else if (it.kind === "comment") {
      if (row && !(row as { b: unknown }).b) flush();
      else flush();
      rows.push(<div key={`c${it.key}`} className="mt-comment-row">{it.text}</div>);
    } else {
      flush();
      rows.push(
        <div key={`v${rows.length}`} className="mt-vars">
          {it.parent.children.slice(1).map((_, j) => (
            <div key={j} className="mt-var">{inline(it.parentPath, it.parent, j + 1, it.ply)}</div>
          ))}
        </div>);
    }
  }
  flush();

  return (
    <div className="move-tree" ref={box} role="list" aria-label="Moves and variations">
      {rows.length ? rows : <p className="muted small mt-empty">{empty ?? "Play a move on the board."}</p>}
    </div>
  );
}

/** ⏮ ◀ ▶ ⏭ (and flip, inside a workspace) plus line editing, shown only when it applies. */
export function LineControls({ lines, onNav, onRemove, allowClear = true }: {
  lines: Lines;
  onNav: (p: string[]) => void;
  onRemove?: (p: string[]) => void;
  allowClear?: boolean;
}) {
  const here = lines.path;
  const node = here.length ? nodeAtPath(lines.tree, here) : null;
  const removable = !!node && !node.locked;
  const promotable = canPromote(lines.tree, here);
  const n = countLeaves(lines.tree);
  const { toggle } = useFlip();
  const choices = (here.length ? node?.children : lines.tree.children) ?? [];
  return (
    <div className="line-controls">
      <div className="nav-row">
        <button onClick={() => onNav([])} disabled={!here.length} title="Start (Home)" aria-label="Start"><ChevronsLeft size={18} /></button>
        <button onClick={() => lines.prev && onNav(lines.prev)} disabled={!lines.prev} title="Back (←)" aria-label="Back"><ChevronLeft size={18} /></button>
        <button className="fwd" onClick={() => lines.next && onNav(lines.next)} disabled={!lines.next} title="Forward along this line (→)" aria-label="Forward"><ChevronRight size={18} /></button>
        <button onClick={() => lines.end && onNav(lines.end)} disabled={!lines.end} title="End of this line (End)" aria-label="End"><ChevronsRight size={18} /></button>
        <button onClick={() => lines.up && onNav(lines.up)} disabled={!lines.up} title="Out of the variation / previous line (↑)" aria-label="Previous line"><CornerLeftUp size={16} /></button>
        <button onClick={() => lines.down && onNav(lines.down)} disabled={!lines.down} title="Into a variation / next line (↓)" aria-label="Next line"><CornerDownRight size={16} /></button>
        {toggle && <button onClick={toggle} title="Flip the board (F)" aria-label="Flip the board"><ArrowUpDown size={16} /></button>}
      </div>
      {choices.length > 1 && (
        <div className="branch-row" role="group" aria-label="Moves from here">
          <span className="small muted">Next:</span>
          {choices.map((c, i) => (
            <button key={c.uci} className={`branch${i === 0 ? " main" : ""}`} onClick={() => onNav([...here, c.uci])}
              title={i === 0 ? "Main line (▶)" : i === 1 ? "Enter this variation (↓)" : "Enter this variation"}>
              {moveLabel(plyOffset(lines.startFen) + here.length + 1, c.san)}
            </button>
          ))}
        </div>
      )}
      {(promotable || removable || (allowClear && n > 1)) && (
        <div className="edit-row">
          {promotable && <button className="ghost" onClick={() => lines.promote(here)} title="Make this line the main line">↑ Make main line</button>}
          {removable && <button className="ghost" title="Delete this move and everything after it"
            onClick={() => (onRemove ?? lines.remove)(here)}>✕ Delete from here</button>}
          {allowClear && n > 1 && (
            <button className="ghost" title="Delete every line on this board"
              onClick={() => { if (window.confirm(`Delete all ${n} lines on this board?`)) lines.clear(); }}>Clear all lines</button>
          )}
        </div>
      )}
    </div>
  );
}

const nodeAtPath = (t: LineTree, p: string[]) => nodeAtTree(t, p) as LineNode | null;
