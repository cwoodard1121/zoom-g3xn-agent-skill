// A pedal knob, drawn as a flat slider with its value. Drag left or right (Shift = fine),
// use the arrow keys, or scroll while it has focus. Double-click puts it back to the effect's default.
// A tap does not jump: the value moves only as far as you drag, so a touch never sends a big change.
import { useRef } from "react";
import type { KeyboardEvent, PointerEvent, ReactNode, WheelEvent } from "react";

interface Props {
  label: string;
  value: number;
  max: number;
  text: string; // what the pedal's screen shows for this value
  defaultValue?: number;
  hint?: string;
  disabled?: boolean;
  onChange: (value: number) => void;
  onGrab?: (held: boolean) => void; // pointer pressed / released
  suffix?: ReactNode; // shown after the value, such as "/ 120"
}

export function Knob({ label, value, max, text, defaultValue, hint, disabled, onChange, onGrab, suffix }: Props) {
  const drag = useRef<{ x: number; start: number; width: number } | null>(null);
  const clamp = (v: number) => Math.max(0, Math.min(max, Math.round(v)));
  const set = (v: number) => {
    const next = clamp(v);
    if (next !== value) onChange(next);
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (disabled) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    e.currentTarget.focus();
    drag.current = { x: e.clientX, start: value, width: Math.max(e.currentTarget.clientWidth, 60) };
    onGrab?.(true);
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    const scale = (e.shiftKey ? 0.2 : 1) * Math.max(max, 1) / drag.current.width;
    set(drag.current.start + (e.clientX - drag.current.x) * scale);
  };
  const onPointerUp = () => {
    if (drag.current) onGrab?.(false);
    drag.current = null;
  };
  // Only while focused: a page full of sliders would change under a scrolling mouse.
  const onWheel = (e: WheelEvent<HTMLDivElement>) => {
    if (disabled || document.activeElement !== e.currentTarget) return;
    set(value + (e.deltaY < 0 ? 1 : -1) * Math.max(1, Math.round(max / 100)));
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    const big = Math.max(1, Math.round(max / 10));
    const moves: Record<string, number> = {
      ArrowUp: value + 1, ArrowRight: value + 1, ArrowDown: value - 1, ArrowLeft: value - 1,
      PageUp: value + big, PageDown: value - big, Home: 0, End: max,
    };
    if (e.key in moves) {
      e.preventDefault();
      set(moves[e.key]);
    }
  };

  const part = max ? Math.max(0, Math.min(1, value / max)) * 100 : 0;
  return (
    <div className={`tn-knob${disabled ? " is-disabled" : ""}`} title={hint}>
      <span className="tn-knob-label" aria-hidden="true">{label}</span>
      <div
        className="tn-knob-track"
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={value}
        aria-valuetext={text}
        aria-disabled={disabled || undefined}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onWheel={onWheel}
        onKeyDown={onKeyDown}
        onDoubleClick={() => defaultValue !== undefined && !disabled && set(defaultValue)}
      >
        <span className="tn-knob-rail" aria-hidden="true">
          <span className="tn-knob-fill" style={{ width: `${part}%` }} />
        </span>
        <span className="tn-knob-thumb" aria-hidden="true" style={{ left: `${part}%` }} />
      </div>
      <span className="tn-knob-value" aria-hidden="true">
        {text}
        {suffix && <span className="tn-knob-suffix"> {suffix}</span>}
      </span>
    </div>
  );
}
