// One effect in the chain, drawn as a card: its group, its name, an on/off switch and its first
// knobs. Pick a card and EffectPanel shows every knob of that effect as a slider. An effect that
// takes two of the pedal's seven positions is a wide card.
import type { ChainEffect, EffectInfo, Param } from "../api";
import { shownText } from "../api";
import { Icon } from "./Icon";
import { Knob } from "./Knob";

export interface ChainActions {
  onMoveUp?: () => void; // undefined = already first
  onMoveDown?: () => void;
  onSwap: () => void;
  onRemove: () => void;
}

interface Props {
  fx: ChainEffect;
  info?: EffectInfo;
  open: boolean;
  onOpen: () => void;
  /** Used by EffectPanel. The card itself only reads them out. */
  onKnob?: (knob: string, value: number) => void;
  onToggle: (on: boolean) => void;
  /** Used by EffectPanel. */
  actions?: ChainActions;
}

const READOUT_KNOBS = 4;
/** The id of the panel that shows the picked effect's knobs. */
export const EFFECT_PANEL_ID = "tn-fx-panel";

interface KnobRow {
  name: string;
  param?: Param;
  raw: number;
  text: string;
}

function knobRows(fx: ChainEffect, info?: EffectInfo): KnobRow[] {
  return Object.keys(fx.knobs).map((name) => {
    const param = info?.params.find((p) => p.name === name);
    const raw = fx.knobs[name];
    const text = param?.shown_as ? shownText(param, raw) : fx.shown?.[name] ?? String(raw);
    return { name, param, raw, text };
  });
}

/** Six dots: the card can be dragged. */
function Grip() {
  return (
    <svg className="tn-grip" width="13" height="13" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function RackUnit({ fx, info, open, onOpen, onToggle }: Props) {
  const knobs = knobRows(fx, info);
  const group = info?.group.toLowerCase() ?? "effect";

  return (
    <article
      className={`tn-fx${info?.positions === 2 ? " double" : ""}${fx.on ? "" : " off"}${open ? " open" : ""}`}
      data-group={info?.group ?? "UNKNOWN"}
      aria-label={`${fx.effect}, ${fx.on ? "on" : "off"}`}
    >
      <div className="tn-fx-head">
        <Grip />
        <span className="tn-group-dot" aria-hidden="true" />
        <span className="tn-fx-group">{group}</span>
        <span className="spacer" />
        <button
          type="button"
          className="tn-switch"
          role="switch"
          aria-checked={fx.on}
          aria-label={fx.effect}
          onClick={() => onToggle(!fx.on)}
          title={fx.on ? `Turn ${fx.effect} off` : `Turn ${fx.effect} on`}
        >
          <span aria-hidden="true" />
        </button>
      </div>
      <button
        type="button"
        className="tn-fx-name"
        aria-expanded={open}
        aria-controls={open ? EFFECT_PANEL_ID : undefined}
        onClick={onOpen}
        title={open ? "Close its knobs" : "Show its knobs"}
      >
        {fx.effect}
      </button>
      <div className="tn-kv" aria-hidden="true">
        {knobs.slice(0, READOUT_KNOBS).map((k) => (
          <span key={k.name}>
            <span className="tn-kv-name">{k.name}</span> <b>{k.text}</b>
          </span>
        ))}
      </div>
    </article>
  );
}

interface PanelProps {
  fx: ChainEffect;
  info?: EffectInfo;
  index: number; // where it sits in the chain, from 0
  count: number; // effects in the chain
  onKnob: (knob: string, value: number) => void;
  actions: ChainActions;
  onClose: () => void;
}

/** Every knob of the picked effect, and the buttons that move, swap or remove it. */
export function EffectPanel({ fx, info, index, count, onKnob, actions, onClose }: PanelProps) {
  const knobs = knobRows(fx, info);
  const group = info?.group.toLowerCase() ?? "effect";
  return (
    <section className="card tn-panel" id={EFFECT_PANEL_ID} data-group={info?.group ?? "UNKNOWN"} aria-label={`${fx.effect} knobs`}>
      <div className="card-head tn-panel-head">
        <span className="tn-group-dot" aria-hidden="true" />
        <h2 className="tn-panel-title">{fx.effect}</h2>
        <span className="mini">
          <span className="tn-cap">{group}</span> · {index + 1} of {count} in the chain{fx.on ? "" : " · off"}
        </span>
        <span className="spacer" />
        <div className="tn-panel-tools">
          <button type="button" className="button sm" onClick={actions.onMoveUp} disabled={!actions.onMoveUp} aria-label={`Move ${fx.effect} earlier`} title="Earlier in the chain">
            <Icon name="up" size={13} /> Earlier
          </button>
          <button type="button" className="button sm" onClick={actions.onMoveDown} disabled={!actions.onMoveDown} aria-label={`Move ${fx.effect} later`} title="Later in the chain">
            Later <Icon name="down" size={13} />
          </button>
          <button type="button" className="button sm" onClick={actions.onSwap} aria-label={`Swap ${fx.effect} for another effect`} title="Swap for another effect">
            <Icon name="swap" size={13} /> Swap
          </button>
          <button type="button" className="button sm quiet" onClick={actions.onRemove} aria-label={`Remove ${fx.effect}`} title="Remove">
            Remove
          </button>
          <button type="button" className="icon-button sm bare" onClick={onClose} aria-label={`Close the knobs of ${fx.effect}`} title="Close its knobs">
            <Icon name="close" size={14} />
          </button>
        </div>
      </div>
      {knobs.length === 0 ? (
        <p className="tn-panel-note">This effect has no knobs.</p>
      ) : (
        <div className="tn-knobs">
          {knobs.map((k) => (
            <Knob
              key={k.name}
              label={k.name}
              value={k.raw}
              max={k.param?.max ?? 100}
              text={k.text}
              defaultValue={k.param?.default}
              hint={k.param?.explanation}
              disabled={!k.param}
              onChange={(v) => onKnob(k.name, v)}
            />
          ))}
        </div>
      )}
    </section>
  );
}
