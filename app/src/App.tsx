import { useEffect, useState } from "react";
import { api } from "./api";
import type { PedalChoice } from "./api";
import { ClaudeStrip } from "./components/ClaudeStrip";
import { GuitarNames } from "./components/Guitar";
import { PairGate, PhoneButton } from "./components/Phone";
import { TalkSheet } from "./components/Talk";
import { PedalProvider, usePedal } from "./pedal";
import { Gigs } from "./views/Gigs";
import { LevelMatch } from "./views/LevelMatch";
import { Library } from "./views/Library";
import { Stage } from "./views/Stage";
import { ToneView } from "./views/ToneView";
import { Tuner } from "./views/Tuner";

const VIEWS = [
  { id: "tone", label: "Tone" },
  { id: "library", label: "Patches" },
  { id: "gigs", label: "Gigs" },
  { id: "stage", label: "Stage" },
  { id: "tuner", label: "Tuner" },
  { id: "levels", label: "Levels" },
] as const;
type View = (typeof VIEWS)[number]["id"];

export function App() {
  return (
    <PairGate>
      <PedalProvider>
        <Shell />
      </PedalProvider>
    </PairGate>
  );
}

function Shell() {
  const [view, setView] = useHashView();
  const { lmInstalled } = usePedal();
  return (
    <div className={`shell view-${view}`}>
      <StatusBar />
      <nav className="rail" aria-label="Views">
        {VIEWS.filter((v) => v.id !== "levels" || lmInstalled).map((v) => (
          <a key={v.id} href={`#${v.id}`} className="rail-link" aria-current={view === v.id ? "page" : undefined}>
            <span className="rail-led" aria-hidden="true" />
            {v.label}
          </a>
        ))}
      </nav>
      <main className="main">
        {view === "tone" && <ToneView />}
        {view === "library" && <Library onTry={() => setView("tone")} />}
        {view === "gigs" && <Gigs onStage={() => setView("stage")} />}
        {view === "stage" && <Stage />}
        {view === "tuner" && <Tuner />}
        {view === "levels" && <LevelMatch />}
      </main>
      {view !== "stage" && <ClaudeStrip />}
      <TalkSheet />
      <GuitarNames />
      <Toasts />
    </div>
  );
}

function useHashView(): [View, (v: View) => void] {
  const read = () => {
    // "#levels/record-all" is a page inside Levels: the view is the part before the slash.
    const id = location.hash.slice(1).split("/")[0];
    return (VIEWS.some((v) => v.id === id) ? id : "tone") as View;
  };
  const [view, setView] = useState<View>(read);
  useEffect(() => {
    const onHash = () => setView(read());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return [view, (v) => { location.hash = v; }];
}

/** What the pedal is doing, always in view, so nothing happens to it unannounced. */
function StatusBar() {
  const { linked, status, act, model, num } = usePedal();
  const [switching, setSwitching] = useState<string | null>(null); // the pedal being switched to
  let light = "off";
  let text = "Can't reach the g3xn daemon. Start it with g3xn-daemon.";
  let action: { label: string; run: () => void } | null = null;
  const pick = async (m: PedalChoice) => {
    setSwitching(m.name);
    // The page starts again on the other pedal when the daemon is back (see PedalProvider).
    if (!(await act(() => api.setMode(m.key)))) setSwitching(null);
  };

  if (switching) {
    light = "busy";
    text = `Switching to the ${switching}…`;
  } else if (linked && status) {
    if (status.connection === "connected" && status.doing) {
      light = "busy";
      text = status.doing[0].toUpperCase() + status.doing.slice(1) + "…";
    } else if (status.connection === "connected") {
      light = "ok";
      const which = status.pedal.virtual ? `Not your ${model.name}` : `${model.name} connected`;
      const slot = status.current_slot ? num(status.current_slot) : status.current_slot;
      text = `${which} · on slot ${slot}${status.current_name ? `, ${status.current_name}` : ""}`;
      action = { label: "Let go of the pedal", run: () => act(() => api.release(), () => "The pedal is free for ToneLib and other programs") };
    } else if (status.connection === "released") {
      text = "The pedal is free for other programs.";
      action = { label: "Take it back", run: () => act(() => api.connect()) };
    } else if (status.connection === "disconnected") {
      light = "error";
      text = status.problem || "No pedal found.";
    } else {
      light = "busy";
      text = "Connecting to the pedal…";
    }
  }

  return (
    <header className={`status${status?.pedal.virtual ? " virtual" : ""}`} role="status">
      <span className={`status-light ${light}`} aria-hidden="true" />
      <span className="wordmark" aria-hidden="true">G3XN</span>
      <span className="status-text vfd">{text}</span>
      {status?.pedal.virtual && <span className="status-badge">Virtual pedal</span>}
      {status?.modes && status.modes.length > 1 && (
        <span className="segmented pedal-switch" role="group" aria-label="Pedal">
          {status.modes.map((m) => (
            <button
              key={m.key}
              aria-pressed={m.key === model.key}
              title={m.name}
              disabled={!!switching}
              onClick={() => m.key !== model.key && pick(m)}
            >
              {m.kind === "bass" ? "Bass" : "Guitar"}
            </button>
          ))}
        </span>
      )}
      <PhoneButton />
      {action && (
        <button className="status-action" onClick={action.run}>
          {action.label}
        </button>
      )}
    </header>
  );
}

function Toasts() {
  const { toasts } = usePedal();
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => (
        <p key={t.id} className={`toast${t.error ? " error" : ""}`} role={t.error ? "alert" : undefined}>
          {t.text}
        </p>
      ))}
    </div>
  );
}
