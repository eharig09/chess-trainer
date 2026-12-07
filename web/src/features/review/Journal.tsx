import { useCallback, useEffect, useState } from "react";
import { api, type JournalEntry, type RepFix } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard } from "../../components/PieceBoard";
import { formatTc } from "../../filters";
import { useResultFlash } from "../../lib/feedback";
import { LastMove, useLastMoveReplay } from "../../components/LastMove";
import { InlineLoading, PageLoading } from "../../components/Loading";

type Result = Awaited<ReturnType<typeof api.journalAttempt>>;

export function Journal() {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.journal>> | null>(null);
  const [filter, setFilter] = useState<string | null>(null);
  const [mode, setMode] = useState<"list" | "cards">("list");
  const load = useCallback(() => api.journal().then(setData).catch(() => setData(null)), []);
  useEffect(() => {
    load();
  }, [load]);

  if (!data) return <PageLoading label="Loading journal…" />;
  const shown = data.entries.filter((e) => !filter || e.category === filter);
  const due = data.entries.filter((e) => e.is_due);
  const max = Math.max(1, ...Object.values(data.counts));

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>My Chess Errors</h1>
          <p className="muted">
            Your error journal, sorted into your plan's categories. Each entry is also a review card: the position comes
            back, and you find the right move this time.
          </p>
        </div>
        <div className="seg">
          <button aria-pressed={mode === "list"} onClick={() => setMode("list")}>Journal</button>
          <button aria-pressed={mode === "cards"} onClick={() => setMode("cards")}>Review cards ({due.length} due)</button>
        </div>
      </header>

      {mode === "cards" ? (
        <Cards entries={due.length ? due : data.entries} allDone={!due.length} onDone={load} />
      ) : (
        <>
          <div className="card">
            <h2>Patterns</h2>
            {data.entries.length === 0 ? (
              <EmptyJournal />
            ) : (
              <ul className="cat-bars">
                {data.categories.map((c) => (
                  <li key={c}>
                    <button className={`cat-row${filter === c ? " on" : ""}`} onClick={() => setFilter(filter === c ? null : c)}
                      aria-pressed={filter === c}>
                      <span className="cat-name">{c}</span>
                      <span className="cat-bar"><span style={{ width: `${(100 * (data.counts[c] ?? 0)) / max}%` }} /></span>
                      <span className="num">{data.counts[c] ?? 0}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="journal-grid">
            {shown.map((e) => <EntryCard key={e.id} e={e} onDelete={async () => { await api.deleteJournal(e.id); load(); }} />)}
          </div>
        </>
      )}
    </section>
  );
}

function EntryCard({ e, onDelete }: { e: JournalEntry; onDelete: () => void }) {
  const arrows = [
    ...(e.played_uci ? [{ from: e.played_uci.slice(0, 2), to: e.played_uci.slice(2, 4), kind: "bad" as const }] : []),
    ...(e.best_uci ? [{ from: e.best_uci.slice(0, 2), to: e.best_uci.slice(2, 4), kind: "good" as const }] : []),
  ];
  const n = Math.ceil(e.ply / 2);
  const lbl = (san: string | null) => (san ? `${n}${e.ply % 2 ? "." : "..."}${san}` : "–");
  return (
    <article className="leak">
      <PieceBoard id={`j-${e.id}`} fen={e.fen} orientation={e.color} arrows={arrows} showNotation={false} />
      <div className="leak-body">
        <p className="small"><span className="badge">{e.category}</span> {e.is_due && <span className="badge due">due</span>}</p>
        <p className="small muted">{e.date} vs {e.opponent} · {formatTc(e.time_control)} · {e.result}</p>
        <p>You played <strong className="bad-ink">✗ {lbl(e.played_san)}</strong>. Better: <strong className="good-ink">✓ {lbl(e.best_san)}</strong>
          {e.loss ? <span className="small muted"> (−{Math.round(e.loss)}%)</span> : null}</p>
        {e.lesson && <p className="hint">{e.lesson}</p>}
        {e.fix && <FixRow f={e.fix} />}
        <div className="row">
          <a className="small" href={`#/games/${e.game_id}`}>Open game</a>
          <button className="link small" onClick={onDelete}>Remove</button>
        </div>
      </div>
    </article>
  );
}

/** An opening mistake's fix in my repertoire: done, or a link to it. */
function FixRow({ f }: { f: RepFix }) {
  const chapter = f.chapter ? <> in <em>{f.chapter}</em></> : null;
  if (f.kind === "drill") {
    return (
      <p className="small fix-row">
        {f.fixed ? <span className="good-ink">✓ You've drilled your line since (you'd left it with {f.exit?.played}; yours: {f.exit?.expected?.join(" / ")})</span>
          : <>You'd left your lines with {f.exit?.played} (yours: {f.exit?.expected?.join(" / ")}) before this mistake.</>}{" "}
        {!f.fixed && f.line_id && <a href={`#/openings/repertoire?drill=${f.line_id}`}>Drill that line →</a>}
      </p>
    );
  }
  return (
    <p className="small fix-row">
      {f.fixed ? <span className="good-ink">✓ {f.best} is in your repertoire{chapter}</span>
        : <a href={`#/openings/repertoire?fix=${f.journal_id}&color=${f.color}`}>{f.kind === "replace" ? `Replace ${f.played} with ${f.best} in your lines` : `Add ${f.best} to your repertoire`}{chapter} →</a>}
      {f.fixed && !f.noted && <> · <a href={`#/openings/repertoire?fix=${f.journal_id}&color=${f.color}`}>add a note</a></>}
    </p>
  );
}

export function Cards({ entries, allDone, onDone }: { entries: JournalEntry[]; allDone: boolean; onDone: () => void }) {
  const [i, setI] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [mine, setMine] = useState<string | null>(null);        // the move I played on the card
  const [analysing, setAnalysing] = useState(false);
  const e = entries[i];
  const flashCls = useResultFlash(result ? result.correct : null);
  const lm = useLastMoveReplay(e?.fen ?? "", e?.prev_fen, e?.prev_uci);
  if (!e) return <p className="muted">No cards yet. Add mistakes to your journal from a game review.</p>;

  const play = async (uci: string) => {
    if (busy || result) return;
    setBusy(true);
    setMine(uci);
    try {
      setResult(await api.journalAttempt(e.id, uci));
    } finally {
      setBusy(false);
    }
  };
  const nextCard = () => {
    setResult(null); setMine(null); setAnalysing(false);
    if (i + 1 < entries.length) setI(i + 1);
    else onDone();
  };
  const arrows = result ? [
    ...(result.best_uci ? [{ from: result.best_uci.slice(0, 2), to: result.best_uci.slice(2, 4), kind: "good" as const }] : []),
  ] : [];

  const banner = result && (
    <div className={`banner ${result.correct ? "good" : "bad"}`}>
      <strong>{result.correct ? `✓ ${result.san}: good` : `✗ ${result.san} isn't it`}</strong>
      <span className="small">
        Engine's best: <strong>{result.best_san}</strong>. In the game you played {result.played_san}.
        {!result.correct && result.loss ? ` Your move lost about ${Math.round(result.loss)}% here.` : ""}
      </span>
      {result.lesson && <span className="small">Lesson: {result.lesson}</span>}
      <span className="small muted">Next review: {result.due}</span>
      <div className="row">
        <button className="primary" onClick={nextCard}>{i + 1 < entries.length ? "Next card" : "Done"}</button>
        {!analysing && <button onClick={() => setAnalysing(true)}>Analyse the lines</button>}
      </div>
    </div>
  );

  // after the move: the card's position on a free board, with the engine's best as the main line and my move and the
  // game's move as side lines; play on for either side, and open the engine lines when you want the computer
  if (analysing && result) {
    const sides = [...new Set([mine, e.played_uci].filter((u): u is string => !!u && u !== result.best_uci))];
    return (
      <AnalysisBoard key={e.id} id={`card-${e.id}`} startFen={e.fen} orientation={e.color}
        base={result.best_uci ? [result.best_uci] : []} extra={sides.map((u) => [u])}
        onClose={() => setAnalysing(false)} mainLabel="Card">
        {banner}
        <p className="small muted">Your move, the game's move and the engine's best are on the board as lines. Play on for
          either side to test them, then open <strong>Engine lines</strong> to bring the computer in.</p>
      </AnalysisBoard>
    );
  }

  return (
    <div className="study">
      <div className={`study-board ${flashCls}`}>
        <PieceBoard drawable id={`card-${e.id}`} fen={lm.boardFen} orientation={e.color} movableColor={e.color} askPromotion
          lastMove={lm.lastMove} arrows={lm.replaying ? [] : arrows} onMove={!result && !busy && !lm.replaying ? play : undefined} />
      </div>
      <aside className="study-side">
        <p className="small muted">{allDone ? "Nothing due. Practising all cards." : `Card ${i + 1} of ${entries.length} due`}</p>
        <h2>{e.color === "white" ? "White" : "Black"} to move</h2>
        {e.prev_san && <LastMove san={e.prev_san} who={`${e.opponent}`} onReplay={lm.replay} />}
        <p>From your game vs {e.opponent} ({e.date}). Run your thinking routine: what did the last move change? Checks,
          captures, threats? Then play your move.</p>
        <p className="small muted">Category: {e.category}</p>
        {busy && <InlineLoading label="Checking…" />}
        {banner}
      </aside>
    </div>
  );
}

/** Empty journal: point straight at the next serious game to review. */
function EmptyJournal() {
  const [next, setNext] = useState<{ id: string; opponent: string; date: string } | null>(null);
  useEffect(() => { api.planQueue().then((q) => setNext(q.unreviewed[0] ?? null)).catch(() => {}); }, []);
  return (
    <div className="empty-state">
      <p className="muted">No entries yet. Entries come from game reviews: after the engine check, add each real mistake
        here with its type and a one-line lesson.</p>
      {next ? <a className="button primary" href={`#/games/${next.id}`}>Review your game vs {next.opponent} →</a>
        : <a className="button" href="#/games">Pick a game to review →</a>}
    </div>
  );
}
