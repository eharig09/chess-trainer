// Loading states: a skeleton in the shape of the page (so nothing jumps when it arrives) and a small inline spinner.

/** Whole-page placeholder: a header, then either a board with a side panel or a few cards. */
export function PageLoading({ label = "Loading…", board = false }: { label?: string; board?: boolean }) {
  return (
    <section className="page" aria-busy="true">
      <div className="sk-head"><span className="sk sk-title" /><span className="sk sk-line w60" /></div>
      {board ? (
        <div className="sk-study">
          <span className="sk sk-board" />
          <div className="sk-side">
            <span className="sk sk-line w40" /><span className="sk sk-line" /><span className="sk sk-line w80" />
            <span className="sk sk-block" />
          </div>
        </div>
      ) : (
        <div className="sk-cards"><span className="sk sk-card" /><span className="sk sk-card" /><span className="sk sk-card" /></div>
      )}
      <p className="loading-line"><span className="spinner" aria-hidden />{label}</p>
    </section>
  );
}

/** A spinner and a short message, in place. */
export function InlineLoading({ label = "Loading…" }: { label?: string }) {
  return <p className="loading-line" role="status"><span className="spinner" aria-hidden />{label}</p>;
}
