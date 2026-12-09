import { useEffect, useMemo, useState } from "react";
import { api, type RepertoireItem, type Side } from "../../api";
import { DrawingBar, EnginePanel, MoveAnnotation } from "../../components/Annotate";
import { BookPanel } from "../../components/BookPanel";
import { MoveTree } from "../../components/MoveTree";
import { MovesPanel, Workspace } from "../../components/Workspace";
import { moveLabel, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { isPrefix, nodeAt, START_FEN, type LineNode } from "../../lib/lines";
import { useDrawings } from "../../lib/useDrawings";
import { useLines } from "../../lib/useLines";
import { SuggestionPanel } from "./SuggestionPanel";
import { StudyNotesHere } from "./Studies";
import { RepertoireDrill } from "./RepertoireDrill";
import { moveArrows, MoveStatsTable, PositionHeader, RepHere, repMovesAt, useMoveRows, useOpeningNode } from "./MoveStats";
import { InlineLoading } from "../../components/Loading";

interface Props {
  color: Side;
  path: string[];
  onNavigate: (color: Side, path: string[]) => void;
}

export function Explorer({ color, path, onNavigate }: Props) {
  const [hoverUci, setHoverUci] = useState<string | null>(null);
  // clicking a row plays the move and replaces the table under the mouse, so no "mouse leave" ever fires:
  // forget the hovered move whenever the position changes, or its arrow stays on the new position
  useEffect(() => { setHoverUci(null); }, [color, path.join(",")]);
  // every line I explore is kept (one tree per colour); going back keeps the moves ahead until I try a new one
  const lines = useLines({ key: `openings-${color}`, startFen: START_FEN, navigate: (p) => onNavigate(color, p) });
  const pathKey = path.join(",");
  useEffect(() => { lines.goTo(path); }, [pathKey, color]);   // eslint-disable-line react-hooks/exhaustive-deps
  const drawings = useDrawings(lines.savedShapes, `${color}|${pathKey}`);
  const here = path.length ? (nodeAt(lines.tree, path) as LineNode | null) : null;

  const { node, error } = useOpeningNode(color, path);
  // my repertoire: which moves from here are in my lines (for the position the table shows)
  const [rep, setRep] = useState<RepertoireItem[]>([]);
  useEffect(() => { api.repertoire(color).then(setRep).catch(() => setRep([])); }, [color]);
  const repMoves = useMemo(() => repMovesAt(rep, node?.path ?? []), [rep, node]);
  const rows = useMoveRows(node, color, repMoves);
  // hovering a move in an engine line shows that line on the board; otherwise the table's arrows
  const [engArrows, setEngArrows] = useState<BoardArrow[]>([]);
  const [bookArrows, setBookArrows] = useState<BoardArrow[]>([]);
  const arrows = bookArrows.length ? bookArrows : engArrows.some((a) => a.kind === "hover") ? engArrows : moveArrows(node, rows, hoverUci);
  const [practising, setPractising] = useState(false);
  useEffect(() => { setPractising(false); }, [color]);
  const endsOnMine = path.length > 0 && (path.length % 2 === 1) === (color === "white");
  const go = (uci: string) => onNavigate(color, [...lines.path, uci]);

  if (practising) {
    return (
      <section className="practice-wrap">
        <RepertoireDrill color={color} practice={{ path, name: node?.opening?.name ?? null }} onExit={() => setPractising(false)} />
      </section>
    );
  }

  return (
    <Workspace
      nav={{ prev: lines.prev ? () => onNavigate(color, lines.prev!) : null, next: lines.next ? () => onNavigate(color, lines.next!) : null }}
      board={<PieceBoard id="explorer" fen={lines.fen} orientation={color} arrows={node && node.fen === lines.fen ? arrows : []} onMove={go}
        shapes={drawings.shapes} onShapesChange={drawings.setShapes} />}
      under={<DrawingBar d={drawings} onSave={lines.saveShapes} />}
      moves={
        <MovesPanel lines={lines} onNav={(p) => onNavigate(color, p)}
          onRemove={(p) => { lines.remove(p); if (isPrefix(p, path)) onNavigate(color, p.slice(0, -1)); }}
          head={
            <div className="seg compact" role="group" aria-label="Which side you play">
              {(["white", "black"] as Side[]).map((c) => (
                <button key={c} aria-pressed={color === c} onClick={() => onNavigate(c, [])}>I play {c}</button>
              ))}
            </div>
          }>
          <MoveTree tree={lines.tree} startFen={START_FEN} path={path} line={lines.line} marked={lines.marked}
            onSelect={(p) => onNavigate(color, p)} empty="Drag a piece or click a move in the table to start a line. Every line you try is kept." />
        </MovesPanel>
      }
      tools={[
        { key: "position", label: "This position", content: (
          <div className="pad">
            {error && <p className="callout">{error}</p>}
            {!node && !error && <InlineLoading label="Loading…" />}
            {node && (
              <>
            <PositionHeader node={node} color={color} />
            {path.length > 1 && (
              <div className="row">
                <button className="small-btn" disabled={!endsOnMine} onClick={() => setPractising(true)}
                  title={endsOnMine ? "Play your side of this line from memory (nothing is recorded)" : "Go one move further: the line should end on your move"}>
                  ▶ Practise this line
                </button>
              </div>
            )}
            <RepHere node={node} rows={rows} repMoves={repMoves} />
            {path.length > 0 && <StudyNotesHere fen={node.fen} />}

            <MoveStatsTable node={node} rows={rows} repMoves={repMoves} hoverUci={hoverUci} onHover={setHoverUci} onPlay={go} />

              </>
            )}
          </div>
        ) },
        { key: "engine", label: "Engine lines", content: (
          <div className="pad">
            {node ? <EnginePanel fen={node.fen} myColor={color} onPlay={(ucis) => onNavigate(color, [...path, ...ucis])} onArrows={setEngArrows} />
              : <InlineLoading label="Loading…" />}
            <p className="small muted">The engine's three best lines from here, each played on: hover a move to see the line on the
              board, click it to go there.</p>
          </div>
        ) },
        { key: "book", label: "Opening book", content: (
          <div className="pad">
            <BookPanel fen={lines.fen} color={color} path={lines.path} onPlay={go} onArrows={setBookArrows} />
          </div>
        ) },
        { key: "notes", label: "Notes", badge: here?.comment || here?.glyph ? "•" : null, content: (
          <div className="pad">
            {here ? (
              <MoveAnnotation label={moveLabel(path.length, here.san)} glyph={here.glyph} comment={here.comment}
                onGlyph={(g) => lines.annotate(path, { glyph: g })} onComment={(c) => lines.annotate(path, { comment: c })}
                placeholder="Comment on this move (saved with your lines)" />
            ) : <p className="muted small">Play or pick a move, then comment on it here. Comments are saved with your lines.</p>}
          </div>
        ) },
        ...(node?.my_turn ? [{ key: "suggest", label: "Suggestions", content: (
          <div className="pad">
            <SuggestionPanel color={color} path={path} title="Suggested moves here" limit={4} onExplore={(c, p) => onNavigate(c, p)} />
          </div>
        ) }] : []),
      ]}
    />
  );

}
