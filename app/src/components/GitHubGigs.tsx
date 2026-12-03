// Gigs on GitHub: send this computer's gigs to the user's own private repo, and get them on
// another computer or pedalboard. Signing in: the GitHub CLI's own login (the app starts it and
// shows its code), or a pasted token when the CLI isn't installed.
import { useCallback, useEffect, useId, useState } from "react";
import { api } from "../api";
import type { GitHubStatus, SyncResult } from "../api";
import { usePedal } from "../pedal";

function summary(r: SyncResult): string {
  const moved = r.action === "send" ? r.sent ?? [] : r.got ?? [];
  const parts = [
    moved.length ? `${r.action === "send" ? "Sent" : "Got"} ${moved.length} gig${moved.length === 1 ? "" : "s"}` : "",
    r.deleted.length ? `deleted ${r.deleted.length}` : "",
    r.unchanged ? `${r.unchanged} already the same` : "",
  ].filter(Boolean);
  return (parts.join(", ") || "Nothing to move") + ` (${r.repo})`;
}

export function GitHubGigs() {
  const { act } = usePedal();
  const id = useId();
  const [gh, setGh] = useState<GitHubStatus | null>(null);
  const [token, setToken] = useState("");
  const [pasting, setPasting] = useState(false); // the token box, when the GitHub CLI is there too
  const [busy, setBusy] = useState<"send" | "get" | "sign-in" | null>(null);

  const load = useCallback(() => api.github().then(setGh, () => setGh(null)), []);
  useEffect(() => {
    load();
  }, [load]);
  // While GitHub waits for the code to be typed in, look again every two seconds.
  useEffect(() => {
    if (!gh?.signing_in) return;
    const id = window.setInterval(load, 2000);
    return () => window.clearInterval(id);
  }, [gh?.signing_in, load]);

  if (!gh || !gh.available) return null;

  const move = async (what: "send" | "get") => {
    setBusy(what);
    const r = await act(() => (what === "send" ? api.githubSend() : api.githubGet()), summary);
    setBusy(null);
    if (r) load();
  };

  const signOut = () => act(() => api.githubSignOut()).then((s) => s && setGh({ ...s, available: true }));

  return (
    <section className="card gl-card gl-gh" aria-labelledby={`${id}-title`}>
      <div className="gl-gh-head">
        <svg className="gl-ico" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M7 18a5 5 0 0 1-.5-10 6 6 0 0 1 11.5 2 4 4 0 0 1-1 8z" />
        </svg>
        <h2 id={`${id}-title`} className="h2">Gigs on GitHub</h2>
      </div>
      {gh.signed_in ? (
        <>
          <div className="gl-gh-body">
            <span className="status-word">
              <span className="dot ok" aria-hidden="true" />
              Signed in as {gh.login}
            </span>
            <a className="gl-gh-repo mono" href={`https://github.com/${gh.repo}`} target="_blank" rel="noreferrer">{gh.repo}</a>
            {gh.last && <p className="mini gl-gh-note">Last: {summary(gh.last)}</p>}
          </div>
          <div className="card-foot gl-gh-foot">
            <button className="button sm" disabled={!!busy} onClick={() => move("send")}>
              <svg className="gl-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" /></svg>
              {busy === "send" ? "Sending…" : "Send my gigs"}
            </button>
            <button className="button sm" disabled={!!busy} onClick={() => move("get")}>
              <svg className="gl-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6" /></svg>
              {busy === "get" ? "Getting…" : "Get gigs"}
            </button>
            <span className="spacer" />
            {gh.via === "app" && (
              <button className="button sm quiet" onClick={signOut}>
                Sign out
              </button>
            )}
          </div>
        </>
      ) : gh.signing_in ? (
        <div className="gl-gh-body">
          <span className="status-word">
            <span className="dot busy" aria-hidden="true" />
            Waiting for GitHub
          </span>
          <p className="gl-gh-note">
            Type <b className="gl-gh-code">{gh.signing_in.code}</b> at{" "}
            <a href={gh.signing_in.url} target="_blank" rel="noreferrer">{gh.signing_in.url.replace("https://", "")}</a>
            , then say yes. Your browser opened it.
          </p>
        </div>
      ) : (
        <div className="gl-gh-body">
          <span className="status-word">
            <span className="dot" aria-hidden="true" />
            Not signed in
          </span>
          <p className="mini gl-gh-note">Keep your gigs in your own GitHub and get them on another computer.</p>
          {gh.can_sign_in ? (
            <button
              className="button primary"
              disabled={busy === "sign-in"}
              onClick={async () => {
                setBusy("sign-in");
                const started = await act(() => api.githubSignIn());
                setBusy(null);
                // show the code straight away, then let the status take over
                if (started) setGh((g) => g && { ...g, signing_in: started });
                load();
              }}
            >
              {busy === "sign-in" ? "Starting…" : "Sign in with GitHub"}
            </button>
          ) : null}
          {gh.can_sign_in && !pasting ? (
            <button className="link-button gl-gh-link" onClick={() => setPasting(true)}>Paste a token instead</button>
          ) : (
            <form
              className="gl-gh-token"
              onSubmit={async (e) => {
                e.preventDefault();
                const s = await act(() => api.githubToken(token.trim()), (s) => `Signed in as ${s.login}`);
                if (s) {
                  setGh({ ...s, available: true });
                  setToken("");
                }
              }}
            >
              <input
                type="password"
                placeholder="Paste a GitHub token"
                aria-label="GitHub token"
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
              <button className="button" type="submit" disabled={!token.trim()}>Sign in</button>
              <a className="gl-gh-note" href={gh.token_page} target="_blank" rel="noreferrer">Make a token (tick “repo”)</a>
              {!gh.can_sign_in && (
                <a className="gl-gh-note" href={gh.gh_page} target="_blank" rel="noreferrer">
                  Or install the GitHub CLI and sign in with it
                </a>
              )}
            </form>
          )}
          {gh.via === "app" && (
            // a pasted token GitHub no longer takes: forget it, so the CLI's login (or a new token) is used
            <button className="link-button gl-gh-link" onClick={signOut}>
              Forget the saved token
            </button>
          )}
          {gh.problem && <p className="gl-gh-note text-bad" role="alert">{gh.problem}</p>}
        </div>
      )}
    </section>
  );
}
