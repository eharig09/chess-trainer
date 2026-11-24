// Variation tree for analysis: every line I try is kept. Positions are addressed by their UCI path from the
// tree's start position. children[0] is the main continuation; later children are variations.
import { Chess } from "chess.js";

export interface LineNode {
  uci: string;
  san: string;
  children: LineNode[];
  /** Game moves in a review: can't be deleted or demoted. */
  locked?: boolean;
  /** Annotation after the move, like a PGN comment. */
  comment?: string;
  /** Move assessment shown after the SAN: !!, !, !?, ?!, ?, ?? */
  glyph?: string;
}

export const GLYPHS = ["!!", "!", "!?", "?!", "?", "??"] as const;
export interface LineTree {
  children: LineNode[];
  /** Drawn arrows and marked squares, per position (key: pathKey). */
  shapes?: Record<string, Shape[]>;
}

export type ShapeColor = "green" | "red" | "blue" | "yellow";
/** An arrow (from → to) or, without `to`, a marked square. */
export interface Shape {
  from: string;
  to?: string;
  color: ShapeColor;
}

/** Lichess-style toggle: same shape + colour removes it, another colour recolours it. */
export function toggleShape(list: Shape[], s: Shape): Shape[] {
  const i = list.findIndex((x) => x.from === s.from && (x.to ?? null) === (s.to ?? null));
  if (i < 0) return [...list, s];
  if (list[i].color === s.color) return list.filter((_, j) => j !== i);
  return list.map((x, j) => (j === i ? s : x));
}

/** Drop drawings of positions that no longer exist in the tree. */
export function pruneShapes(tree: LineTree): LineTree {
  if (!tree.shapes) return tree;
  const keep = Object.fromEntries(Object.entries(tree.shapes).filter(([k, v]) =>
    v.length && (k === "" || nodeAt(tree, k.split(" ")) !== null)));
  return { ...tree, shapes: keep };
}

export const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export const emptyTree = (): LineTree => ({ children: [] });
export const samePath = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);
export const isPrefix = (p: string[], of: string[]) => p.length <= of.length && p.every((x, i) => x === of[i]);
export const pathKey = (p: string[]) => p.join(" ");

function chessAt(startFen: string, path: string[]): Chess | null {
  const c = new Chess(startFen);
  for (const u of path) {
    try {
      c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u.length > 4 ? u[4] : undefined });
    } catch {
      return null;
    }
  }
  return c;
}

export function fenAt(startFen: string, path: string[]): string | null {
  return chessAt(startFen, path)?.fen() ?? null;
}

export function nodeAt(tree: LineTree, path: string[]): LineTree | LineNode | null {
  let cur: LineTree | LineNode = tree;
  for (const u of path) {
    const next: LineNode | undefined = cur.children.find((c) => c.uci === u);
    if (!next) return null;
    cur = next;
  }
  return cur;
}

/** Main continuation (children[0] chain) after `path`. */
export function continuation(tree: LineTree, path: string[]): string[] {
  const out: string[] = [];
  let n = nodeAt(tree, path);
  while (n && n.children.length) {
    const c: LineNode = n.children[0];
    out.push(c.uci);
    n = c;
  }
  return out;
}

const indexIn = (tree: LineTree, path: string[]) => {
  const parent = nodeAt(tree, path.slice(0, -1));
  return parent ? { parent, i: parent.children.findIndex((c) => c.uci === path[path.length - 1]) } : null;
};

/** ↓ — into the next line: the next alternative to the current move, or else the first variation of the next move. */
export function lineDown(tree: LineTree, path: string[]): string[] | null {
  if (path.length) {
    const at = indexIn(tree, path);
    if (at && at.i >= 0 && at.i < at.parent.children.length - 1) return [...path.slice(0, -1), at.parent.children[at.i + 1].uci];
  }
  const here = nodeAt(tree, path);
  return here && here.children.length > 1 ? [...path, here.children[1].uci] : null;
}

/** ↑ — back out: the previous alternative to the current move, or else back to the line this variation branched from. */
export function lineUp(tree: LineTree, path: string[]): string[] | null {
  if (!path.length) return null;
  const at = indexIn(tree, path);
  if (at && at.i > 0) return [...path.slice(0, -1), at.parent.children[at.i - 1].uci];
  for (let k = path.length - 1; k >= 0; k--) {
    const par = nodeAt(tree, path.slice(0, k));
    if (par && par.children[0] && par.children[0].uci !== path[k]) return [...path.slice(0, k), par.children[0].uci];
  }
  return null;
}

/** Copy-on-write insert of `path`; new moves become the last variation at their branch point. */
export function addPath(tree: LineTree, startFen: string, path: string[], locked = false): LineTree {
  if (!path.length) return tree;
  const c = new Chess(startFen);
  const root: LineTree = { ...tree, children: [...tree.children] };
  let cur: LineTree | LineNode = root;
  for (const u of path) {
    let san: string;
    try {
      san = c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u.length > 4 ? u[4] : undefined }).san;
    } catch {
      break; // illegal: keep what we have
    }
    const i: number = cur.children.findIndex((x) => x.uci === u);
    let next: LineNode;
    if (i >= 0) {
      next = { ...cur.children[i], children: [...cur.children[i].children], locked: cur.children[i].locked || locked };
      cur.children[i] = next;
      if (locked && i > 0) cur.children.unshift(...cur.children.splice(i, 1));   // game moves are always main
    } else {
      next = { uci: u, san, children: [], ...(locked ? { locked: true } : {}) };
      if (locked) cur.children.unshift(next);
      else cur.children.push(next);
    }
    cur = next;
  }
  return root;
}

function mapAt(tree: LineTree, parentPath: string[], fn: (parent: LineTree | LineNode) => void): LineTree {
  const root: LineTree = { ...tree, children: [...tree.children] };
  let cur: LineTree | LineNode = root;
  for (const u of parentPath) {
    const i: number = cur.children.findIndex((x) => x.uci === u);
    if (i < 0) return tree;
    const next: LineNode = { ...cur.children[i], children: [...cur.children[i].children] };
    cur.children[i] = next;
    cur = next;
  }
  fn(cur);
  return root;
}

/** Set or clear the comment / glyph of the move at `path`. */
export function annotate(tree: LineTree, path: string[], patch: { comment?: string; glyph?: string }): LineTree {
  if (!path.length || !nodeAt(tree, path)) return tree;
  return mapAt(tree, path.slice(0, -1), (parent) => {
    parent.children = parent.children.map((c) => {
      if (c.uci !== path[path.length - 1]) return c;
      const n: LineNode = { ...c, ...patch };
      if (!n.comment) delete n.comment;
      if (!n.glyph) delete n.glyph;
      return n;
    });
  });
}

/** Remove the move at `path` and everything after it (not for locked moves). */
export function removeAt(tree: LineTree, path: string[]): LineTree {
  const n = nodeAt(tree, path) as LineNode | null;
  if (!path.length || !n || n.locked) return tree;
  return pruneShapes(mapAt(tree, path.slice(0, -1), (parent) => {
    parent.children = parent.children.filter((c) => c.uci !== path[path.length - 1]);
  }));
}

/** Make the line through `path` the main line at every branch point (stops at locked siblings). */
export function promote(tree: LineTree, path: string[]): LineTree {
  let t = tree;
  for (let k = 1; k <= path.length; k++) {
    t = mapAt(t, path.slice(0, k - 1), (parent) => {
      const i = parent.children.findIndex((c) => c.uci === path[k - 1]);
      if (i > 0 && !parent.children[0].locked) {
        const [n] = parent.children.splice(i, 1);
        parent.children.unshift(n);
      }
    });
  }
  return t;
}

export function canPromote(tree: LineTree, path: string[]): boolean {
  let cur: LineTree | LineNode = tree;
  for (const u of path) {
    const i: number = cur.children.findIndex((c) => c.uci === u);
    if (i < 0) return false;
    if (i > 0 && !cur.children[0].locked) return true;
    cur = cur.children[i];
  }
  return false;
}

export function countLines(tree: LineTree): number {
  const leaves = (n: LineTree | LineNode): number => (n.children.length ? n.children.reduce((s, c) => s + leaves(c), 0) : 1);
  return tree.children.length ? leaves(tree) : 0;
}

/** Ply number (1 = White's first move) of the move at depth `i` (0-based) from a start FEN. */
export function plyOffset(startFen: string): number {
  const parts = startFen.split(" ");
  return (Number(parts[5] || 1) - 1) * 2 + (parts[1] === "b" ? 1 : 0);
}
