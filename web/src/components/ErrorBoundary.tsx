import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = { children: ReactNode; resetKey: string };
type State = { error: Error | null };

/** A page that crashes shows what happened and a way back, instead of a blank screen. The error goes to the server
 *  (logs/client-errors.log) so it can be looked at later. Going to another page clears it. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    fetch("/api/client-error", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: String(error?.message ?? error).slice(0, 2000),
        stack: error?.stack?.slice(0, 8000) ?? null,
        component: info.componentStack?.slice(0, 8000) ?? null,
        url: window.location.hash.slice(0, 500) || "/",
      }),
    }).catch(() => {});
  }

  componentDidUpdate(prev: Props) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    // after the app is rebuilt, an open tab asks for page files that no longer exist: a reload fixes it
    const stale = /dynamically imported module|Importing a module script failed|Loading chunk/i.test(error.message);
    return (
      <section className="page">
        <div className="card empty-state" role="alert">
          <h2>{stale ? "The app was updated" : "Something went wrong on this page"}</h2>
          <p>{stale ? "Reload to get the new version." : "Your work up to the last answer is saved. Try the page again, or reload the app."}</p>
          <div className="row">
            {!stale && <button className="primary" onClick={() => this.setState({ error: null })}>Try again</button>}
            <button className={stale ? "primary" : ""} onClick={() => window.location.reload()}>Reload</button>
            <a href="#/today">Back to Today</a>
          </div>
          {!stale && (
            <details className="small muted">
              <summary>Details (saved for fixing)</summary>
              <pre style={{ whiteSpace: "pre-wrap" }}>{error.message}</pre>
            </details>
          )}
        </div>
      </section>
    );
  }
}
