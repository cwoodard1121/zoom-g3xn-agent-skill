// Level match: every song as loud as the UTB strum, one patch at a time. Two pages, one for each cable
// in the pedal input. Guitar in: record the DIs (one, or all in one go) and listen. Aux in: the loop,
// play through and the numbers, and the decision. Each page has the five-step process on top, the song
// table on the left and the open patch on the right. Record all is a third page of its own.
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type {
  Backup, LevelMatch as LmState, LmCalibration, LmCheck, LmClip, LmHiz, LmJobKind, LmListen, LmPatch, LmPatchSummary, LmProbe,
  LmRecordAll, LmTone, LmVersion,
} from "../api";
import { Icon } from "../components/Icon";
import { LevelPatch, STATUS, STATUS_DOT, TakeButton } from "../components/LevelPatch";
import { AuxRig, CableBar, JobBar, RECORD_ALL_HREF, RigCorner, rigReady, signed } from "../components/LevelRig";
import { usePedal } from "../pedal";
import "../styles/levels.css";
import { RecordAll } from "./RecordAll";

const BACKUP = "2026-12-02_194655"; // every patch from before the wipe
const GIG = "HALOWEEN";
const HAS_WORK = "the walk-through already has work in it";
const RIG_PANEL = "lv-rig-panel";
type Side = "guitar" | "aux";
type Show = "all" | "off" | "flagged";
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
/** Kept while the app is open: the Rig button's choice. null: open while the loop is not ready. */
const rigMemo = { open: null as boolean | null };

/** A number with `digits` decimals and a true minus. */
const fixed = (x: number, digits = 2) => x.toFixed(digits).replace("-", "−");
/** Within ±1 LU of the reference: matched. */
const matched = (gap: number | null) => gap !== null && Math.abs(gap) <= 1;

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

/** Every song's patch, for the numbers and the play button in the song table. A song is read again only
 * when its own line in the queue changes or a job on it ends, not on every change to the walk-through. */
function useSongDetails(lm: LmState | null): Record<string, LmPatch> {
  const { levelmatch } = usePedal();
  const [details, setDetails] = useState<Record<string, LmPatch>>({});
  const asked = useRef<Record<string, string>>({});
  // How many times the daemon said each patch changed: a new DI or a new setting shows in no summary field.
  const [touched, setTouched] = useState<Record<string, number>>({});
  useEffect(() => {
    const id = levelmatch.changed;
    if (id) setTouched((t) => ({ ...t, [id]: (t[id] ?? 0) + 1 }));
  }, [levelmatch.rev, levelmatch.changed]);
  const last = lm?.last ?? null;
  const keys = (lm?.queue ?? []).map((p) => {
    const ended = last && last.job.patch === p.id ? `${last.job.id}@${last.job.started_at}` : "";
    const steps = p.steps.map((s) => s.status).join(",");
    return [p.id, `${p.version_count}|${p.loudness_gap_lu}|${p.status}|${p.approved}|${p.saved_version}|${steps}|${ended}|${touched[p.id] ?? 0}`] as const;
  });
  const signature = keys.map(([id, key]) => `${id}=${key}`).join(";");
  useEffect(() => {
    for (const [id, key] of keys) {
      if (asked.current[id] === key) continue;
      asked.current[id] = key;
      api.lmPatch(id).then(
        (p) => asked.current[id] === key && setDetails((d) => ({ ...d, [id]: p })),
        () => {
          if (asked.current[id] === key) delete asked.current[id]; // ask again on the next change
        },
      );
    }
  }, [signature]);
  return details;
}

export function LevelMatch() {
  const { linked, status, model, levelmatch, say } = usePedal();
  const [lm, setLm] = useState<LmState | null>(null);
  const [current, setCurrent] = useState<string | null>(null);
  const [rebuilding, setRebuilding] = useState(false); // the start panel, once a queue exists
  const [rigPick, setRigPick] = useState<boolean | null>(rigMemo.open);
  const page = useSubPage();
  const details = useSongDetails(lm);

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
      <section aria-labelledby="all-title" className="page lv-page">
        <header className="page-header">
          <div className="lv-head-text">
            <a className="button sm quiet lv-back" href="#levels/guitar">Back to Guitar in</a>
            <h1 id="all-title" className="page-title">Record all</h1>
            <p className="page-sub">A DI for every song, one after another. Guitar in the pedal, guitar volume at 9.</p>
          </div>
          <div className="page-actions">
            <LevelsNav at="record-all" />
            {lm && !guard && <RigCorner lm={lm} />}
          </div>
        </header>
        {guard ? (
          <p className="empty-state">{guard}</p>
        ) : !lm ? (
          <p className="empty-state">Reading the walk-through…</p>
        ) : (
          <RecordAll lm={lm} onState={setLm} />
        )}
      </section>
    );
  }

  // "#levels" opens the page of the cable that is in, Guitar in when none is said.
  const side: Side = page === "aux" || page === "guitar" ? page : lm?.cable === "aux" ? "aux" : "guitar";
  const rigOpen = rigPick ?? (lm ? !rigReady(lm) : false);
  const toggleRig = () => {
    rigMemo.open = !rigOpen;
    setRigPick(!rigOpen);
  };

  return (
    <section aria-labelledby="levels-title" className="page lv-page">
      <header className="page-header">
        <div className="lv-head-text">
          <h1 id="levels-title" className="page-title">Level match</h1>
          <p className="page-sub">Every song as loud as your UTB strum. One patch at a time.</p>
        </div>
        <div className="page-actions">
          <LevelsNav at={side} />
          {lm && !guard && (
            side === "aux"
              ? <RigCorner lm={lm} open={rigOpen} onToggle={toggleRig} controls={RIG_PANEL} />
              : <RigCorner lm={lm} />
          )}
        </div>
      </header>
      {guard ? (
        <p className="empty-state">{guard}</p>
      ) : !lm ? (
        <p className="empty-state">Reading the walk-through…</p>
      ) : (
        <>
          <div className="lv-side-note">
            <h2>{SIDES[side].title}</h2>
            <p>{SIDES[side].what}</p>
          </div>
          <CableBar lm={lm} need={side} onState={setLm} />
          {side === "guitar" ? (
            <div className="lv-all-entry">
              <a className="button primary" href={RECORD_ALL_HREF}>Record all songs</a>
              <p className="lm-hint">Record a DI for every song in one go, on a page of its own.</p>
            </div>
          ) : (
            <>
              {!rigOpen && <p className="lm-hint">Sound devices, Probe, Test tone and Calibrate are behind Rig.</p>}
              {/* Kept mounted while closed: the panel holds the Solve, DI, Start and Length you picked. */}
              <div id={RIG_PANEL} hidden={!rigOpen}>
                <AuxRig lm={lm} onState={setLm} />
              </div>
            </>
          )}
          <Process lm={lm} />
          <JobBar lm={lm} onState={setLm} />
          <div className="lv-split">
            <section className="card lv-songs" aria-labelledby="songs-title">
              <SongsHead lm={lm} />
              {lm.queue.length > 0 && <SongTable lm={lm} details={details} side={side} current={open} onPick={pick} />}
              <div className="card-foot">
                <span className="label">Queue</span>
                {lm.source && (
                  <span className="mini">
                    Backup <span className="mono">{lm.source.backup}</span>
                    {lm.source.gig_name && <> · Gig {lm.source.gig_name}</>}
                  </span>
                )}
                <span className="spacer" />
                {lm.queue.length > 0 && !rebuilding && (
                  <button className="button sm" onClick={() => setRebuilding(true)}>Build the queue again</button>
                )}
                {rebuilding && lm.queue.length > 0 && (
                  <button className="button sm quiet" onClick={() => setRebuilding(false)}>Keep this queue</button>
                )}
              </div>
              {!!lm.source?.skipped.length && <p className="lm-hint lv-foot-note">Not in the backup: {lm.source.skipped.join(", ")}</p>}
              {(lm.queue.length === 0 || rebuilding) && (
                <StartPanel
                  onState={(s) => {
                    setLm(s);
                    setRebuilding(false);
                  }}
                />
              )}
            </section>
            {open ? (
              <LevelPatch key={open} id={open} lm={lm} side={side} />
            ) : (
              <p className="empty-state lv-patch-none">Pick the backup and the gig, then build the queue.</p>
            )}
          </div>
        </>
      )}
    </section>
  );
}

/** The three Levels pages, as one switch in the page header. */
function LevelsNav({ at }: { at: Side | "record-all" }) {
  return (
    <nav aria-label="Levels pages">
      <div className="segmented">
        {(Object.keys(SIDES) as Side[]).map((key) => (
          <a key={key} href={`#levels/${key}`} title={SIDES[key].sub} aria-current={at === key ? "page" : undefined}>
            {SIDES[key].tab}
          </a>
        ))}
        <a href={RECORD_ALL_HREF} aria-current={at === "record-all" ? "page" : undefined}>Record all</a>
      </div>
    </nav>
  );
}

/** The whole job in five steps. Steps 1 and 2 count from the queue. Steps 3 to 5 are Cameron's and
 * Claude's own work, so they show as a guide with no tick. */
function Process({ lm }: { lm: LmState }) {
  const songs = lm.queue.filter((p) => p.id !== "ref" && p.status !== "removed");
  const played = songs.filter((p) => p.loudness_gap_lu !== null).length;
  const within = songs.filter((p) => matched(p.loudness_gap_lu)).length;
  const working = songs.filter((p) => p.status === "working").map((p) => p.song || p.name);
  const playedAll = songs.length > 0 && played === songs.length;
  const steps = [
    { label: "Play back all", note: `${played} of ${songs.length} takes`, done: playedAll },
    {
      label: "Normalize",
      note: played ? `${within} within ±1 LU, ${played - within} off` : "After the takes",
      done: playedAll && within === songs.length,
    },
    { label: "Tone and EQ", note: working.length ? working.slice(0, 2).join(", then ") : "Claude tries a version per song", done: false },
    { label: "Your notes", note: "Listen on your phone", done: false },
    { label: "Normalize again", note: "After the tone changes", done: false },
  ];
  const now = steps[0].done ? (steps[1].done ? -1 : 1) : 0;
  return (
    <ol className="card lv-process" aria-label="Level match steps">
      {steps.map((s, i) => (
        <li key={s.label} className="lv-step" data-state={s.done ? "done" : i === now ? "now" : "todo"} aria-current={i === now ? "step" : undefined}>
          <span className="lv-step-n" aria-hidden="true">{s.done ? <Icon name="check" size={13} /> : i + 1}</span>
          <div>
            <div className="lv-step-label">{i + 1} · {s.label}{s.done && <span className="sr-only"> (done)</span>}</div>
            <div className="mini">{s.note}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

/** The song table's title line: the reference and how many songs match it. */
function SongsHead({ lm }: { lm: LmState }) {
  const ref = lm.queue.find((p) => p.id === "ref");
  const songs = lm.queue.filter((p) => p.id !== "ref" && p.status !== "removed");
  const played = songs.filter((p) => p.loudness_gap_lu !== null).length;
  const within = songs.filter((p) => matched(p.loudness_gap_lu)).length;
  return (
    <div className="card-head">
      <div className="lv-songs-title">
        <h2 id="songs-title">Songs</h2>
        <span className="mini">
          {lm.reference ? (
            <>
              Reference {ref ? ref.song || ref.name : lm.reference.clip} <span className="mono">{fixed(lm.reference.loudness_lufs)} LUFS</span>
              {played > 0 && ` · ${within} of ${played} within ±1 LU`}
            </>
          ) : (
            "No reference measured yet."
          )}
        </span>
      </div>
    </div>
  );
}

/** What a song's line says beside its status: off the reference, else the newest take's first problem,
 * else that it has no DI yet. */
function flagOf(p: LmPatchSummary, take: LmVersion | null): { text: string; bad: boolean } | null {
  const gap = p.loudness_gap_lu;
  if (gap !== null && Math.abs(gap) > 1) return { text: `Off by ${Math.abs(gap).toFixed(1)} LU`, bad: true };
  const problem = take?.measure?.problems[0];
  if (problem) return { text: problem, bad: false };
  const di = p.steps.find((s) => s.key === "di")?.status;
  if (di !== undefined && di !== "done" && di !== "skipped") return { text: "No DI yet", bad: false };
  return null;
}

/** The walk-through in set order, one line per song with its numbers. The song's name opens it, and tells
 * Claude which one it is. The play button plays its newest take (on Guitar in, its DI first). */
function SongTable({ lm, details, side, current, onPick }: {
  lm: LmState;
  details: Record<string, LmPatch>;
  side: Side;
  current: string | null;
  onPick: (id: string) => void;
}) {
  const { num } = usePedal();
  const [show, setShow] = useState<Show>("all");
  const lines = lm.queue.map((p) => {
    const d = details[p.id];
    const take = d ? [...d.versions].reverse().find((v) => v.measure) ?? null : null;
    return { p, d, take, flag: flagOf(p, take) };
  });
  const off = lines.filter(({ p }) => p.loudness_gap_lu !== null && !matched(p.loudness_gap_lu));
  const flagged = lines.filter(({ flag }) => flag !== null);
  const visible = show === "off" ? off : show === "flagged" ? flagged : lines;
  const SHOWS: { key: Show; label: string; n: number }[] = [
    { key: "all", label: "All", n: lines.length },
    { key: "off", label: "Off", n: off.length },
    { key: "flagged", label: "Flagged", n: flagged.length },
  ];

  return (
    <>
      <div className="lv-songs-show">
        <div className="segmented" role="group" aria-label="Show">
          {SHOWS.map((s) => (
            <button key={s.key} aria-pressed={show === s.key} onClick={() => setShow(s.key)}>
              {s.label} <span className="mono">{s.n}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="table-wrap">
        <table className="table lv-table">
          <thead>
            <tr>
              <th scope="col" className="lv-col-play"><span className="sr-only">Play</span></th>
              <th scope="col">Song</th>
              <th scope="col" className="r">Slot</th>
              <th scope="col" className="r">Vol</th>
              <th scope="col" className="r">LUFS</th>
              <th scope="col">LU vs ref</th>
              <th scope="col" className="r">Squash</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {visible.length === 0 && (
              <tr>
                <td colSpan={8} className="lv-none">No song is {show === "off" ? "off the reference" : "flagged"}.</td>
              </tr>
            )}
            {visible.map(({ p, d, take, flag }) => {
              const isOpen = p.id === current;
              const slot = p.saved_slot ?? p.target_slot;
              const name = p.song || p.name;
              const clip = d?.clip ? lm.clips.find((c) => c.name === d.clip) ?? null : null;
              const takeSrc = take?.measure ? api.lmTakeUrl(p.id, take.n, take.measure.measured_at) : null;
              const diSrc = clip ? api.lmDiUrl(p.id, clip) : null;
              const useDi = side === "guitar" ? diSrc !== null : takeSrc === null && diSrc !== null;
              const gap = p.loudness_gap_lu;
              const squash = take?.measure?.metrics.squash?.vs_empty ?? null;
              return (
                <tr key={p.id} className={[isOpen && "sel", p.status === "removed" && "is-removed"].filter(Boolean).join(" ") || undefined}>
                  <td>
                    <TakeButton
                      src={useDi ? diSrc : takeSrc}
                      label={useDi ? `the DI of ${name}` : `the latest take of ${name}`}
                    />
                  </td>
                  <td className="lv-song-cell">
                    <button className="lv-pick" aria-current={isOpen ? "true" : undefined} title={STATUS[p.status]} onClick={() => onPick(p.id)}>
                      <span className="lv-s1">{name}</span>
                      {(p.artist || p.song) && (
                        <span className="lv-s2">
                          {p.artist}
                          {p.artist && p.song && " · "}
                          {p.song && <span className="mono">{p.name}</span>}
                        </span>
                      )}
                      <span className="sr-only"> ({STATUS[p.status]})</span>
                    </button>
                  </td>
                  <td className="r num">{slot === null ? "–" : num(slot)}</td>
                  <td className="r num">{take ? take.tone.volume : "–"}</td>
                  <td className={`r num${gap !== null && !matched(gap) ? " text-bad" : ""}`}>
                    {take?.measure ? fixed(take.measure.metrics.loudness_lufs) : "–"}
                  </td>
                  <td><LuGap gap={gap} /></td>
                  <td className="r num">{squash === null ? "–" : squash.toFixed(2)}</td>
                  <td>
                    <span className="status-word"><span className={STATUS_DOT[p.status]} aria-hidden="true" />{STATUS[p.status]}</span>
                    {flag && <div className={`lv-flag${flag.bad ? " bad" : ""}`} title={flag.text}>{flag.text}</div>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** LU against the reference: the number, and a small bar from −3 to +3 LU with the ±1 LU band. */
function LuGap({ gap }: { gap: number | null }) {
  if (gap === null) return <span className="num faint">–</span>;
  const at = Math.max(0, Math.min(100, 50 + (gap / 3) * 50));
  const bad = !matched(gap);
  return (
    <span className="lv-lu">
      <span className={`num${bad ? " text-bad" : ""}`}>{signed(gap, 2)}</span>
      <span className="lv-lu-bar" aria-hidden="true">
        <span className="lv-lu-band" />
        <span className="lv-lu-mid" />
        <span className={`lv-lu-mark${bad ? " bad" : ""}`} style={{ left: `${at}%` }} />
      </span>
    </span>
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
    <div className="lv-start">
      <div className="lm-row">
        <label className="field">
          <span>Backup</span>
          <select className="mono" value={backupName} onChange={(e) => setBackup(e.target.value)}>
            {backups?.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Gig</span>
          <select value={gigId} onChange={(e) => setGig(e.target.value)}>
            <option value="">No gig</option>
            {gigs.list.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
        </label>
        {hasWork ? (
          <button className="button primary" disabled={levelmatch.job !== null} onClick={() => build(true)}>Start again</button>
        ) : (
          <button className="button primary" disabled={!backupName || levelmatch.job !== null} onClick={() => build(false)}>
            Build the queue
          </button>
        )}
      </div>
      {backups?.length === 0 && <p className="lm-hint">No backups yet. One is made the next time the pedal connects.</p>}
      {hasWork && <p className="lm-hint">The walk-through already has work in it. The old walk-through is kept.</p>}
    </div>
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
