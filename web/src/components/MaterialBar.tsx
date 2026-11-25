// Material off the board: the pieces each side has captured (most valuable first) and who is ahead, by how much.
// Promotions count: a side with an extra queen is up a queen's worth, and the pawn that promoted is "missing".
const VALUE: Record<string, number> = { q: 9, r: 5, b: 3, n: 3, p: 1 };
const START: Record<string, number> = { q: 1, r: 2, b: 2, n: 2, p: 8 };
const ORDER = ["q", "r", "b", "n", "p"];
const GLYPH: Record<"white" | "black", Record<string, string>> = {
  white: { q: "♕", r: "♖", b: "♗", n: "♘", p: "♙" },
  black: { q: "♛", r: "♜", b: "♝", n: "♞", p: "♟" },
};

type Side = "white" | "black";

export function materialOf(fen: string) {
  const counts: Record<Side, Record<string, number>> = { white: { q: 0, r: 0, b: 0, n: 0, p: 0 }, black: { q: 0, r: 0, b: 0, n: 0, p: 0 } };
  for (const ch of fen.split(" ")[0]) {
    const lower = ch.toLowerCase();
    if (lower in VALUE) counts[ch === lower ? "black" : "white"][lower]++;
  }
  const points = (s: Side) => ORDER.reduce((a, k) => a + counts[s][k] * VALUE[k], 0);
  // what each side has taken: the other side's pieces missing from the start
  const taken = (s: Side) => {
    const other: Side = s === "white" ? "black" : "white";
    return ORDER.flatMap((k) => Array(Math.max(0, START[k] - counts[other][k])).fill(k) as string[]);
  };
  return { diff: points("white") - points("black"), takenBy: { white: taken("white"), black: taken("black") } };
}

export function MaterialBar({ fen, orientation }: { fen: string; orientation: Side }) {
  const { diff, takenBy } = materialOf(fen);
  const sides: Side[] = orientation === "white" ? ["white", "black"] : ["black", "white"];
  const lead = (s: Side) => (s === "white" ? diff : -diff);
  const words = diff === 0 ? "Material is level" : `${diff > 0 ? "White" : "Black"} is up ${Math.abs(diff)} point${Math.abs(diff) === 1 ? "" : "s"}`;
  return (
    <div className="material" aria-label={words} title={words}>
      {sides.map((s) => {
        const other: Side = s === "white" ? "black" : "white";
        return (
          <span key={s} className="mat-side">
            <span className={`mat-dot ${s}`} aria-hidden />
            <span className="mat-pieces" aria-hidden>
              {takenBy[s].length ? takenBy[s].map((k, i) => <span key={i} className={`mat-p p-${k}`}>{GLYPH[other][k]}</span>)
                : <span className="mat-none">–</span>}
            </span>
            {lead(s) > 0 && <strong className="mat-lead">+{lead(s)}</strong>}
          </span>
        );
      })}
    </div>
  );
}
