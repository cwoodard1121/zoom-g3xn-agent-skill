// Every slot on the pedal, in its banks (three on the G3Xn, for its three footswitches; ten on the B1X FOUR).
import { useEffect, useMemo, useState } from "react";
import { api, effectInfo } from "../api";
import type { Tone } from "../api";
import { Backups } from "../components/Backups";
import { GuitarField, GuitarTag } from "../components/Guitar";
import { Icon } from "../components/Icon";
import { usePedal } from "../pedal";
import "../styles/tone.css";

export function Library({ onTry }: { onTry: () => void }) {
  const { names, status, act, setCopyOf, guitars, setGuitar, model, num } = usePedal();
  const BANK_SIZE = model.bank_size;
  const [filter, setFilter] = useState("");
  const [picked, setPicked] = useState<number | null>(null);
  const [backups, setBackups] = useState(false);
  const slots = Object.keys(names).map(Number).sort((a, b) => a - b);
  const empty = slots.filter((n) => names[n] === "Empty").length;

  const banks = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const out: number[][] = [];
    for (let i = 0; i < slots.length; i += BANK_SIZE) {
      const bank = slots.slice(i, i + BANK_SIZE);
      if (!q || bank.some((n) => names[n].toLowerCase().includes(q) || String(num(n)) === q || guitars.slots[n]?.toLowerCase().includes(q))) out.push(bank);
    }
    return out;
  }, [slots, names, filter, guitars, BANK_SIZE, num]);

  if (slots.length === 0) {
    return (
      <section className="library page">
        <div className="empty-state">
          <p>{status?.doing ?? "Your patches show up here once the pedal is connected."}</p>
        </div>
      </section>
    );
  }

  return (
    <section className="library page" aria-labelledby="library-title">
      <header className="page-header">
        <div>
          <h1 id="library-title" className="page-title">Patches</h1>
          <p className="page-sub">
            <span className="num">{slots.length - empty}</span> patches · <span className="num">{empty}</span> empty slots
          </p>
        </div>
        <div className="page-actions">
          <input
            className="search tn-search"
            type="search"
            placeholder="Find a patch, slot or guitar"
            aria-label="Find a patch, slot or guitar"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <button type="button" className="button" aria-pressed={backups} onClick={() => { setBackups(!backups); setPicked(null); }}>
            Backups
          </button>
        </div>
      </header>
      <div className="library-body">
        <ol className="banks">
          {banks.map((bank) => (
            <li className="bank" key={bank[0]}>
              {bank.map((n) => (
                <button
                  key={n}
                  type="button"
                  className={[
                    "slot",
                    names[n] === "Empty" ? "is-empty" : "",
                    n === status?.current_slot ? "is-current" : "",
                    n === picked ? "is-picked" : "",
                  ].join(" ")}
                  onClick={() => { setPicked(n); setBackups(false); }}
                  aria-current={n === status?.current_slot ? "true" : undefined}
                >
                  <span className="slot-number">{num(n)}</span>
                  <span className="slot-name">{n === status?.scratch_slot && names[n] === "Empty" ? "scratch" : names[n]}</span>
                  {names[n] !== "Empty" && <GuitarTag name={guitars.slots[n]} />}
                  {n === status?.current_slot && (
                    <>
                      <span className="dot ok tn-now" aria-hidden="true" />
                      <span className="visually-hidden">playing now</span>
                    </>
                  )}
                </button>
              ))}
            </li>
          ))}
          {banks.length === 0 && <li className="tn-nomatch">Nothing matches “{filter}”.</li>}
        </ol>
        {backups && <Backups onClose={() => setBackups(false)} />}
        {picked !== null && (
          <PatchDetail
            key={picked}
            slot={picked}
            name={names[picked]}
            isCurrent={picked === status?.current_slot}
            onSelect={() => act(() => api.select(picked), (r) => `Switched the pedal to ${r.name}`)}
            onTry={async () => {
              const ok = await act(() => api.audition({ slot: picked }), () => `Copied ${names[picked]} to slot ${num(status?.scratch_slot ?? model.scratch_slot)} to tweak`);
              if (ok) {
                const scratch = status?.scratch_slot;
                if (scratch && (guitars.slots[picked] ?? "") !== (guitars.slots[scratch] ?? "")) setGuitar(scratch, guitars.slots[picked] ?? "");
                setCopyOf({ slot: picked, name: names[picked] });
                onTry();
              }
            }}
            onClose={() => setPicked(null)}
          />
        )}
      </div>
    </section>
  );
}

interface DetailProps {
  slot: number;
  name: string;
  isCurrent: boolean;
  onSelect: () => void;
  onTry: () => void;
  onClose: () => void;
}

function PatchDetail({ slot, name, isCurrent, onSelect, onTry, onClose }: DetailProps) {
  const { num } = usePedal();
  const [tone, setTone] = useState<Tone | null>(null);
  const [groups, setGroups] = useState<Record<string, string>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    if (name === "Empty") return;
    api.patch(slot).then(setTone, (e) => setError(e.message));
  }, [slot, name]);
  useEffect(() => {
    for (const fx of tone?.chain ?? []) {
      effectInfo(fx.effect).then((i) => setGroups((g) => ({ ...g, [fx.effect]: i.group })), () => {});
    }
  }, [tone]);

  return (
    <aside className="detail" aria-labelledby="detail-title">
      <button type="button" className="detail-close icon-button bare" onClick={onClose} aria-label="Close"><Icon name="close" size={16} /></button>
      <div className="detail-head">
        <span className="detail-slot vfd">{String(num(slot)).padStart(3, "0")}</span>
        <h2 id="detail-title" className="detail-name">{name}</h2>
      </div>
      {name === "Empty" ? (
        <p className="detail-note">An empty slot. Keep a tone here from the Tone view.</p>
      ) : error ? (
        <p className="detail-note error">{error}</p>
      ) : !tone ? (
        <p className="detail-note">Reading the patch…</p>
      ) : (
        <>
          <ol className="chips" aria-label="Effects, in signal order">
            {tone.chain.map((fx, i) => (
              <li key={i} className={`chip${fx.on ? "" : " bypassed"}`} data-group={groups[fx.effect] ?? "UNKNOWN"}>
                {fx.effect}
              </li>
            ))}
          </ol>
          <p className="detail-note">Volume {tone.volume} · DSP {Math.round(tone.dsp_percent)}%</p>
          <GuitarField slot={slot} className="detail-guitar" />
          <div className="detail-actions">
            <button type="button" className="button primary" onClick={onTry}>Tweak a copy</button>
            <button type="button" className="button" onClick={onSelect} disabled={isCurrent}>
              {isCurrent ? "Playing now" : "Switch the pedal to it"}
            </button>
          </div>
        </>
      )}
    </aside>
  );
}
