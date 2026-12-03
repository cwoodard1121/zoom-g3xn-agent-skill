import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent } from "react";
import { api } from "./api";
import type { PedalChoice } from "./api";
import { ClaudeStrip } from "./components/ClaudeStrip";
import { GuitarNames } from "./components/Guitar";
import { Icon } from "./components/Icon";
import type { IconName } from "./components/Icon";
import { PairGate, PhoneButton, onThisComputer } from "./components/Phone";
import { TalkSheet } from "./components/Talk";
import { PedalProvider, usePedal } from "./pedal";
import { Gigs } from "./views/Gigs";
import { LevelMatch } from "./views/LevelMatch";
import { Library } from "./views/Library";
import { Stage } from "./views/Stage";
import { ToneView } from "./views/ToneView";
import { Tuner } from "./views/Tuner";

const VIEWS = [
  { id: "tone", label: "Tone", icon: "tone" },
  { id: "library", label: "Patches", icon: "patches" },
  { id: "gigs", label: "Gigs", icon: "gigs" },
  { id: "stage", label: "Stage", icon: "stage" },
  { id: "tuner", label: "Tuner", icon: "tuner" },
  { id: "levels", label: "Levels", icon: "levels" },
] as const satisfies readonly { id: string; label: string; icon: IconName }[];
type View = (typeof VIEWS)[number]["id"];

/** The pages inside Levels, one per cable in the pedal input, and Record all. */
const LEVEL_PAGES = [
  { sub: "guitar", label: "Guitar in" },
  { sub: "aux", label: "Aux in" },
  { sub: "record-all", label: "Record all" },
] as const;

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
  const [view, sub, setView] = useHashView();
  const { lmInstalled } = usePedal();
  const views = VIEWS.filter((v) => v.id !== "levels" || lmInstalled);
  const [switcherOpen, setSwitcherOpen] = useState(false);

  // Ctrl K (Cmd K on a Mac) opens the page switcher from anywhere, a text box too.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      setSwitcherOpen((o) => !o);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className={`app-shell view-${view}`}>
      <CommandBar onSwitch={() => setSwitcherOpen(true)} />
      <nav className="sidebar" aria-label="Pages">
        {views.map((v) => (
          <SidebarLink key={v.id} view={v} current={view === v.id} levelsSub={v.id === "levels" && view === "levels" ? sub : null} />
        ))}
        <OnThePedal />
      </nav>
      <main className="main" id="main">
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
      <Switcher open={switcherOpen} onClose={() => setSwitcherOpen(false)} lmInstalled={lmInstalled} />
    </div>
  );
}

function SidebarLink({ view, current, levelsSub }: { view: (typeof VIEWS)[number]; current: boolean; levelsSub: string | null }) {
  return (
    <>
      <a href={`#${view.id}`} className="nav-link" aria-current={current && !levelsSub ? "page" : current ? "true" : undefined}>
        <Icon name={view.icon} />
        <span className="nav-label">{view.label}</span>
      </a>
      {levelsSub !== null &&
        LEVEL_PAGES.map((p) => (
          <a key={p.sub} href={`#levels/${p.sub}`} className="nav-link sub" aria-current={levelsSub === p.sub ? "page" : undefined}>
            <span className="nav-label">{p.label}</span>
          </a>
        ))}
    </>
  );
}

/** Under the page links: the gig on the pedal, its songs and slots, and when it was loaded. */
function OnThePedal() {
  const { gigs, num } = usePedal();
  const gig = gigs.active ? gigs.list.find((g) => g.id === gigs.active) : undefined;
  if (!gig) return null;
  const last = gig.start_slot + Math.max(gig.songs, 1) - 1;
  const at = gig.loaded ? new Date(gig.loaded.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null;
  return (
    <>
      <div className="navhead">On the pedal</div>
      <div className="sidecard">
        <span className="sidecard-name">{gig.name}</span>
        <span className="mini">
          {gig.songs === 1 ? "1 song" : `${gig.songs} songs`} · {gig.songs > 1 ? `slots ${num(gig.start_slot)} to ${num(last)}` : `slot ${num(gig.start_slot)}`}
        </span>
        {at && <span className="mini">Loaded {at}</span>}
      </div>
    </>
  );
}

/** The view and the page inside it: "#levels/aux" is ["levels", "aux"]. Both follow the hash. */
function useHashView(): [View, string, (v: View) => void] {
  const [hash, setHash] = useState(() => location.hash);
  useEffect(() => {
    const onHash = () => setHash(location.hash);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [id, sub = ""] = hash.slice(1).split("/");
  const view = (VIEWS.some((v) => v.id === id) ? id : "tone") as View;
  return [view, view === id ? sub : "", (v) => { location.hash = v; }];
}

/** The bar along the top: what the pedal is doing, always in view, so nothing happens to it unannounced. */
function CommandBar({ onSwitch }: { onSwitch: () => void }) {
  const { linked, status, act, model, num } = usePedal();
  const [switching, setSwitching] = useState<string | null>(null); // the pedal being switched to
  const [toolsOpen, setToolsOpen] = useState(false); // phone width: the tools row under the bar
  // When the pedal is let go, "Take it back" shows without a tap on the tools button.
  const released = status?.connection === "released";
  useEffect(() => {
    if (released) setToolsOpen(true);
  }, [released]);
  const bar = useRef<HTMLElement>(null);

  // The bar's height, so the sidebar and sticky panels sit just under it.
  useLayoutEffect(() => {
    const el = bar.current;
    if (!el) return;
    const root = document.documentElement.style;
    const ro = new ResizeObserver(() => root.setProperty("--cmdbar-h", el.offsetHeight + "px"));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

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
  const virtual = !!status?.pedal.virtual;
  const twoPedals = !!status?.modes && status.modes.length > 1;
  // At phone width the tools fold behind one button. It shows only when there is a tool to show.
  const hasTools = twoPedals || !!action || onThisComputer;

  return (
    <header ref={bar} className={`cmdbar${virtual ? " virtual" : ""}`}>
      <div className="brand">
        <span className={`pedal-light ${light}`} aria-hidden="true" />
        <span className="brand-mark" aria-hidden="true">G3XN</span>
      </div>
      <span className="pedal-text" role="status" title={text}>{text}</span>
      {virtual && <span className="badge warn status-badge">Virtual pedal</span>}
      <span className="spacer" />
      <button type="button" className="cmd" onClick={onSwitch} aria-haspopup="dialog" aria-keyshortcuts="Control+K">
        <Icon name="search" />
        <span className="cmd-text">Go to a page</span>
        <span className="kbd" aria-hidden="true">Ctrl K</span>
      </button>
      <span className="spacer" />
      {hasTools && (
        <button
          type="button"
          className="icon-button cmdbar-more"
          aria-label="Pedal and phone"
          aria-expanded={toolsOpen}
          aria-controls="cmdbar-tools"
          onClick={() => setToolsOpen((o) => !o)}
        >
          <Icon name="more" />
        </button>
      )}
      <div className={`cmdbar-tools${toolsOpen ? " open" : ""}`} id="cmdbar-tools">
        {twoPedals && status?.modes && (
          <span className="segmented pedal-switch" role="group" aria-label="Pedal">
            {status.modes.map((m) => (
              <button
                key={m.key}
                type="button"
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
          <button type="button" className="button" onClick={action.run}>
            {action.label}
          </button>
        )}
      </div>
    </header>
  );
}

type Destination = { key: string; label: string; href: string; icon: IconName; where?: string };

/** Ctrl K: a small list of the pages. Type to narrow it, arrows to move, Enter to go. */
function Switcher({ open, onClose, lmInstalled }: { open: boolean; onClose: () => void; lmInstalled: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);

  const all = useMemo<Destination[]>(() => {
    const list: Destination[] = VIEWS.filter((v) => v.id !== "levels" || lmInstalled).map((v) => ({
      key: v.id, label: v.label, href: `#${v.id}`, icon: v.icon,
    }));
    if (lmInstalled) {
      for (const p of LEVEL_PAGES) list.push({ key: `levels/${p.sub}`, label: p.label, href: `#levels/${p.sub}`, icon: "levels", where: "Levels" });
    }
    return list;
  }, [lmInstalled]);
  const q = query.trim().toLowerCase();
  const shown = q ? all.filter((d) => `${d.label} ${d.where ?? ""}`.toLowerCase().includes(q)) : all;
  const at = Math.min(active, Math.max(shown.length - 1, 0));

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) {
      setQuery("");
      setActive(0);
      d.showModal();
      input.current?.focus();
    } else if (!open && d.open) {
      d.close();
    }
  }, [open]);

  const go = (dest: Destination | undefined) => {
    if (!dest) return;
    onClose();
    location.hash = dest.href.slice(1);
  };

  // Keys stay inside the switcher, so the Stage page does not step the set behind it.
  const onKeyDown = (e: ReactKeyboardEvent) => {
    e.stopPropagation();
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      onClose();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (shown.length) setActive((at + (e.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length);
    } else if (e.key === "Enter" && e.target === input.current) {
      e.preventDefault();
      go(shown[at]);
    }
  };

  return (
    <dialog
      ref={dialog}
      className="switcher"
      aria-label="Go to a page"
      onClose={onClose}
      onKeyDown={onKeyDown}
      onClick={(e) => e.target === dialog.current && onClose()}
    >
      <div className="switcher-field">
        <Icon name="search" />
        <label htmlFor="switcher-input" className="visually-hidden">Go to a page</label>
        <input
          ref={input}
          id="switcher-input"
          type="text"
          role="combobox"
          aria-expanded="true"
          aria-controls="switcher-list"
          aria-activedescendant={shown[at] ? `switcher-${shown[at].key}` : undefined}
          autoComplete="off"
          placeholder="Go to a page"
          value={query}
          onChange={(e) => { setQuery(e.target.value); setActive(0); }}
        />
        <span className="kbd" aria-hidden="true">Esc</span>
      </div>
      {shown.length ? (
        <ul className="switcher-list" id="switcher-list" role="listbox" aria-label="Pages">
          {shown.map((d, i) => (
            <li key={d.key} role="none">
              <a
                id={`switcher-${d.key}`}
                href={d.href}
                role="option"
                tabIndex={-1}
                aria-selected={i === at}
                className={`switcher-item${i === at ? " active" : ""}`}
                onMouseMove={() => i !== at && setActive(i)}
                onClick={onClose}
              >
                <Icon name={d.icon} />
                <span>{d.label}</span>
                {d.where && <span className="switcher-where">{d.where}</span>}
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="switcher-none">No page has that name.</p>
      )}
      <div className="switcher-foot" aria-hidden="true">
        <span><span className="kbd">↑</span> <span className="kbd">↓</span> to move</span>
        <span><span className="kbd">Enter</span> to go</span>
      </div>
    </dialog>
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
