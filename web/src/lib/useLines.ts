// State for an analysis board with a persistent variation tree.
//   path  = the position shown (moves from the start)
//   line  = the line I'm on: going back keeps the moves ahead, so ▶ replays them, until I play a different
//           move — that creates a new line (the old one stays in the tree as a variation).
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import {
  addPath, annotate as annotateIn, continuation, emptyTree, fenAt, isPrefix, nodeAt, pathKey, promote as promoteIn,
  pruneShapes, removeAt,
  type LineTree, type Shape,
} from "./lines";

interface S { tree: LineTree; line: string[]; path: string[] }

export interface Lines {
  tree: LineTree;
  line: string[];
  path: string[];
  fen: string;
  loaded: boolean;
  /** Show a position (adds it to the tree if new). */
  goTo: (p: string[]) => void;
  /** Where the navigation buttons/keys lead. */
  prev: string[] | null;
  next: string[] | null;
  end: string[] | null;
  /** The main continuation after a path (to select a move "and what follows"). */
  lineThrough: (p: string[]) => string[];
  remove: (p: string[]) => void;
  promote: (p: string[]) => void;
  clear: () => void;
  /** Drawings saved (intentionally) on the current position. */
  savedShapes: Shape[];
  saveShapes: (s: Shape[]) => void;
  /** Comment / glyph on a move. */
  annotate: (p: string[], patch: { comment?: string; glyph?: string }) => void;
  /** Positions that have drawings (path keys), e.g. to flag them in the move list. */
  marked: Set<string>;
}

const EMPTY: Shape[] = [];

export function useLines(opts: {
  key: string | null;            // server storage key; null = don't persist
  startFen: string;
  base?: string[];               // locked main line (the game, in a review)
  locked?: string[][];           // more locked lines (a repertoire)
  navigate?: (p: string[]) => void;   // where keys/buttons go (default: goTo). The Explorer routes via the URL.
  keys?: boolean;
}): Lines {
  const { key, startFen, base = [], keys = true } = opts;
  const locked = opts.locked ?? [];
  const baseKey = base.join(",") + "|" + locked.map((l) => l.join(",")).join(";");
  const withLocked = (t: LineTree): LineTree => {
    let tree = t;
    for (const l of [...locked].reverse()) tree = addPath(tree, startFen, l, true);
    if (base.length) tree = addPath(tree, startFen, base, true);
    return tree;
  };
  const init = (): S => {
    const tree = withLocked(emptyTree());
    return { tree, line: base.length ? [...base] : continuation(tree, []), path: [] };
  };
  const [s, setS] = useState<S>(init);
  const [loaded, setLoaded] = useState(!key);
  const saveTimer = useRef<number | null>(null);
  const skipSave = useRef(true);

  // load (and re-load when the key changes)
  useEffect(() => {
    let alive = true;
    setLoaded(!key);
    skipSave.current = true;
    if (!key) {
      setS((cur) => {
        const fresh = init();
        const path = nodeAt(fresh.tree, cur.path) ? cur.path : [];
        return { ...fresh, path, line: [...path, ...continuation(fresh.tree, path)] };
      });
      return;
    }
    api.getLines(key).then((stored) => {
      if (!alive) return;
      setS((cur) => {
        let tree: LineTree = withLocked(stored?.tree ?? emptyTree());
        tree = addPath(tree, startFen, cur.path);
        const storedLine = stored?.line && nodeAt(tree, stored.line) ? stored.line : null;
        const line = storedLine && isPrefix(cur.path, storedLine) ? storedLine
          : [...cur.path, ...continuation(tree, cur.path)];
        return { tree, line, path: cur.path };
      });
      setLoaded(true);
    }).catch(() => alive && setLoaded(true));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, startFen, baseKey]);

  // save (debounced) after the first load
  useEffect(() => {
    if (!key || !loaded) return;
    if (skipSave.current) { skipSave.current = false; return; }
    if (saveTimer.current) window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => { api.saveLines(key, s.tree, s.line).catch(() => {}); }, 500);
  }, [key, loaded, s.tree, s.line]);

  const goTo = useCallback((p: string[]) => {
    setS((cur) => {
      const tree = addPath(cur.tree, startFen, p);
      const line = isPrefix(p, cur.line) ? cur.line : [...p, ...continuation(tree, p)];
      return { tree, line, path: p };
    });
  }, [startFen]);

  const nav = opts.navigate ?? goTo;
  const prev = s.path.length ? s.path.slice(0, -1) : null;
  const next = s.line.length > s.path.length && isPrefix(s.path, s.line) ? s.line.slice(0, s.path.length + 1) : null;
  const end = s.line.length > s.path.length && isPrefix(s.path, s.line) ? s.line : null;

  useEffect(() => {
    if (!keys) return;
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select")) return;
      if (e.key === "ArrowLeft" && prev) { e.preventDefault(); nav(prev); }
      if (e.key === "ArrowRight" && next) { e.preventDefault(); nav(next); }
      if (e.key === "Home" && s.path.length) { e.preventDefault(); nav([]); }
      if (e.key === "End" && end) { e.preventDefault(); nav(end); }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [keys, prev, next, end, nav, s.path.length]);

  const remove = useCallback((p: string[]) => {
    setS((cur) => {
      const tree = removeAt(cur.tree, p);
      if (tree === cur.tree) return cur;
      const path = isPrefix(p, cur.path) ? p.slice(0, -1) : cur.path;
      const line = isPrefix(p, cur.line) ? [...path, ...continuation(tree, path)] : cur.line;
      return { tree, line, path };
    });
  }, []);

  const promote = useCallback((p: string[]) => setS((cur) => ({ ...cur, tree: promoteIn(cur.tree, p) })), []);

  const clear = useCallback(() => setS((cur) => {
    const fresh = init();
    const path = isPrefix(cur.path, base) ? cur.path : [];
    // drawings on positions that survive (the game, in a review) are kept
    return { ...fresh, tree: pruneShapes({ ...fresh.tree, shapes: cur.tree.shapes }), path };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [baseKey, startFen]);

  const annotate = useCallback((p: string[], patch: { comment?: string; glyph?: string }) =>
    setS((cur) => ({ ...cur, tree: annotateIn(cur.tree, p, patch) })), []);

  const saveShapes = useCallback((list: Shape[]) => setS((cur) => {
    const k = pathKey(cur.path);
    const shapes = { ...(cur.tree.shapes ?? {}) };
    if (list.length) shapes[k] = list;
    else delete shapes[k];
    return { ...cur, tree: { ...cur.tree, shapes } };
  }), []);

  return {
    ...s, loaded, goTo, prev, next, end, remove, promote, clear, saveShapes, annotate,
    savedShapes: s.tree.shapes?.[pathKey(s.path)] ?? EMPTY,
    marked: new Set(Object.keys(s.tree.shapes ?? {})),
    fen: fenAt(startFen, s.path) ?? startFen,
    lineThrough: (p: string[]) => [...p, ...continuation(s.tree, p)],
  };
}
