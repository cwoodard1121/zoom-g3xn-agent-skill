// Level match: every song as loud as the UTB strum, one patch at a time. Two pages, one for each cable
// in the pedal input. Guitar in: record the DIs (one, or all in one go) and listen. Aux in: the loop,
// play through and the numbers, and the decision. Each page has the queue on the left and the open
// patch on the right. Record all is a third page of its own.
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type {
  Backup, LevelMatch as LmState, LmCalibration, LmCheck, LmClip, LmHiz, LmJobKind, LmListen, LmProbe, LmRecordAll, LmTone,
  LmVersion,
} from "../api";
import { LevelPatch, STATUS } from "../components/LevelPatch";
import { AuxRig, CableBar, JobBar, RECORD_ALL_HREF, signed } from "../components/LevelRig";
import { usePedal } from "../pedal";
import { RecordAll } from "./RecordAll";

const BACKUP = "2026-12-02_194655"; // every patch from before the wipe
const GIG = "HALOWEEN";
const HAS_WORK = "the walk-through already has work in it";
type Side = "guitar" | "aux";
const SIDES: Record<Side, { tab: string; sub: string; title: string; what: string }> = {
  guitar: {
    tab: "Guitar in",
    sub: "Record the DIs",
    title: "Guitar in: record the DIs",
    what: "The guitar goes into the pedal. Record each song's DI here, one at a time or all in one go. Listen plays your guitar live through a version.",
  },
  aux: {
    tab: "Aux in",
    sub: "Play through and measure",
    title: "Aux in: play through and measure",
    what: "The aux cable goes into the pedal input. Probe and calibrate the loop, then play each song's DI through its patch and compare the numbers.",
  },
};

/** The page inside Levels: "guitar", "aux" or "record-all" from "#levels/aux", "" for "#levels". It follows the hash. */
function useSubPage(): string {
  const read = () => location.hash.slice(1).split("/")[1] ?? "";
  const [page, setPage] = useState(read);
  useEffect(() => {
    const onHash = () => setPage(read());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return page;
}

export function LevelMatch() {
  const { linked, status, model, levelmatch, say } = usePedal();
  const [lm, setLm] = useState<LmState | null>(null);
  const [current, setCurrent] = useState<string | null>(null);
  const [rebuilding, setRebuilding] = useState(false); // the start panel, once a queue exists
  const page = useSubPage();

  // Read again on every change. A reply that comes back after a newer read started is dropped:
  // `changed` and `done` arrive together, and an older reply still shows the finished job.
  useEffect(() => {
    if (!linked) return;
    let gone = false;
    api.levelMatch().then((s) => !gone && setLm(s), () => !gone && setLm(null));
    return () => {
      gone = true;
    };
  }, [linked, levelmatch.rev]);

  // Claude's `show` brings a patch onto the screen.
  const shown = lm?.current ?? null;
  useEffect(() => {
    if (shown) setCurrent(shown);
  }, [shown]);

  // A job that finished without an error, in words. pedal.tsx already says the errors.
  const seen = useRef(levelmatch.done?.n ?? 0);
  useEffect(() => {
    const done = levelmatch.done;
    if (!done || done.n <= seen.current) return;
    seen.current = done.n;
    const toast = done.error === null ? doneToast(done.job.kind, done.result) : null;
    if (toast) say(toast.text, toast.error);
  }, [levelmatch.done, say]);

  const pick = (id: string) => {
    setCurrent(id);
    // So Claude knows which patch Cameron looks at. The daemon refuses it while a job works on
    // that patch, and the screen opens the patch anyway.
    api.lmSetPatch(id, { current: true }).catch(() => {});
  };

  let guard: string | null = null;
  if (!linked) guard = "Start the g3xn daemon to see your pedal here.";
  else if (status?.connection === "disconnected") guard = status.problem || `No pedal yet. Plug the ${model.name} in over USB. It connects by itself.`;
  else if (status?.connection === "released") guard = "The pedal is free for other programs. Take it back from the bar above.";
  else if (status?.connection !== "connected") guard = "Reading the pedal…";
  else if (lm && !lm.available) guard = lm.problem;

  // The patch on screen: the one picked here, else the session's, else the first in the queue.
  const open = [current, lm?.current].find((id) => id && lm?.queue.some((p) => p.id === id)) ?? lm?.queue[0]?.id ?? null;

  if (page === "record-all") {
    return (
      <section aria-labelledby="all-title" className="lm-all">
        <p><a className="link-button" href="#levels/guitar">Back to Guitar in</a></p>
        <h1 id="all-title" className="view-title">Record all</h1>
        <p className="view-sub">A DI for every song, one after another. Guitar in the pedal, guitar volume at 9.</p>
        {guard ? (
          <p className="empty vfd">{guard}</p>
        ) : !lm ? (
          <p className="empty">Reading the walk-through…</p>
        ) : (
          <RecordAll lm={lm} onState={setLm} />
        )}
      </section>
    );
  }

  // "#levels" opens the page of the cable that is in, Guitar in when none is said.
  const side: Side = page === "aux" || page === "guitar" ? page : lm?.cable === "aux" ? "aux" : "guitar";

  return (
    <section aria-labelledby="levels-title">
      <h1 id="levels-title" className="view-title">Level match</h1>
      <p className="view-sub">Every song as loud as your UTB strum. One patch at a time.</p>
      {guard ? (
        <p className="empty vfd">{guard}</p>
      ) : !lm ? (
        <p className="empty">Reading the walk-through…</p>
      ) : (
        <>
          <nav className="lm-sides" aria-label="Levels pages">
            {(Object.keys(SIDES) as Side[]).map((key) => (
              <a key={key} href={`#levels/${key}`} className={`lm-side-tab lm-side-${key}`} aria-current={side === key ? "page" : undefined}>
                <b>{SIDES[key].tab}</b>
                <small>{SIDES[key].sub}</small>
              </a>
            ))}
          </nav>
          <div className={`lm-side lm-side-${side}`}>
            <header className="lm-side-head">
              <h2>{SIDES[side].title}</h2>
              <p>{SIDES[side].what}</p>
            </header>
            <CableBar lm={lm} need={side} onState={setLm} />
            {side === "guitar" ? (
              <div className="lm-row lm-all-entry">
                <a className="button primary" href={RECORD_ALL_HREF}>Record all songs</a>
                <p className="lm-hint">Record a DI for every song in one go, on a page of its own.</p>
              </div>
            ) : (
              <AuxRig lm={lm} onState={setLm} />
            )}
            <JobBar lm={lm} onState={setLm} />
            <div className="levels">
              <div>
                {lm.queue.length > 0 && <QueueList lm={lm} current={open} onPick={pick} />}
                {!!lm.source?.skipped.length && <p className="lm-hint">Not in the backup: {lm.source.skipped.join(", ")}</p>}
                {lm.queue.length === 0 || rebuilding ? (
                  <StartPanel
                    onState={(s) => {
                      setLm(s);
                      setRebuilding(false);
                    }}
                  />
                ) : (
                  <button className="link-button" onClick={() => setRebuilding(true)}>Build the queue again</button>
                )}
                {rebuilding && lm.queue.length > 0 && (
                  <button className="link-button" onClick={() => setRebuilding(false)}>Keep this queue</button>
                )}
              </div>
              {open ? (
                <LevelPatch key={open} id={open} lm={lm} side={side} />
              ) : (
                <p className="empty">Pick the backup and the gig, then build the queue.</p>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}

/** Pick the backup and the gig, and build the queue: UTB first, then the gig's songs in set order,
 * then the rest of the own patches. */
function StartPanel({ onState }: { onState: (s: LmState) => void }) {
  const { gigs, act, levelmatch } = usePedal();
  const [backups, setBackups] = useState<Backup[] | null>(null);
  const [backup, setBackup] = useState<string | null>(null); // null: the default
  const [gig, setGig] = useState<string | null>(null); // null: the default, "": no gig
  const [hasWork, setHasWork] = useState(false);

  useEffect(() => {
    api.backups().then((r) => setBackups([...r.backups].sort((a, b) => b.time - a.time)), () => setBackups([]));
  }, []);
  const backupName = backup ?? (backups?.some((b) => b.name === BACKUP) ? BACKUP : backups?.[0]?.name ?? "");
  const gigId = gig ?? gigs.list.find((g) => g.name.toUpperCase() === GIG)?.id ?? "";

  // A session with work in it needs replace. That answer becomes Start again here, not a toast.
  const build = async (replace: boolean) => {
    const s = await act(
      () =>
        api.lmQueue({ backup: backupName, gig: gigId || null, replace }).catch((e: unknown) => {
          if (!(e instanceof ApiError && e.message.startsWith(HAS_WORK))) throw e;
          setHasWork(true);
          return null;
        }),
      (s) => (s ? `The queue holds ${s.queue.length} patches.` : undefined),
    );
    if (s) {
      setHasWork(false);
      onState(s);
    }
  };

  return (
    <div className="lm-start">
      <label className="field">
        <span>Backup</span>
        <select value={backupName} onChange={(e) => setBackup(e.target.value)}>
          {backups?.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
        </select>
      </label>
      {backups?.length === 0 && <p className="lm-hint">No backups yet. One is made the next time the pedal connects.</p>}
      <label className="field">
        <span>Gig</span>
        <select value={gigId} onChange={(e) => setGig(e.target.value)}>
          <option value="">No gig</option>
          {gigs.list.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      {hasWork ? (
        <>
          <p className="lm-hint">The walk-through already has work in it. The old walk-through is kept.</p>
          <button className="button primary" disabled={levelmatch.job !== null} onClick={() => build(true)}>Start again</button>
        </>
      ) : (
        <button className="button primary" disabled={!backupName || levelmatch.job !== null} onClick={() => build(false)}>
          Build the queue
        </button>
      )}
    </div>
  );
}

/** The walk-through in set order. A click opens a patch, and tells Claude which one it is. */
function QueueList({ lm, current, onPick }: { lm: LmState; current: string | null; onPick: (id: string) => void }) {
  const { num } = usePedal();
  return (
    <ol className="lm-queue" aria-label="The queue">
      {lm.queue.map((p) => {
        const slot = p.saved_slot ?? p.target_slot;
        return (
          <li key={p.id}>
            <button
              className={`lm-item${p.id === current ? " is-open" : ""}${p.status === "removed" ? " is-removed" : ""}`}
              data-status={p.status}
              aria-current={p.id === current ? "true" : undefined}
              title={STATUS[p.status]}
              onClick={() => onPick(p.id)}
            >
              <span className="led" aria-hidden="true" />
              <span>
                <b>{p.song || p.name}</b>
                {p.song && <small>{p.name}</small>}
              </span>
              {slot !== null && <span className="vfd">{num(slot)}</span>}
              <span className="visually-hidden"> ({STATUS[p.status]})</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/** What a job says when it ends without an error. A result with problems says its first one as
 * an error, and so does a probe, Hi-Z gain or calibrate whose checks did not all pass. */
function doneToast(kind: LmJobKind, result: unknown): { text: string; error: boolean } | null {
  const ok = (text: string) => ({ text, error: false });
  const problem = (problems: string[] | undefined) => (problems?.length ? { text: problems[0], error: true } : null);
  const failed = (what: string, checks: LmCheck[]) => ({
    text: `${what} failed: ${checks.find((c) => !c.passed)?.text ?? "a check did not pass"}`,
    error: true,
  });
  switch (kind) {
    case "record": {
      const c = result as LmClip;
      return problem(c.problems) ?? ok(`DI recorded: ${c.seconds.toFixed(1)} s, ${c.marks.length} stomp${c.marks.length === 1 ? "" : "s"}.`);
    }
    case "measure": {
      const v = result as LmVersion;
      const off = v.measure?.metrics.vs_reference_lu ?? null;
      return problem(v.measure?.problems) ?? ok(`v${v.n} measured${off === null ? "." : `: ${signed(off)} LU from the reference.`}`);
    }
    case "listen":
      return problem((result as LmListen).problems);
    case "probe": {
      const p = result as LmProbe;
      return p.passed ? ok("Probe passed.") : failed("Probe", p.checks);
    }
    case "tone": {
      const t = result as LmTone;
      return { text: `Test tone: ${t.verdict}.`, error: !t.passed };
    }
    case "hiz": {
      const h = result as LmHiz;
      return h.passed ? ok(`Hi-Z gain: ${signed(h.gain_db)} dB. Put the aux back in the pedal.`) : failed("Hi-Z gain", h.checks);
    }
    case "calibrate": {
      const c = result as LmCalibration;
      return c.passed
        ? ok(`Calibrated: playback ${signed(c.playback_gain_db)} dB, delay ${c.delay_ms.toFixed(0)} ms.`)
        : failed("Calibrate", c.checks);
    }
    case "record_all": {
      const r = result as LmRecordAll;
      return {
        text: `Record all ${r.stopped ? "stopped" : "done"}: ${r.recorded} recorded, ${r.skipped} skipped, ${r.too_hot} too hot.`,
        error: r.too_hot > 0,
      };
    }
  }
}
