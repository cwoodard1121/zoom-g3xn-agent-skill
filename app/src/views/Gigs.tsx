// Gigs: setlists of songs, each with a patch, loaded onto a run of slots in order
// so the pedal's own footswitches step through the set.
import { Fragment, useEffect, useId, useRef, useState } from "react";
import { api } from "../api";
import type { Gig, GigEntry, PlanStep } from "../api";
import { GitHubGigs } from "../components/GitHubGigs";
import { Icon } from "../components/Icon";
import { TUNINGS } from "../tuning";
import { fillLyrics, lyricsMessage } from "../lyrics";
import { usePedal } from "../pedal";
import "../styles/gigs.css";

const BLANK: Gig = { name: "New gig", start_slot: 100, patches: [] };
// Strat five-way, then Les Paul three-way; anything else can be typed.
const PICKUPS = ["Neck", "Neck + middle", "Middle", "Middle + bridge", "Bridge", "Rhythm", "Both", "Treble"];
// BPM, Key, Tuning, Guitar and Pickup hide behind the Columns button, so the set reads at a glance.
const EXTRA_COLUMNS = 5;
const COLUMNS_KEY = "g3xn.gigColumns";

/** A 24 px line glyph for this page (Icon.tsx has no grip, arrow or cloud). */
function Glyph({ d, className = "" }: { d: string; className?: string }) {
  return (
    <svg className={`gl-ico ${className}`} viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
const PLUS = "M12 5v14M5 12h14";
const CHECK = "M5 12l4 4 10-10";
const SCREEN = "M3 5.5A1.5 1.5 0 0 1 4.5 4h15A1.5 1.5 0 0 1 21 5.5v10a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 15.5zM8 21h8M12 17v4";
const DOWNLOAD = "M12 5v11M7 11l5 5 5-5M5 20h14";
const GRIP = "M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01";

export function Gigs({ onStage }: { onStage: () => void }) {
  const { gigs, names, act, model, num } = usePedal();
  const [openId, setOpenId] = useState<string | null>(null);
  const [draft, setDraft] = useState<Gig | null>(null);

  useEffect(() => {
    if (!openId) return;
    api.gig(openId).then(setDraft, () => setDraft(null));
  }, [openId]);

  const create = async (gig: Gig) => {
    const saved = await act(() => api.saveGig(gig));
    if (saved?.id) {
      setOpenId(saved.id);
      setDraft(saved);
    }
  };

  return (
    <section className="page gl" aria-labelledby="gigs-title">
      <header className="page-header">
        <div>
          <h1 id="gigs-title" className="page-title">Gigs</h1>
          <p className="page-sub">Setlists that load onto the pedal in order, one song to a slot.</p>
        </div>
        <div className="page-actions">
          <button className="button" onClick={() => create({ ...BLANK, start_slot: firstEmpty(names, model.scratch_slot) })}>
            <Glyph d={PLUS} />
            New gig
          </button>
        </div>
      </header>

      <div className="gl-layout">
        <div className="gl-side">
          <section className="card gl-list-card" aria-label="Your gigs">
            {gigs.list.length ? (
              <ul className="gl-list">
                {gigs.list.map((g) => (
                  <li key={g.id}>
                    <button className="gl-gig" aria-current={g.id === openId ? "true" : undefined} onClick={() => setOpenId(g.id)}>
                      <span className="gl-gig-top">
                        <span className="gl-gig-name">{g.name}</span>
                        {g.id === gigs.active && (
                          <span className="pill ok gl-pill">
                            <span className="dot ok" aria-hidden="true" />
                            On the pedal
                          </span>
                        )}
                      </span>
                      <span className="mini">
                        {g.songs} song{g.songs === 1 ? "" : "s"} · from slot <span className="mono">{num(g.start_slot)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="gl-none mini">No gigs yet.</p>
            )}
          </section>
          <ImportFromSlots onImport={create} />
          <GitHubGigs />
        </div>

        {draft ? (
          <GigEditor
            key={draft.id}
            gig={draft}
            active={draft.id === gigs.active}
            onSaved={setDraft}
            onDeleted={() => { setOpenId(null); setDraft(null); }}
            onStage={onStage}
          />
        ) : (
          <div className="empty-state gl-empty">
            <p>
              {gigs.list.length ? "Pick a gig to edit it, or start a new one." : "No gigs yet. Start one, or make one from a run of slots already on the pedal."}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

function ImportFromSlots({ onImport }: { onImport: (g: Gig) => void }) {
  const { act, model, num } = usePedal();
  const offset = model.screen_offset;       // the fields take the numbers the pedal's screen shows
  const id = useId();
  const [first, setFirst] = useState(1);
  const [last, setLast] = useState(10);
  return (
    <section className="card gl-card" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} className="h2">From slots on the pedal</h2>
      <form
        className="gl-from"
        onSubmit={async (e) => {
          e.preventDefault();
          const gig = await act(() => api.exportGig(first, last, `Slots ${num(first)}-${num(last)}`));
          // Keep the tones but not their slot numbers, so the set can be loaded anywhere.
          if (gig) onImport({ ...gig, start_slot: first, patches: gig.patches.map(({ slot: _slot, ...entry }) => entry) });
        }}
      >
        <div className="gl-field">
          <label htmlFor={`${id}-first`}>Slots</label>
          <input id={`${id}-first`} type="number" min={1 + offset} max={model.patches + offset} value={first + offset} onChange={(e) => setFirst(Number(e.target.value) - offset)} />
        </div>
        <span className="gl-to mini" aria-hidden="true">to</span>
        <div className="gl-field">
          <label htmlFor={`${id}-last`} className="sr-only">Last slot</label>
          <input id={`${id}-last`} type="number" min={1 + offset} max={model.patches + offset} value={last + offset} onChange={(e) => setLast(Number(e.target.value) - offset)} />
        </div>
        <button className="button" type="submit">Make gig</button>
      </form>
    </section>
  );
}

interface EditorProps {
  gig: Gig;
  active: boolean;
  onSaved: (g: Gig) => void;
  onDeleted: () => void;
  onStage: () => void;
}

function GigEditor({ gig, active, onSaved, onDeleted, onStage }: EditorProps) {
  const { names, live, act, say, guitars, model, num, gigs } = usePedal();
  const offset = model.screen_offset;
  const id = useId();
  const [g, setG] = useState<Gig>(gig);
  const [dirty, setDirty] = useState(false);
  const [plan, setPlan] = useState<PlanStep[] | null>(null);
  const [wide, setWide] = useState(() => {
    try {
      return localStorage.getItem(COLUMNS_KEY) === "all";
    } catch {
      return false;
    }
  });
  const showColumns = (all: boolean) => {
    setWide(all);
    try {
      localStorage.setItem(COLUMNS_KEY, all ? "all" : "few");
    } catch {
      // storage blocked: until the page closes
    }
  };
  // Dragging a song by its grip: where it came from, and the row it is over.
  const [drag, setDrag] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const table = useRef<HTMLTableElement>(null);

  const update = (next: Gig) => {
    setG(next);
    setDirty(true);
    setPlan(null);
  };
  const setEntry = (i: number, entry: GigEntry) => update({ ...g, patches: g.patches.map((e, j) => (j === i ? entry : e)) });
  const [words, setWords] = useState<number | null>(null);    // the song whose lyrics are open
  const [finding, setFinding] = useState(false);

  // Look up the words for the songs that have none (or just one), on LRCLIB, and keep them.
  const findLyrics = async (only?: number) => {
    setFinding(true);
    const r = await act(() => fillLyrics(g, only));
    setFinding(false);
    if (!r) return;
    if (r.changed) {
      setG(r.gig);
      await save(true, r.gig);
    }
    say(lyricsMessage(r.found, r.missing), !r.found && r.missing.length > 0);
  };
  const moveEntry = (i: number, d: number) => {
    const patches = [...g.patches];
    const [e] = patches.splice(i, 1);
    patches.splice(i + d, 0, e);
    update({ ...g, patches });
  };
  // The grip moves its song with the arrow keys too, and keeps the focus on it.
  const moveByKey = (i: number, d: number) => {
    const to = i + d;
    if (to < 0 || to >= g.patches.length) return;
    moveEntry(i, d);
    requestAnimationFrame(() => table.current?.querySelector<HTMLButtonElement>(`[data-grip="${to}"]`)?.focus());
  };
  const save = async (quiet = false, gig: Gig = g) => {
    const saved = await act(() => api.saveGig(gig), () => (quiet ? undefined : `Saved ${gig.name}`));
    if (saved) {
      setDirty(false);
      onSaved(saved);
    }
    return saved;
  };
  // One click: save the gig if it changed, then load it. The daemon backs up every slot first,
  // and the table shows where each song went.
  const load = async () => {
    if (dirty && !(await save(true))) return;
    const r = await act(() => api.loadGig(g.id!), (r) => `Loaded ${r.written.length} songs. Every slot was backed up first.`);
    if (r) setPlan(r.written);
  };
  const slotOptions = Object.entries(names).filter(([, n]) => n !== "Empty");

  // The slot each song goes to, as the daemon plans it: its own slot, else the one after the last.
  const slots: number[] = [];
  g.patches.reduce((next, e) => {
    const at = e.slot ?? next;
    slots.push(at);
    return at + 1;
  }, g.start_slot);
  // What the pedal holds comes from the gigs list, which the daemon sends again after every load.
  const loaded = gigs.list.find((x) => x.id === g.id)?.loaded ?? g.loaded;
  const onPedal = loaded?.slots ?? [];
  const since = loaded ? new Date(loaded.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null;
  const range = onPedal.length
    ? ` in slots ${num(Math.min(...onPedal.map((s) => s.slot)))} to ${num(Math.max(...onPedal.map((s) => s.slot)))}`
    : "";
  const columns = 7 + (wide ? EXTRA_COLUMNS : 0);

  return (
    <div className="gl-main">
      <section className="card gl-editor" aria-label={g.name || "Gig"}>
        <div className="gl-head">
          <div className="gl-field gl-name-field">
            <label htmlFor={`${id}-name`}>Gig name</label>
            <input id={`${id}-name`} className="gl-name" value={g.name} onChange={(e) => update({ ...g, name: e.target.value })} />
          </div>
          <div className="gl-field">
            <label htmlFor={`${id}-first`}>First slot</label>
            <input id={`${id}-first`} className="gl-first" type="number" min={1 + offset} max={model.patches - 1 + offset} value={g.start_slot + offset} onChange={(e) => update({ ...g, start_slot: Number(e.target.value) - offset })} />
          </div>
          <span className="spacer" />
          <div className="gl-head-actions">
            <button className={`button${dirty ? "" : " quiet"}`} onClick={() => save()} disabled={!dirty}>
              {!dirty && <Glyph d={CHECK} />}
              {dirty ? "Save" : "Saved"}
            </button>
            {active && (
              <button className="button" onClick={onStage}>
                <Glyph d={SCREEN} />
                Stage view
              </button>
            )}
            <button className="button primary" onClick={load} disabled={g.patches.length === 0 || g.patches.some((e) => !e.tone && e.from_slot === undefined)}>
              <Glyph d={DOWNLOAD} />
              Load to pedal
            </button>
          </div>
        </div>

        <div className="gl-status">
          <span className={`dot${active ? " ok" : ""}`} aria-hidden="true" />
          <span>
            {active ? `On the pedal${since ? ` since ${since}` : ""}${range}.` : "Not on the pedal."}
          </span>
          {dirty && <span className="pill warn gl-pill">Not saved</span>}
          <span className="spacer" />
          {g.patches.length > 0 && (
            <button className="button sm quiet" onClick={() => showColumns(!wide)} aria-expanded={wide}>
              {wide ? `Hide ${EXTRA_COLUMNS} columns` : `Columns · ${EXTRA_COLUMNS} hidden`}
            </button>
          )}
        </div>

        {g.patches.length > 0 ? (
          <div className="table-wrap gl-table-wrap">
            <table className="table gl-table" ref={table}>
              <thead>
                <tr>
                  <th className="gl-c-grip"><span className="sr-only">Move</span></th>
                  <th className="r gl-c-n">#</th>
                  <th className="gl-c-song">Song</th>
                  <th className="r gl-c-slot">Slot</th>
                  <th className="gl-c-patch">Patch</th>
                  {wide && (
                    <>
                      <th>BPM</th>
                      <th>Key</th>
                      <th>Tuning</th>
                      <th>Guitar</th>
                      <th>Pickup</th>
                    </>
                  )}
                  <th className="gl-c-notes">Notes</th>
                  <th className="gl-c-tools"><span className="sr-only">Lyrics, order and remove</span></th>
                </tr>
              </thead>
              <tbody>
                {g.patches.map((entry, i) => (
                  <Fragment key={i}>
                    <tr
                      className={`${drag === i ? "gl-dragging" : ""}${over === i && drag !== null && drag !== i ? (drag < i ? " gl-drop-after" : " gl-drop-before") : ""}`}
                      onDragOver={(e) => {
                        if (drag === null) return;
                        e.preventDefault();
                        e.dataTransfer.dropEffect = "move";
                        if (over !== i) setOver(i);
                      }}
                      onDrop={(e) => {
                        e.preventDefault();
                        if (drag !== null && drag !== i) moveEntry(drag, i - drag);
                        setDrag(null);
                        setOver(null);
                      }}
                    >
                      <td className="gl-c-grip">
                        <button
                          type="button"
                          className="gl-grip"
                          data-grip={i}
                          draggable
                          aria-label={`Move song ${i + 1}${entry.song ? `, ${entry.song}` : ""}`}
                          title="Drag to move it. The arrow keys move it too."
                          onDragStart={(e) => {
                            setDrag(i);
                            e.dataTransfer.effectAllowed = "move";
                            e.dataTransfer.setData("text/plain", String(i));
                            const row = e.currentTarget.closest("tr");
                            if (row) e.dataTransfer.setDragImage(row, 16, 16);
                          }}
                          onDragEnd={() => {
                            setDrag(null);
                            setOver(null);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "ArrowUp" || e.key === "ArrowDown") {
                              e.preventDefault();
                              moveByKey(i, e.key === "ArrowUp" ? -1 : 1);
                            }
                          }}
                        >
                          <Glyph d={GRIP} className="gl-ico-grip" />
                        </button>
                      </td>
                      <td className="r num faint gl-c-n">{i + 1}</td>
                      <td className="gl-c-song">
                        <input
                          className="gl-song"
                          placeholder="Song"
                          aria-label={`Song ${i + 1}`}
                          value={entry.song}
                          onChange={(e) => setEntry(i, { ...entry, song: e.target.value })}
                        />
                        {entry.artist && <span className="gl-artist ell">{entry.artist}</span>}
                      </td>
                      <td className="r num gl-c-slot">{num(slots[i])}</td>
                      <td className="gl-c-patch">
                        <select
                          className="gl-pick"
                          aria-label={`Patch for song ${i + 1}`}
                          value={entry.tone ? "tone" : String(entry.from_slot ?? "")}
                          onChange={(e) => {
                            const v = e.target.value;
                            if (v === "live" && live) setEntry(i, { ...entry, tone: stripTone(live), from_slot: undefined });
                            else if (v !== "tone") setEntry(i, { ...entry, tone: undefined, from_slot: Number(v) });
                          }}
                        >
                          {entry.tone && <option value="tone">Tone: {entry.tone.name}</option>}
                          {!entry.tone && entry.from_slot === undefined && <option value="">Pick a patch…</option>}
                          {live && <option value="live">The tone playing now ({live.name})</option>}
                          {slotOptions.map(([n, name]) => (
                            <option key={n} value={n}>Slot {num(Number(n))} · {name}</option>
                          ))}
                        </select>
                      </td>
                      {wide && (
                        <>
                          <td>
                            <input
                              className="gl-small mono"
                              placeholder="BPM"
                              aria-label={`Tempo for song ${i + 1}`}
                              inputMode="numeric"
                              value={entry.tempo ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, tempo: e.target.value ? Number(e.target.value) || undefined : undefined })}
                            />
                          </td>
                          <td>
                            <input
                              className="gl-small"
                              placeholder="Key"
                              aria-label={`Key for song ${i + 1}`}
                              value={entry.key ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, key: e.target.value || undefined })}
                            />
                          </td>
                          <td>
                            <input
                              className="gl-tuning"
                              placeholder="Tuning"
                              aria-label={`Tuning for song ${i + 1}`}
                              title="Empty is standard. A name from the list, or six notes low to high: D A D G B E"
                              list="tunings"
                              value={entry.tuning ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, tuning: e.target.value || undefined })}
                            />
                          </td>
                          <td>
                            <input
                              className="gl-guitar"
                              placeholder={(entry.from_slot !== undefined && guitars.slots[entry.from_slot]) || "Guitar"}
                              aria-label={`Guitar for song ${i + 1}`}
                              title="Which guitar the song is played on. Empty uses its patch's guitar (the grey name)"
                              list="guitars"
                              maxLength={40}
                              value={entry.guitar ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, guitar: e.target.value || undefined })}
                            />
                          </td>
                          <td>
                            <input
                              className="gl-pickup"
                              placeholder="Pickup"
                              aria-label={`Pickup for song ${i + 1}`}
                              list="pickups"
                              value={entry.pickup ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, pickup: e.target.value || undefined })}
                            />
                          </td>
                        </>
                      )}
                      <td className="gl-c-notes">
                        <input
                          className="gl-notes"
                          placeholder="Notes for the stage view"
                          aria-label={`Notes for song ${i + 1}`}
                          value={entry.notes ?? ""}
                          onChange={(e) => setEntry(i, { ...entry, notes: e.target.value || undefined })}
                        />
                      </td>
                      <td className="gl-c-tools">
                        <span className="gl-tools">
                          <button
                            className={`icon-button sm bare gl-words${entry.lyrics ? " has" : ""}`}
                            onClick={() => setWords(words === i ? null : i)}
                            aria-expanded={words === i}
                            aria-label={`Aa, lyrics for song ${i + 1}`}
                            title={entry.lyrics ? "Lyrics and cues" : "No lyrics yet"}
                          >
                            Aa
                          </button>
                          <button className="icon-button sm bare" onClick={() => moveEntry(i, -1)} disabled={i === 0} aria-label={`Move song ${i + 1} up`}><Icon name="up" /></button>
                          <button className="icon-button sm bare" onClick={() => moveEntry(i, 1)} disabled={i === g.patches.length - 1} aria-label={`Move song ${i + 1} down`}><Icon name="down" /></button>
                          <button className="icon-button sm bare gl-remove" onClick={() => update({ ...g, patches: g.patches.filter((_, j) => j !== i) })} aria-label={`Remove song ${i + 1}`}><Icon name="close" /></button>
                        </span>
                      </td>
                    </tr>
                    {words === i && (
                      <tr className="gl-lyrics-row">
                        <td colSpan={columns}>
                          <div className="gl-lyrics">
                            <div className="gl-lyrics-head">
                              <input
                                placeholder="Artist (helps find the right words)"
                                aria-label={`Artist for song ${i + 1}`}
                                value={entry.artist ?? ""}
                                onChange={(e) => setEntry(i, { ...entry, artist: e.target.value || undefined })}
                              />
                              <button className="button" disabled={finding || !entry.song.trim()} onClick={() => findLyrics(i)}>
                                {finding ? "Looking…" : entry.lyrics ? "Find them again" : "Find lyrics"}
                              </button>
                            </div>
                            <textarea
                              className="gl-cues"
                              aria-label={`Cues for ${entry.song || `song ${i + 1}`}`}
                              placeholder={"Cues: effects to switch as the song goes, a line each:\n1:05 Octave on\n2:30 Delay off"}
                              rows={3}
                              value={entry.cues ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, cues: e.target.value || undefined })}
                            />
                            <textarea
                              aria-label={`Lyrics for ${entry.song || `song ${i + 1}`}`}
                              placeholder="Paste or type the words. They scroll under the song on the stage view."
                              rows={10}
                              value={entry.lyrics ?? ""}
                              onChange={(e) => setEntry(i, { ...entry, lyrics: e.target.value || undefined })}
                            />
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="gl-no-songs muted">No songs yet. Add a song to start the set.</p>
        )}
        <datalist id="pickups">
          {PICKUPS.map((p) => <option key={p} value={p} />)}
        </datalist>
        <datalist id="tunings">
          {TUNINGS.map((t) => <option key={t.name} value={t.name} label={t.about === t.name ? undefined : t.about} />)}
        </datalist>

        <div className="card-foot gl-foot">
          <button
            className="button sm"
            onClick={() => update({ ...g, patches: [...g.patches, { song: "", tone: live ? stripTone(live) : undefined }] })}
          >
            <Glyph d={PLUS} />
            Add a song
          </button>
          <button className="button sm" disabled={finding || g.patches.every((e) => (e.lyrics && e.duration !== undefined) || !e.song.trim())} onClick={() => findLyrics()}>
            {finding ? "Finding lyrics…" : "Find lyrics for every song"}
          </button>
          <span className="spacer" />
          <button
            className="button sm quiet gl-delete"
            onClick={async () => {
              // No question first: the daemon keeps deleted gigs in a "deleted" folder.
              if (await act(() => api.deleteGig(g.id!), () => `Deleted ${g.name}. The patches on the pedal stay as they are.`)) onDeleted();
            }}
          >
            Delete gig
          </button>
        </div>
      </section>

      {plan && (
        <section className="card gl-plan" aria-labelledby={`${id}-plan`}>
          <div className="card-head">
            <h2 id={`${id}-plan`} className="h2">Where it went</h2>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th className="r">#</th><th>Song</th><th className="r">Slot</th><th>Replaces</th></tr>
              </thead>
              <tbody>
                {plan.map((s) => (
                  <tr key={s.order} className={s.overwrites_real_patch ? "gl-overwrites" : ""}>
                    <td className="r num faint">{s.order}</td>
                    <td>{s.song}</td>
                    <td className="r num">{num(s.slot)}</td>
                    <td>{s.replaces === "Empty" ? "empty slot" : s.replaces_own ? `${s.replaces} (this gig's own)` : s.replaces}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="card-foot gl-plan-note">Every slot was backed up first: Patches › Backups puts one back.</p>
        </section>
      )}
    </div>
  );
}

/** The first Empty slot, where a new gig starts unless you pick another. */
function firstEmpty(names: Record<number, string>, scratch: number): number {
  const n = Object.entries(names).find(([slot, name]) => name === "Empty" && Number(slot) !== scratch);
  return n ? Number(n[0]) : Math.min(BLANK.start_slot, Math.max(1, Object.keys(names).length - 1));
}

function stripTone(t: { name: string; volume: number; dsp_percent: number; chain: { effect: string; on: boolean; knobs: Record<string, number> }[] }) {
  return { name: t.name, volume: t.volume, dsp_percent: t.dsp_percent, chain: t.chain.map((f) => ({ effect: f.effect, on: f.on, knobs: f.knobs })) };
}
