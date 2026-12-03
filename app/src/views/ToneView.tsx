// The tone playing now: its chain as cards in signal order, from input to output,
// that you can tweak, rearrange and add to, live. Tweaks only ever happen on the scratch slot: the first change to a stored
// patch copies it there, and the stored patch stays as it is until it's saved over.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, effectInfo } from "../api";
import type { ChainEffect, EffectInfo, Tone, TweakChange } from "../api";
import { ABSwitch } from "../components/ABSwitch";
import { EffectBrowser } from "../components/EffectBrowser";
import { HistoryPanel } from "../components/HistoryPanel";
import { Icon } from "../components/Icon";
import { Knob } from "../components/Knob";
import { EFFECT_PANEL_ID, EffectPanel, RackUnit } from "../components/RackUnit";
import { usePedal } from "../pedal";
import { SaveDialog } from "./SaveDialog";
import "../styles/tone.css";

const MAX_VOLUME = 120;
const NEW_TONE: Tone = { name: "NEW TONE", volume: 100, dsp_percent: 0, chain: [] };

type Panel = { kind: "add" } | { kind: "swap"; index: number } | { kind: "history" } | null;

export function ToneView() {
  const pedal = usePedal();
  const { live, status, onScratch, act, setLive, refreshLive, history, copyOf, setCopyOf, model, num } = pedal;
  const infos = useEffectInfos(live);
  const copyFirst = useCopyFirst();
  const { draft, queue } = useTweaks(setLive, refreshLive, pedal.say, copyFirst);
  const [saving, setSaving] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [drag, setDrag] = useState<{ from: number; over: number | null } | null>(null);
  const [opened, setOpened] = useState<number | null>(0); // the unit whose knobs are out

  const canUndo = onScratch && history.position > 0;
  const canRedo = onScratch && history.position < history.entries.length - 1;
  useShortcuts({
    undo: () => canUndo && act(() => api.undo()),
    redo: () => canRedo && act(() => api.redo()),
  });

  if (!status || status.connection !== "connected" || !live) return <NoTone />;

  const tone = withDraft(live, draft);
  // The G3Xn counts chain positions (a big effect takes 2); the B1X FOUR counts effects.
  const byEffect = model.chain.rule === "effects";
  const MAX_POSITIONS = model.chain.max;
  const positionsOf = (fx: ChainEffect) => (byEffect ? 1 : infos[fx.effect]?.positions ?? 1);
  const used = tone.chain.reduce((n, fx) => n + positionsOf(fx), 0);
  const slot = status.current_slot!;

  /** Send the whole tone with a new chain; the pedal reloads the scratch slot (about 0.1 s). */
  const setChain = (chain: ChainEffect[], done: string) => {
    if (!onScratch) setCopyOf({ slot, name: tone.name });
    return act(() => api.audition({ tone: { ...tone, chain: chain.map(plainEffect) } }), (view) => {
      setLive(view);
      return done;
    });
  };
  const pick = (effect: string) => {
    const chain = [...tone.chain];
    const added: ChainEffect = { effect, on: true, knobs: {} };
    if (panel?.kind === "swap") {
      const [old] = chain.splice(panel.index, 1, { ...added, on: tone.chain[panel.index].on });
      setChain(chain, `Swapped ${old.effect} for ${effect}`);
    } else {
      setChain([...chain, added], `Added ${effect}`);
    }
    setPanel(null);
  };
  const swapping = panel?.kind === "swap" ? tone.chain[panel.index] : null;
  const freedPositions = swapping ? positionsOf(swapping) : 0;
  const freedDsp = swapping ? infos[swapping.effect]?.dsp_percent ?? 0 : 0;

  /** Move an effect, and keep its knobs open when it was the one picked. */
  const move = (from: number, to: number) => {
    if (from === to) return;
    const chain = [...tone.chain];
    const [fx] = chain.splice(from, 1);
    chain.splice(to, 0, fx);
    const order = tone.chain.map((_, j) => j);
    order.splice(to, 0, ...order.splice(from, 1));
    setChain(chain, `Moved ${fx.effect}`).then((r) => r && opened !== null && setOpened(order.indexOf(opened)));
  };
  const remove = (i: number) => {
    const fx = tone.chain[i];
    setChain(tone.chain.filter((_, j) => j !== i), `Removed ${fx.effect}`).then(
      (r) => r && opened !== null && setOpened(opened === i ? null : opened > i ? opened - 1 : opened),
    );
  };
  const picked = opened !== null ? tone.chain[opened] : undefined;
  const free = Math.max(0, MAX_POSITIONS - used);
  const near = (value: number, max: number) => (value > max ? " over" : value / max > 0.9 ? " near" : "");

  return (
    <section className="tn page" aria-labelledby="tone-title">
      <h1 className="visually-hidden" id="tone-title">Tone</h1>
      <section className="card tn-patch" aria-label="Patch">
        <div className="tn-patch-name">
          <label htmlFor="tone-name" className="label">Patch name</label>
          <div className="tn-row">
            <NameField key={`${slot}-${live.name}`} name={tone.name} onCommit={(name) => queue("name", { name })} />
            {onScratch ? (
              <span className="pill accent"><span className="dot accent" aria-hidden="true" />Trying out</span>
            ) : (
              <span className="pill"><span className="dot ok" aria-hidden="true" />As stored</span>
            )}
          </div>
          <p className="mini tn-state">
            {!onScratch
              ? `Slot ${num(slot)} · as stored`
              : copyOf
                ? `Copy of ${copyOf.name} on slot ${num(slot)} · slot ${num(copyOf.slot)} is untouched`
                : `Trying out · slot ${num(slot)}`}
          </p>
        </div>
        <div className="tn-vsep" aria-hidden="true" />
        <div className="tn-patch-level">
          <Knob
            label="Patch volume"
            value={tone.volume}
            max={MAX_VOLUME}
            text={String(tone.volume)}
            suffix={`/ ${MAX_VOLUME}`}
            hint="Patch volume"
            onChange={(v) => queue("volume", { volume: v })}
          />
          <div className="tn-meters">
            <Meter label="DSP" value={tone.dsp_percent} max={100} text={`${Math.round(tone.dsp_percent)}%`} tone={near(tone.dsp_percent, 100)} />
            <Meter label={byEffect ? "Effects" : "Positions"} value={used} max={MAX_POSITIONS} text={`${used} of ${MAX_POSITIONS}`} tone={near(used, MAX_POSITIONS)} />
          </div>
        </div>
        {onScratch && (
          <>
            <div className="tn-vsep" aria-hidden="true" />
            <div className="tn-patch-save">
              {copyOf && (
                <button
                  type="button"
                  className="button primary"
                  onClick={() =>
                    // One click: the daemon keeps a copy of the old patch in a file first.
                    act(() => api.save(copyOf.slot, tone.name, true), (r) => `Saved over slot ${num(r.slot)}. The old ${copyOf.name} is kept in a file`)
                      .then((r) => r && setCopyOf(null))
                  }
                >
                  Save to slot {num(copyOf.slot)}
                </button>
              )}
              <button type="button" className={`button${copyOf ? "" : " primary"}`} onClick={() => setSaving(true)}>
                Keep it in a slot…
              </button>
            </div>
          </>
        )}
      </section>

      <div className="tn-tools" role="toolbar" aria-label="Tone tools">
        <button type="button" className="icon-button" disabled={!canUndo} onClick={() => act(() => api.undo())} aria-label="Undo" title="Undo (Ctrl+Z)">
          <Glyph d="M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3" />
        </button>
        <button type="button" className="icon-button" disabled={!canRedo} onClick={() => act(() => api.redo())} aria-label="Redo" title="Redo (Ctrl+Shift+Z)">
          <Glyph d="M15 14l5-5-5-5M20 9H10a6 6 0 0 0 0 12h3" />
        </button>
        <button
          type="button"
          className="button"
          aria-pressed={panel?.kind === "history"}
          onClick={() => setPanel(panel?.kind === "history" ? null : { kind: "history" })}
        >
          <Glyph d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2" />
          History
          {history.entries.length > 0 && <span className="mono faint">{history.entries.length}</span>}
        </button>
        {onScratch && (
          <>
            <span className="tn-tools-sep" aria-hidden="true" />
            <ABSwitch tone={tone} />
          </>
        )}
        <span className="spacer" />
        <button
          type="button"
          className="button"
          onClick={() => {
            setCopyOf(null);
            act(() => api.audition({ tone: NEW_TONE }), () => "Started a new tone on the scratch slot");
          }}
        >
          <Icon name="plus" size={14} />
          New tone
        </button>
      </div>

      <section className="tn-chain-wrap" aria-label="Effect chain, input to output">
        <div className="tn-rail" aria-hidden="true">
          <span className="label">In</span>
          <span className="tn-rail-line" />
          <span className="mini tn-rail-hint">Drag a card to move it in the chain</span>
          <span className="tn-rail-line" />
          <span className="label">Out</span>
        </div>
        <ol className="tn-chain" role="list" aria-label="Effect chain, in signal order">
          {tone.chain.map((fx, i) => (
            <li
              className={`tn-slot${infos[fx.effect]?.positions === 2 && !byEffect ? " double" : ""}${drag?.over === i && drag.from !== i ? " drop-here" : ""}${drag?.from === i ? " dragging" : ""}`}
              key={`${i}-${fx.effect}`}
              draggable
              onDragStart={(e) => {
                e.dataTransfer.effectAllowed = "move";
                setDrag({ from: i, over: null });
              }}
              onDragOver={(e) => {
                if (!drag) return;
                e.preventDefault();
                if (drag.over !== i) setDrag({ ...drag, over: i });
              }}
              onDrop={(e) => {
                e.preventDefault();
                if (drag) move(drag.from, i);
                setDrag(null);
              }}
              onDragEnd={() => setDrag(null)}
            >
              <RackUnit
                fx={fx}
                info={infos[fx.effect]}
                open={opened === i}
                onOpen={() => {
                  setOpened(opened === i ? null : i);
                  // On a phone the knobs sit below the chain: bring them into view.
                  if (opened !== i) requestAnimationFrame(() => document.getElementById(EFFECT_PANEL_ID)?.scrollIntoView({ block: "nearest" }));
                }}
                onToggle={(on) => queue(`on:${i + 1}`, { change: { effect: i + 1, on } })}
              />
            </li>
          ))}
          {/* One add button on the first free position. The others are plain boxes. */}
          {Array.from({ length: free }, (_, i) =>
            i === 0 ? (
              <li className="tn-slot tn-free" key="add">
                <button type="button" className="tn-add" onClick={() => setPanel({ kind: "add" })}>
                  <Icon name="plus" size={16} />
                  {tone.chain.length ? "Add an effect" : "Add the first effect"}
                </button>
              </li>
            ) : (
              <li className="tn-slot tn-free tn-blank" key={`blank-${i}`} aria-hidden="true">
                <span className="tn-blank-box" />
              </li>
            ),
          )}
        </ol>
        {free > 0 && <p className="visually-hidden">{free === 1 ? "1 free position" : `${free} free positions`}</p>}
      </section>

      {picked && opened !== null && (
        <EffectPanel
          key={`${opened}-${picked.effect}`}
          fx={picked}
          info={infos[picked.effect]}
          index={opened}
          count={tone.chain.length}
          onClose={() => setOpened(null)}
          onKnob={(knob, value) => queue(`k:${opened + 1}:${knob}`, { change: { effect: opened + 1, knob, value } })}
          actions={{
            onMoveUp: opened > 0 ? () => move(opened, opened - 1) : undefined,
            onMoveDown: opened < tone.chain.length - 1 ? () => move(opened, opened + 1) : undefined,
            onSwap: () => setPanel({ kind: "swap", index: opened }),
            onRemove: () => remove(opened),
          }}
        />
      )}

      {saving && <SaveDialog tone={tone} onClose={() => setSaving(false)} />}
      {(panel?.kind === "add" || panel?.kind === "swap") && (
        <EffectBrowser
          title={swapping ? `Swap ${swapping.effect} for…` : "Add an effect"}
          chain={model.chain}
          freePositions={MAX_POSITIONS - used + freedPositions}
          freeDsp={100 - tone.dsp_percent + freedDsp}
          onPick={pick}
          onClose={() => setPanel(null)}
        />
      )}
      {panel?.kind === "history" && <HistoryPanel onClose={() => setPanel(null)} />}
    </section>
  );
}

/** A 24 px line icon that the shared icon set does not have. */
function Glyph({ d }: { d: string }) {
  return (
    <svg className="icon" width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function NoTone() {
  const { status, linked, model } = usePedal();
  let text = "Reading the pedal…";
  if (!linked) text = "Start the g3xn daemon to see your pedal here.";
  else if (status?.connection === "disconnected") text = status.problem || `No pedal yet. Plug the ${model.name} in over USB; it connects by itself.`;
  else if (status?.connection === "released") text = "The pedal is free for other programs. Take it back from the bar above.";
  return (
    <section className="tn page" aria-labelledby="tone-title">
      <h1 className="visually-hidden" id="tone-title">Tone</h1>
      <div className="empty-state tn-none">
        <p>{text}</p>
      </div>
    </section>
  );
}

function NameField({ name, onCommit }: { name: string; onCommit: (name: string) => void }) {
  const [value, setValue] = useState(name);
  const commit = () => {
    const next = value.trim();
    if (next && next !== name) onCommit(next);
    else setValue(name);
  };
  return (
    <input
      id="tone-name"
      className="tn-name"
      value={value}
      maxLength={10}
      aria-label="Patch name (up to 10 characters)"
      spellCheck={false}
      onChange={(e) => setValue(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
    />
  );
}

function Meter({ label, value, max, text, tone }: { label: string; value: number; max: number; text: string; tone: string }) {
  const full = max ? value / max : 0;
  return (
    <div className={`tn-meter${tone}`}>
      <span className="tn-meter-label">{label}</span>
      <span className="tn-meter-bar" aria-hidden="true">
        <span style={{ width: `${Math.min(full, 1) * 100}%` }} />
      </span>
      <span className="tn-meter-text">{text}</span>
    </div>
  );
}

/** Ctrl+Z / Ctrl+Shift+Z (or Ctrl+Y), except while typing in a field. */
function useShortcuts(keys: { undo: () => void; redo: () => void }) {
  const ref = useRef(keys);
  ref.current = keys;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || (e.target as HTMLElement).closest("input, textarea")) return;
      const k = e.key.toLowerCase();
      if (k === "z" && !e.shiftKey) ref.current.undo();
      else if ((k === "z" && e.shiftKey) || k === "y") ref.current.redo();
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/** Effect details (knob ranges, defaults, display rules) for every effect in the chain. */
function useEffectInfos(tone: Tone | null) {
  const [infos, setInfos] = useState<Record<string, EffectInfo>>({});
  useEffect(() => {
    for (const fx of tone?.chain ?? []) {
      if (infos[fx.effect]) continue;
      effectInfo(fx.effect).then((info) => setInfos((s) => ({ ...s, [fx.effect]: info })), () => {});
    }
  }, [tone, infos]);
  return infos;
}

type Pending = { change?: TweakChange; volume?: number; name?: string };

/**
 * Before the first tweak to a stored patch, copy it to the scratch slot (once, however
 * many tweaks are waiting). Returns null when the scratch slot is already playing.
 */
function useCopyFirst() {
  const { status, onScratch, setLive, setCopyOf, live, say, num } = usePedal();
  const copying = useRef<Promise<void> | null>(null);
  const now = useRef({ status, onScratch, live });
  now.current = { status, onScratch, live };
  useEffect(() => {
    if (onScratch) copying.current = null;
  }, [onScratch]);
  return useCallback(() => {
    const { status, onScratch, live } = now.current;
    if (onScratch || !status?.current_slot) return null;
    if (!copying.current) {
      const slot = status.current_slot;
      const name = live?.name ?? status.current_name ?? `slot ${num(slot)}`;
      copying.current = api.audition({ slot }).then((view) => {
        setLive(view);
        setCopyOf({ slot, name });
        say(`Tweaking a copy of ${name} on slot ${status.scratch_slot ? num(status.scratch_slot) : "?"}. Slot ${num(slot)} is untouched.`);
      });
      copying.current.catch(() => (copying.current = null));
    }
    return copying.current;
  }, [setLive, setCopyOf, say]);
}

/**
 * Sends tweaks one request at a time, always with the newest values. While a knob
 * is moving, its value is shown straight away (the draft) until the pedal confirms it.
 */
function useTweaks(
  setLive: (t: Tone) => void,
  refreshLive: () => void,
  say: (t: string, e?: boolean) => void,
  before: () => Promise<void> | null,
) {
  const [draft, setDraft] = useState<Record<string, number | boolean | string>>({});
  const pending = useRef(new Map<string, Pending>());
  const busy = useRef(false);

  const flush = useCallback(async () => {
    if (busy.current || pending.current.size === 0) return;
    const batch = [...pending.current.values()];
    pending.current.clear();
    busy.current = true;
    try {
      await before();
      const volume = batch.findLast((p) => p.volume !== undefined)?.volume;
      const name = batch.findLast((p) => p.name !== undefined)?.name;
      setLive(await api.tweak({ changes: batch.flatMap((p) => (p.change ? [p.change] : [])), volume, name }));
    } catch (err) {
      say(err instanceof Error ? err.message : String(err), true);
      pending.current.clear();
      refreshLive();
    } finally {
      busy.current = false;
      if (pending.current.size) flush();
      else setDraft({});
    }
  }, [setLive, refreshLive, say, before]);

  /** Several changes that belong together (a macro) go out in one request. */
  const queueMany = useCallback(
    (items: readonly (readonly [string, Pending])[]) => {
      const shown: Record<string, number | boolean | string> = {};
      for (const [key, p] of items) {
        pending.current.set(key, p);
        const v = p.change?.value ?? p.change?.on ?? p.volume ?? p.name;
        if (v !== undefined) shown[key] = v;
      }
      setDraft((d) => ({ ...d, ...shown }));
      flush();
    },
    [flush],
  );
  const queue = useCallback((key: string, p: Pending) => queueMany([[key, p]]), [queueMany]);
  return { draft, queue, queueMany };
}

function withDraft(tone: Tone, draft: Record<string, number | boolean | string>): Tone {
  if (Object.keys(draft).length === 0) return tone;
  return {
    ...tone,
    name: typeof draft.name === "string" ? draft.name : tone.name,
    volume: typeof draft.volume === "number" ? draft.volume : tone.volume,
    chain: tone.chain.map((fx, i) => {
      const knobs = { ...fx.knobs };
      for (const k of Object.keys(knobs)) {
        const v = draft[`k:${i + 1}:${k}`];
        if (typeof v === "number") knobs[k] = v;
      }
      const on = draft[`on:${i + 1}`];
      return { ...fx, knobs, on: typeof on === "boolean" ? on : fx.on };
    }),
  };
}

/** Tone JSON for one effect, without the screen text. */
export function plainEffect(fx: ChainEffect): ChainEffect {
  return { effect: fx.effect, on: fx.on, knobs: fx.knobs };
}
