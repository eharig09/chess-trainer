import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type RepChapter, type RepConflict, type RepertoireItem, type RepFix, type RepGap, type RepGame, type RepMoment, type RepNote, type RepUndo, type Side } from "../../api";
import { MoveTree } from "../../components/MoveTree";
import { MovesPanel, Workspace } from "../../components/Workspace";
import { formatLine, moveLabel, PieceBoard } from "../../components/PieceBoard";
import { isPrefix, nodeAt, START_FEN, type LineNode } from "../../lib/lines";
import { shortDate } from "../../lib/format";
import { useLines } from "../../lib/useLines";
import { RepertoireDrill, type QueueLine } from "./RepertoireDrill";
import { ChapterList, ChapterPicker, ChapterStudy, ConflictCard, type Done, undoDone } from "./RepertoireChapters";
import { moveArrows, MoveStatsTable, PositionHeader, repMovesAt, useMoveRows, useOpeningNode } from "./MoveStats";
import { InlineLoading } from "../../components/Loading";

const epd3 = (fen: string) => fen.split(" ").slice(0, 3).join(" ");
const EXIT_TEXT: Record<string, (g: RepGame) => string> = {
  mine: (g) => `You left your lines with ${g.exit.played} (your move: ${g.exit.expected?.join(" / ")})`,
  theirs: (g) => `Opponent left your lines with ${g.exit.played} (you prepared ${g.exit.expected?.join(" / ")})`,
  line_end: (g) => `Your line ended; the game went on with ${g.exit.played}`,
  not_covered: (g) => `Not covered by your lines (${g.exit.played})`,
  no_repertoire: (g) => `No ${g.my_color} repertoire yet`,
  complete: () => "Stayed in your lines the whole game",
};

const hashQuery = () => new URLSearchParams(window.location.hash.split("?")[1] ?? "");

// #/openings/repertoire?color=black&path=e2e4,c7c6,b1c3&game=<id>: open at a position from a game (a review follow-up)
function arrival(): { color: Side; path: string[]; game: string | null } | null {
  const q = hashQuery();
  const color = q.get("color");
  if ((color !== "white" && color !== "black") || q.get("fix")) return null;
  return { color, path: (q.get("path") ?? "").split(",").filter((u) => /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(u)), game: q.get("game") };
}

export function Repertoire({ onExplore }: { onExplore: (color: Side, path: string[]) => void }) {
  const [arrive, setArrive] = useState(arrival);
  const [fromGame, setFromGame] = useState<{ path: string; game: string | null } | null>(null);
  // #/openings/repertoire?fix=<journal id>&color=white: an opening mistake from my journal, to fix in my lines
  const [fixId, setFixId] = useState<number | null>(() => Number(hashQuery().get("fix")) || null);
  const [fix, setFix] = useState<RepFix | null>(null);
  const [fixChapter, setFixChapter] = useState<string | null>(null);
  const fixPlaced = useRef(false);
  const [color, setColor] = useState<Side>(() => arrive?.color
    ?? (fixId && hashQuery().get("color") === "white" ? "white" : "black"));
  const [items, setItems] = useState<RepertoireItem[] | null>(null);
  const [notes, setNotes] = useState<RepNote[]>([]);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [games, setGames] = useState<RepGame[]>([]);
  const [drill, setDrill] = useState<"due" | "random" | null>(null);
  // #/openings/repertoire?drill=<id>: drill that one line (a follow-up from a game review), recorded as usual
  const [only, setOnly] = useState<number | null>(() => Number(new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("drill")) || null);
  const [tab, setTab] = useState("position");
  const [draft, setDraft] = useState<{ field: string; text: string; game_id: string | null; ply: number | null; hint?: string }>(
    { field: "placement", text: "", game_id: null, ply: null });
  const [done, setDone] = useState<Done | null>(null);   // the last edit to my lines
  // chapters (my lines grouped for study) or the board with the whole tree; arriving from a game opens the board
  const [view, setView] = useState<"chapters" | "board">(() => arrive || only || fixId ? "board"
    : localStorage.getItem("rep-view") === "board" ? "board" : "chapters");
  const showView = (v: "chapters" | "board") => { setView(v); localStorage.setItem("rep-view", v); };
  const [study, setStudy] = useState<{ chapter: RepChapter; at: number } | null>(null);
  const [queue, setQueue] = useState<{ title: string; lines: QueueLine[]; key: number } | null>(null);
  const [moments, setMoments] = useState<{ lines: Record<string, RepMoment[]>; pending: number } | null>(null);
  const [gaps, setGaps] = useState<{ gaps: RepGap[]; my_games: number; club_missing: number } | null>(null);
  // positions my lines answer differently depending on the move order (checked whenever my lines change)
  const [conflicts, setConflicts] = useState<RepConflict[]>([]);

  const loadItems = useCallback(() => api.repertoire().then(setItems).catch(() => setItems([])), []);
  const loadNotes = useCallback(() => api.repNotes(color).then((r) => { setNotes(r.notes); setFields(r.fields); }), [color]);
  useEffect(() => { loadItems(); api.repGames(20).then(setGames).catch(() => setGames([])); }, [loadItems]);
  useEffect(() => { loadNotes(); }, [loadNotes]);
  useEffect(() => {
    setMoments(null); setGaps(null);
    api.repMoments(color).then(setMoments).catch(() => setMoments(null));
    api.repGaps(color).then(setGaps).catch(() => setGaps(null));
    api.repConflicts(color).then((r) => setConflicts(r.conflicts)).catch(() => setConflicts([]));
  }, [color, items]);
  // the engine check by position: key moves (with the path to them, for the move list) and flexible orders
  const checked = useMemo(() => {
    const keyPaths = new Set<string>();
    const byEpd = new Map<string, RepMoment[]>();
    for (const [p, ms] of Object.entries(moments?.lines ?? {})) {
      const parts = p.split(" ");
      for (const m of ms) {
        if (m.kind === "key") keyPaths.add(parts.slice(0, m.ply + 1).join(" "));
        if (m.kind === "plain") continue;
        const k = epd3(m.epd + " 0 1");
        const list = byEpd.get(k) ?? [];
        if (!list.some((x) => x.uci === m.uci && x.kind === m.kind)) list.push(m);
        byEpd.set(k, list);
      }
    }
    return { keyPaths, byEpd };
  }, [moments]);

  const mine = useMemo(() => (items ?? []).filter((i) => i.color === color), [items, color]);
  // most-populated branch first at every step, so the main line is the one with the most lines behind it
  const locked = useMemo(() => {
    const paths = mine.map((i) => i.path.split(" "));
    const count = (pre: string[]) => paths.filter((q) => isPrefix(pre, q)).length;
    const key = (pth: string[]) => pth.map((_, k) => count(pth.slice(0, k + 1)));
    return [...paths].sort((a, b) => {
      const ka = key(a), kb = key(b);
      for (let k = 0; k < Math.min(ka.length, kb.length); k++) {
        if (a[k] !== b[k]) return kb[k] - ka[k] || (a[k] < b[k] ? -1 : 1);
      }
      return a.length - b.length;
    });
  }, [mine]);
  const lines = useLines({ key: null, startFen: START_FEN, locked });
  const path = lines.path;
  const node = path.length ? (nodeAt(lines.tree, path) as LineNode | null) : null;
  const inRep = !path.length || !!node?.locked;
  const endsWithMine = path.length > 0 && (path.length % 2 === 1) === (color === "white");
  const throughLines = mine.filter((i) => isPrefix(path, i.path.split(" ")));
  const fenNow = lines.fen;

  // arriving from a game: go to its position once my lines are loaded (the tree is rebuilt when they load)
  useEffect(() => {
    if (!arrive || !items) return;
    lines.goTo(arrive.path);
    setFromGame({ path: arrive.path.join(" "), game: arrive.game });
    setArrive(null);
    window.history.replaceState(null, "", "#/openings/repertoire");
  }, [arrive, items, lines]);

  // an opening mistake to fix: load it (again whenever my lines change, so it knows when it's done), then go to the
  // mistake's position with the engine's move played
  useEffect(() => {
    if (!fixId) return;
    api.repFix(fixId).then((f) => { setFix(f); setFixChapter((c) => c ?? f.chapter); }).catch(() => setFixId(null));
  }, [fixId, items]);
  useEffect(() => {
    if (!fix || !items || fixPlaced.current) return;
    if (fix.color !== color) { setColor(fix.color); return; }
    fixPlaced.current = true;
    lines.goTo(fix.path);
    setTab("position");
    window.history.replaceState(null, "", "#/openings/repertoire");
  }, [fix, items, color, lines]);
  const openFix = (f: RepFix) => {
    fixPlaced.current = false;
    setFix(f); setFixId(f.journal_id); setFixChapter(f.chapter); setDone(null);
    showView("board");
  };
  const closeFix = () => { setFix(null); setFixId(null); setFixChapter(null); };

  // results from here: my games, the engine, club players; my repertoire moves tagged
  const { node: stats } = useOpeningNode(color, path);
  const [hoverUci, setHoverUci] = useState<string | null>(null);
  useEffect(() => { setHoverUci(null); }, [color, path.join(",")]);
  const repMoves = useMemo(() => repMovesAt(mine, stats?.path ?? []), [mine, stats]);
  const rows = useMoveRows(stats, color, repMoves);
  const fresh = stats && stats.fen === fenNow ? stats : null;
  // games that left my lines exactly here
  const leftHere = games.filter((g) => g.my_color === color && g.exit.rep_path && g.exit.rep_path.join(" ") === path.join(" ")
    && ["mine", "theirs", "line_end"].includes(g.exit.kind));
  const exitPaths = useMemo(() => new Set(games.filter((g) => g.my_color === color && g.exit.rep_path).map((g) => g.exit.rep_path!.join(" "))), [games, color]);

  // notes on the way to this position, plus notes on the same position reached by another move order
  const here = notes.filter((n) => {
    const p = n.path ? n.path.split(" ") : [];
    if (isPrefix(p, path)) return true;
    return epd3(fenAt(p)) === epd3(fenNow);
  });
  const notedPaths = useMemo(() => new Set(notes.map((n) => n.path)), [notes]);

  if (drill) return <RepertoireDrill color={color} random={drill === "random"} onExit={() => { setDrill(null); loadItems(); }} />;
  if (queue) return <RepertoireDrill key={queue.key} color={color} queue={queue} onExit={() => { setQueue(null); loadItems(); }}
    onRequeue={(ls) => setQueue({ title: queue.title, lines: ls, key: queue.key + 1 })} />;
  if (study) return <ChapterStudy key={study.chapter.name} color={color} chapter={study.chapter} startAt={study.at}
    onExit={() => setStudy(null)} onDrill={() => { setQueue({ title: study.chapter.name, lines: study.chapter.lines, key: 0 }); setStudy(null); }} />;
  if (!items) return <InlineLoading label="Loading…" />;
  const onlyLine = only ? items.find((i) => i.id === only) : undefined;
  if (onlyLine) {
    return <RepertoireDrill color={onlyLine.color} only={onlyLine} onExit={() => {
      setOnly(null); window.history.replaceState(null, "", "#/openings/repertoire"); loadItems();
    }} />;
  }

  // ---- editing my lines: every change can be undone
  const isMine = (k: number) => (k % 2 === 0) === (color === "white");     // the move at index k is mine
  const label = (p: string[]) => plyLabel(p.join(" "));
  const edited = async (text: string, undo: RepUndo, goTo?: string[]) => {
    setDone({ text, undo }); setFromGame(null);
    await loadItems();
    if (goTo) lines.goTo(goTo);
  };
  const plural = (n: number) => `${n} line${n === 1 ? "" : "s"}`;
  // off my lines: where the board left them, and my move there if the board changed it
  const off = inRep ? -1 : path.findIndex((_, k) => !(nodeAt(lines.tree, path.slice(0, k + 1)) as LineNode | null)?.locked);
  const offAt = off >= 0 ? path.slice(0, off) : path;
  const offFrom = off > 0 ? (nodeAt(lines.tree, offAt) as LineNode | null) : off === 0 ? lines.tree : null;
  const myOld = off >= 0 && isMine(off) ? (offFrom?.children ?? []).filter((c) => c.locked).map((c) => [...offAt, c.uci]) : [];
  const extending = inRep ? undefined : mine.filter((i) => { const q = i.path.split(" "); return q.length < path.length && isPrefix(q, path); })
    .sort((a, b) => b.path.length - a.path.length)[0];
  const myHere = inRep && path.length % 2 === (color === "white" ? 0 : 1) ? (node ?? lines.tree).children.filter((c) => c.locked) : [];

  const addLine = async () => {
    const r = await api.addRepertoire({ color, path, source: "current" });
    edited(r.extended ? `Extended ${formatLine(r.extended.split(" "))} to ${formatLine(r.san_line.split(" "))}.`
      : `Added ${formatLine(r.san_line.split(" "))}.`, r.undo);
  };
  const replaceMove = async (old: string[]) => {
    const r = await api.repEdit({ op: "replace", color, path: old, new_path: path });
    edited(`${label(old)} is now ${label(path.slice(0, old.length))}: ${plural(r.removed.length)} through ${label(old)} removed.`, r.undo);
  };
  const removeHere = async () => {
    const r = await api.repEdit({ op: "remove", color, path });
    edited(`Removed ${label(path)} and what follows (${plural(r.removed.length)})${r.kept ? `; ${formatLine(r.kept.split(" "))} stays as a line` : ""}.`,
      r.undo, path.slice(0, -1));
  };
  const applyFix = async () => {
    if (!fix) return;
    const r = await api.repApplyFix(fix.journal_id, fixChapter);
    await edited(`${r.kind === "replace" ? "Replaced it" : r.extended ? `Extended ${formatLine(r.extended.split(" "))}` : "Added the line"}${
      r.chapter ? ` in "${r.chapter}"` : ""}. It's due now, at the front of your drill queue.`, r.undo);
    setDraft({ field: "reminder", text: fix.lesson ?? "", game_id: fix.game_id, ply: fix.ply,
      hint: `One note while it's fresh: why ${fix.best}, not ${fix.played}? (your game vs ${fix.opponent})` });
  };
  const undoEdit = async () => {
    if (!done?.undo && !done?.undoFn) return;
    await undoDone(done);
    setDone({ text: "Undone." });
    loadItems();
  };
  const chapterNames = [...new Set(mine.map((i) => i.chapter).filter((c): c is string => !!c))];
  // the board is at an opening mistake's fix that isn't in my lines yet: the fix's own button adds it
  const fixPending = !!fix && !fix.fixed && fix.kind !== "drill" && path.join(" ") === fix.path.join(" ");
  const hereChapters = [...new Set(throughLines.map((i) => i.chapter).filter(Boolean))];
  const moveHere = async (name: string) => {
    const r = await api.repMoveLines(throughLines.map((i) => i.id), name);
    edited(`Put ${plural(throughLines.length)} in "${r.chapter}".`, r.undo);
  };
  const saveNote = async () => {
    if (!draft.text.trim()) return;
    await api.addRepNote({ color, path, field: draft.field, text: draft.text, game_id: draft.game_id, ply: draft.ply });
    setDraft({ field: draft.field, text: "", game_id: null, ply: null });
    loadNotes();
    api.repGames(20).then(setGames);
    if (fix) api.repFix(fix.journal_id).then(setFix).catch(() => {});
  };
  const noteFromGame = (g: RepGame) => {
    if (!g.exit.rep_path) return;
    if (g.my_color !== color) setColor(g.my_color);
    lines.goTo(g.exit.rep_path);
    setDraft({ field: g.exit.default_field ?? "placement", text: "", game_id: g.id, ply: g.exit.ply ?? null,
      hint: `${g.date} vs ${g.opponent}: ${EXIT_TEXT[g.exit.kind]?.(g) ?? ""}` });
    setTab("position");
  };

  const grouped = Object.keys(fields).map((f) => ({ f, list: here.filter((n) => n.field === f) })).filter((x) => x.list.length);
  const plyLabel = (p: string) => {
    const parts = p ? p.split(" ") : [];
    if (!parts.length) return "start";
    const c = new Chess();
    let san = "";
    for (const u of parts) san = c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san;
    return moveLabel(parts.length, san);
  };

  return (
    <div className="repertoire">
      <div className="row spread" style={{ marginBottom: "0.8rem" }}>
        <div className="seg">
          {(["black", "white"] as Side[]).map((c) => (
            <button key={c} aria-pressed={color === c} onClick={() => { setColor(c); lines.goTo([]); setDone(null); }}>
              As {c} ({(items ?? []).filter((i) => i.color === c).length})
            </button>
          ))}
        </div>
        <div className="seg compact" aria-label="View">
          <button aria-pressed={view === "chapters"} onClick={() => showView("chapters")}
            title="Your lines grouped into chapters, to study and drill one at a time">Chapters</button>
          <button aria-pressed={view === "board"} onClick={() => showView("board")}
            title="All your lines as one tree on the board: add, change and annotate them">Board</button>
        </div>
        <div className="row">
          <button className="primary" disabled={!mine.length} onClick={() => setDrill("due")}>Drill due {color} lines</button>
          <button disabled={!mine.length} onClick={() => setDrill("random")} title="Any of your lines, due or not, in random order">
            Random {color} drill</button>
        </div>
      </div>

      {view === "chapters" ? (
        <ChapterList color={color}
          onStudy={(c, at = 0) => setStudy({ chapter: c, at })}
          onDrill={(c) => setQueue({ title: c.name, lines: c.lines, key: 0 })}
          onShow={(l) => { showView("board"); lines.goTo(l.path.split(" ")); setTab("position"); }}
          onDrillLine={(l) => setOnly(l.id)} onFix={openFix}
          onGoTo={(p) => { showView("board"); lines.goTo(p); setTab("position"); }} />
      ) : <>
      {color === "white" && !mine.length && (
        <p className="callout">
          Weeks 9–12 of your plan start with choosing one main first move as White (the plan suggests 1.e4). Play the
          moves you want on the board and add each line here, or{" "}
          <button className="link" onClick={() => onExplore("white", [])}>look at suggestions in the explorer</button>.
        </p>
      )}

      {fix && (() => {
        const atFix = path.join(" ") === fix.path.join(" ");
        const chapterTxt = fix.chapter ? <> in <em>{fix.chapter}</em></> : null;
        return (
          <div className="callout fix-callout">
            <p>
              <strong>An opening mistake from your game vs {fix.opponent} ({shortDate(fix.date)}):</strong> you played{" "}
              <strong className="bad-ink">{fix.played}</strong>{fix.loss ? <span className="small muted"> (−{Math.round(fix.loss)}%)</span> : null};
              the engine's move is <strong className="good-ink">{fix.best}</strong>.{" "}
              {fix.exit?.kind === "theirs" ? `Your opponent had left your lines with ${fix.exit.played}.`
                : fix.exit?.kind === "line_end" ? `Your lines had ended; the game went on with ${fix.exit.played}.`
                : fix.exit?.kind === "not_covered" ? "Your lines didn't cover this game." : ""}
              <button className="link small fix-close" onClick={closeFix} aria-label="Close">✕</button>
            </p>
            {fix.lesson && <p className="hint small">Your lesson: {fix.lesson}</p>}
            {fix.kind === "drill" ? (
              <p className="small">
                {fix.fixed ? <span className="good-ink">✓ You've drilled your line since. </span> : null}
                You had left your lines earlier with {fix.exit?.played} (your move: {fix.exit?.expected?.join(" / ")}), so the fix
                is knowing your line.{" "}
                {fix.line_id && <button className={fix.fixed ? "small-btn" : "primary small-btn"} onClick={() => setOnly(fix.line_id)}>Drill it now</button>}
                <span className="muted"> If you meant to play {fix.exit?.played}, the board shows the game's moves with the engine's
                  move: replace your move or keep both.</span>
              </p>
            ) : fix.fixed ? (
              <p className="small">
                <span className="good-ink">✓ {fix.best} is in your repertoire{chapterTxt}.</span>{" "}
                {fix.line_id && <button className="small-btn" onClick={() => setOnly(fix.line_id)}>Drill it now</button>}{" "}
                {!fix.noted && <span className="muted">Then one note for it below, while it's fresh.</span>}
              </p>
            ) : (
              <div className="row wrap">
                <button className="primary" onClick={applyFix}>
                  {fix.kind === "replace" ? `Replace ${fix.played} with ${fix.best} in my lines` : `Add ${fix.best} to my repertoire`}</button>
                <span className="small muted">in</span>
                <ChapterPicker names={chapterNames} current={fixChapter}
                  label={fixChapter ?? "Choose a chapter…"} onPick={setFixChapter} />
                {!atFix && <button className="link small" onClick={() => lines.goTo(fix.path)}>Back to the mistake</button>}
              </div>
            )}
          </div>
        );
      })()}

      {(() => {
        const here = conflicts.find((c) => epd3(c.fen) === epd3(fenNow));
        if (here) return (
          <div className="callout conflict-callout">
            <ConflictCard c={here} color={color} onShow={(p) => lines.goTo(p)}
              onChanged={async (d) => { setDone(d); setFromGame(null); await loadItems(); }} />
          </div>
        );
        if (!conflicts.length) return null;
        return (
          <p className="conflict-strip small">
            ⚠ {conflicts.length === 1 ? "One position" : `${conflicts.length} positions`} in your {color} lines
            {conflicts.length === 1 ? " gets" : " get"} a different move depending on the move order.{" "}
            <button className="link small" onClick={() => { lines.goTo(conflicts[0].orders[0].path); setTab("position"); }}>
              Show {conflicts.length === 1 ? "it" : "the first"}</button>
          </p>
        );
      })()}

      {fromGame && (() => {
        const g = games.find((x) => x.id === fromGame.game);
        const here = path.join(" ") === fromGame.path;
        const replies = here ? (node ?? lines.tree).children.filter((c) => c.locked).map((c) => plyLabel(`${fromGame.path} ${c.uci}`)) : [];
        return (
          <p className="callout">
            {g ? <>Your game vs {g.opponent} ({shortDate(g.date)}) left your lines here, with {plyLabel(fromGame.path)}. </>
              : <>A game left your lines here, with {plyLabel(fromGame.path)}. </>}
            {here && replies.length ? `Your repertoire now answers it with ${replies.join(" or ")}.`
              : here ? (endsWithMine ? "Add this line to keep it." : "Play your reply on the board (the table below shows how it scores), then add the line.")
              : endsWithMine && !inRep ? "Add this line to keep it, or go back to try another reply."
              : <button className="link" onClick={() => lines.goTo(fromGame.path.split(" "))}>Back to the game's position</button>}
          </p>
        );
      })()}

      <Workspace
        nav={{ prev: lines.prev ? () => lines.goTo(lines.prev!) : null, next: lines.next ? () => lines.goTo(lines.next!) : null }}
        board={<PieceBoard drawable id={`rep-${color}`} fen={fenNow} orientation={color} askPromotion
          lastMove={path[path.length - 1] ?? null} onMove={(u) => lines.goTo([...path, u])}
          arrows={fresh ? moveArrows(fresh, rows, hoverUci) : []} />}
        moves={
          <MovesPanel lines={lines} onNav={lines.goTo} allowClear={false}
            head={<span className="small muted">Your lines · <span title="A dot marks a position with notes">• notes</span>
              {checked.keyPaths.size > 0 && <> · <span className="key-move" title="Bold with !: a key move, where another order or move costs something">key move!</span></>}
              {exitPaths.size > 0 && <> · <span className="exit-key" title="Underlined: recent games left your lines here">left here</span></>}</span>}>
            <MoveTree tree={lines.tree} startFen={START_FEN} path={path} line={lines.line} onSelect={lines.goTo}
              marked={notedPaths} cellClass={(p, n) => `${n.locked ? "" : "var-move"}${exitPaths.has(p.join(" ")) ? " exit-here" : ""}${checked.keyPaths.has(p.join(" ")) ? " key-move" : ""}`}
              empty="No lines yet: play moves on the board and add them." />
          </MovesPanel>
        }
        tab={tab} onTab={setTab}
        tools={[
          { key: "position", label: "This position", content: <div className="pad">
          {(() => {
            const title = (hereChapters.length === 1 ? hereChapters[0] : null) ?? throughLines[0]?.name
              ?? (path.length ? "Outside your repertoire" : "Your " + color + " repertoire");
            const sub = (
              <p className="small">
                {path.length ? formatLine(path.map((_, i) => lines.tree && sanAt(lines.tree, path.slice(0, i + 1))), 1) : "Start position"}
                {" · "}{inRep ? `${throughLines.length} line${throughLines.length === 1 ? "" : "s"} through here` : "not in your repertoire (try moves freely; nothing is saved until you add the line)"}
              </p>
            );
            return fresh ? <PositionHeader node={fresh} color={color} title={title} sub={sub} />
              : <><h2 className="opening-name">{title}</h2>{sub}</>;
          })()}
          <div className="rep-edit">
            {myHere.length > 0 && (
              <p className="small muted">Your move here: <strong>{myHere.map((c) => label([...path, c.uci])).join(" or ")}</strong>. To change it,
                play another move on the board.</p>
            )}
            {!inRep && off >= 0 && myOld.length > 0 && (
              <p className="small">You've left your lines with {label(path.slice(0, off + 1))}, where you play {myOld.map(label).join(" or ")}.
                {!endsWithMine && " End the line on your own move, then replace your move with this or keep both."}</p>
            )}
            {!fixPending && <div className="row wrap">
              {!inRep && endsWithMine && myOld.map((old) => (
                <button key={old.join(" ")} className="primary" onClick={() => replaceMove(old)}
                  title={`Removes the ${plural(mine.filter((i) => isPrefix(old, i.path.split(" "))).length)} through ${label(old)} and adds this one`}>
                  Replace {label(old)} with {label(path.slice(0, old.length))}</button>
              ))}
              {!inRep && endsWithMine && (
                <button className={myOld.length ? "" : "primary"} onClick={addLine}>
                  {myOld.length ? "Keep both: add as another line" : extending ? `Extend your line ${formatLine(extending.san_line.split(" "))}` : "Add this line to my repertoire"}</button>
              )}
              {!inRep && !endsWithMine && path.length > 0 && !myOld.length && <span className="small muted">End the line on your own move to add it.</span>}
              {inRep && path.length > 0 && <>
                <button className="small-btn" onClick={removeHere}
                  title={`Takes ${label(path)} out of your lines, with the ${plural(throughLines.length)} through it`}>
                  Remove {label(path)} and what follows</button>
                <ChapterPicker names={chapterNames} current={hereChapters.length === 1 ? hereChapters[0] : null}
                  label={throughLines.length > 1 ? `Put the ${throughLines.length} lines through here in…` : "Put this line in chapter…"}
                  onPick={moveHere} />
              </>}
              <button className="link small" onClick={() => onExplore(color, path)}>Open in explorer</button>
            </div>}
            {fixPending && <p className="small muted">Add it with the button above the board: it's then due at once, at the
              front of your drill queue.</p>}
            {done && <p className="small good-ink">{done.text}{" "}{(done.undo || done.undoFn) && <button className="link small" onClick={undoEdit}>Undo</button>}</p>}
          </div>

          {inRep && (checked.byEpd.get(epd3(fenNow)) ?? []).map((m) => (
            <p key={`${m.uci}-${m.kind}`} className={`move-check ${m.kind}`}>
              <strong>{m.kind === "key" ? `Key move: ${m.san}!` : `Flexible: ${m.san}`}</strong> {m.why}
            </p>
          ))}

          {leftHere.length > 0 && (
            <div className="left-here">
              <h3>Your games left your lines here</h3>
              <ul>
                {leftHere.map((g) => (
                  <li key={g.id}>
                    <span><a href={`#/games/${g.id}`}>{shortDate(g.date)} vs {g.opponent}</a>{" "}
                      <span className="small muted">{EXIT_TEXT[g.exit.kind]?.(g)}</span></span>
                    {g.exit.noted ? <span className="badge good">✓ noted</span>
                      : <button className="link small" onClick={() => noteFromGame(g)}>Add a note</button>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {fresh && (
            <div className="from-here">
              <h3>From here</h3>
              <MoveStatsTable node={fresh} rows={rows} repMoves={repMoves} hoverUci={hoverUci} onHover={setHoverUci}
                onPlay={(u) => lines.goTo([...path, u])} legend={false} />
            </div>
          )}

          <div className="card">
            <h3>Notes for this position</h3>
            {grouped.length === 0 && <p className="small muted">No notes yet on the way to this position.</p>}
            {grouped.map(({ f, list }) => (
              <div key={f} className="rep-field">
                <h4>{fields[f]}</h4>
                <ul className="plain">
                  {list.map((n) => (
                    <li key={n.id}>
                      {n.text}{" "}
                      <span className="small muted">
                        (at {plyLabel(n.path)}{n.game_id ? ` · from your game vs ${n.opponent}, ${shortDate(n.game_date)}` : ""})
                      </span>{" "}
                      <button className="link small" onClick={async () => { await api.deleteRepNote(n.id); loadNotes(); }}>delete</button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            <div className="rep-note-form">
              {draft.hint && <p className="small hint">{draft.hint}</p>}
              <div className="row wrap">
                <select value={draft.field} onChange={(e) => setDraft({ ...draft, field: e.target.value })} aria-label="Note type">
                  {Object.entries(fields).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <span className="small muted">for {plyLabel(path.join(" "))}</span>
              </div>
              <textarea rows={2} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })}
                placeholder="e.g. Bishop to f5 before ...e6; break with ...c5 against the Advance" className="lesson-input" />
              <button className="primary" disabled={!draft.text.trim()} onClick={saveNote}>Save note</button>
            </div>
          </div>

          </div> },
          { key: "gaps", label: "Gaps", badge: gaps?.gaps.filter((g) => g.kind === "hole").length || null, content: <>
          <div className="card">
            <h3>Replies you haven't prepared</h3>
            <p className="small muted">Your opponents' moves that lead out of your {color} lines, most frequent first: how
              many of your {gaps?.my_games ?? ""} {color} games had it, and the share of club games (Lichess, 1200–1600 blitz
              and rapid) that reach it when your repertoire is played. Moves that transpose into your lines don't count.</p>
            {!gaps ? <InlineLoading label="Loading…" /> : !gaps.gaps.length ? <p className="small">No gaps found.</p> : (
              <table className="table compact gaps">
                <thead><tr><th>Their move</th><th className="num">Your games</th><th className="num">Club</th></tr></thead>
                <tbody>
                  {gaps.gaps.map((g) => (
                    <tr key={`${g.path.join(" ")} ${g.uci}`}>
                      <td>
                        <strong>{g.label}</strong>{" "}
                        <span className="badge" title={g.kind === "hole" ? "You prepared other replies here, not this one" : "Your line ends here"}>
                          {g.kind === "hole" ? "not prepared" : "after your line"}</span>
                        <div className="small muted">{g.line ? <>after {formatLine(g.line.split(" "))}</> : "as the first move"}</div>
                        <button className="link small" onClick={() => { lines.goTo([...g.path, g.uci]); setTab("position"); }}>Prepare a reply</button>
                      </td>
                      <td className="num">{g.mine || ""}</td>
                      <td className="num">{g.club_pct == null ? "…" : g.club_pct >= 1 ? `${g.club_pct.toFixed(0)}%` : `${g.club_pct.toFixed(1)}%`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {gaps && gaps.club_missing > 0 && <p className="small muted">Club stats are still being fetched for {gaps.club_missing} of
              your positions; "…" marks moves waiting for them.</p>}
          </div>
          </> },
          { key: "games", label: "Recent games", badge: games.filter((x) => !x.exit.noted && x.exit.rep_path).length || null, content: <>
          <div className="card">
            <h3>Where your recent games left your lines</h3>
            <p className="small muted">The plan: after each game, review only until the position became unfamiliar and add one
              useful note.</p>
            <table className="table compact">
              <tbody>
                {games.map((g) => (
                  <tr key={g.id}>
                    <td className="small date">{shortDate(g.date)}</td>
                    <td className="small">{g.opponent} <span className="muted">({g.my_color})</span></td>
                    <td className="small">{EXIT_TEXT[g.exit.kind]?.(g) ?? g.exit.kind}</td>
                    <td>{g.exit.noted ? <span className="badge good">✓ noted</span>
                      : g.exit.rep_path ? <button className="link small" onClick={() => noteFromGame(g)}>Add a note</button> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </> },
        ]}
      />
      </>}
    </div>
  );
}

function fenAt(path: string[]): string {
  const c = new Chess();
  for (const u of path) {
    try { c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }); } catch { break; }
  }
  return c.fen();
}

function sanAt(tree: import("../../lib/lines").LineTree, p: string[]): string {
  const n = nodeAt(tree, p) as LineNode | null;
  return n?.san ?? "?";
}
