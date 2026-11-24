import { useEffect, useState } from "react";
import { api, type RepertoireItem, type Side } from "../../api";
import { formatLine } from "../../components/PieceBoard";

export function Repertoire({ onExplore }: { onExplore: (color: Side, path: string[]) => void }) {
  const [items, setItems] = useState<RepertoireItem[] | null>(null);
  const load = () => api.repertoire().then(setItems).catch(() => setItems([]));
  useEffect(() => {
    load();
  }, []);

  const remove = async (id: number) => {
    await api.deleteRepertoire(id);
    load();
  };

  if (!items) return <p className="muted">Loading…</p>;
  if (!items.length)
    return (
      <p className="muted">
        Nothing here yet. Use "Adopt these lines" on a suggestion in the Report tab. Adopted lines become your opening
        drills (coming in a later phase).
      </p>
    );

  return (
    <div>
      {(["white", "black"] as Side[]).map((color) => {
        const list = items.filter((i) => i.color === color);
        if (!list.length) return null;
        return (
          <section key={color}>
            <h2>As {color}</h2>
            <table className="table">
              <thead>
                <tr><th>Line</th><th>Name</th><th>Added</th><th /></tr>
              </thead>
              <tbody>
                {list.map((i) => (
                  <tr key={i.id}>
                    <td><code>{formatLine(i.san_line.split(" "))}</code></td>
                    <td className="small">{i.name ?? "–"}</td>
                    <td className="small muted">{i.created_at.slice(0, 10)}</td>
                    <td className="row">
                      <button className="link" onClick={() => onExplore(color, i.path.split(" "))}>Explore</button>
                      <button className="link" onClick={() => remove(i.id)}>Remove</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        );
      })}
    </div>
  );
}
