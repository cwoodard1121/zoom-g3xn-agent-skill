// Talking to the g3xn daemon: HTTP for actions, a WebSocket for live events.
// Every route is documented at http://127.0.0.1:8370/docs.

export type Knobs = Record<string, number>;

export interface ChainEffect {
  effect: string;
  on: boolean;
  knobs: Knobs;
  shown?: Record<string, string>; // the pedal's own screen text, when read live
}

export interface Tone {
  name: string;
  volume: number;
  dsp_percent: number;
  chain: ChainEffect[];
  slot?: number;
}

export type Connection = "connecting" | "connected" | "disconnected" | "released";

/** The pedal the app is on: its limits, so no screen assumes the G3Xn's numbers. */
export interface PedalModel {
  key: string; // "g3xn" | "b1xfour"
  name: string; // "G3Xn" | "B1X FOUR"
  kind: string; // "guitar" | "bass"
  patches: number;
  bank_size: number;
  scratch_slot: number;
  /** "positions": `max` chain positions, a big effect takes 2. "effects": `max` effects, whatever their size. */
  chain: { rule: "positions" | "effects"; max: number };
  /** The pedal's own screen shows slot n as n + this (the B1X FOUR counts from 10). */
  screen_offset: number;
}

export interface PedalChoice {
  key: string;
  name: string;
  kind: string;
}

export interface SyncResult {
  action: "send" | "get";
  repo: string;
  sent?: string[];
  got?: string[];
  deleted: string[];
  unchanged: number;
  time: number;
}

/** Gigs on GitHub (GET /api/github). */
export interface GitHubStatus {
  available: boolean; // false on a virtual pedal
  signed_in: boolean;
  via: "app" | "gh" | null; // g3xn's own sign-in, or the GitHub CLI's
  login: string | null;
  repo: string | null;
  can_sign_in: boolean; // "Sign in with GitHub" works: the GitHub CLI is installed
  token_page: string;
  gh_page: string; // where to get the GitHub CLI
  signing_in: { code: string; url: string } | null;
  problem: string;
  last: SyncResult | null;
}

export interface Status {
  /** Older daemons don't say: they drive the G3Xn. */
  model?: PedalModel;
  modes?: PedalChoice[];
  connection: Connection;
  problem: string;
  doing: string | null;
  pedal: { firmware?: string; patches?: number; virtual?: boolean };
  current_slot: number | null;
  current_name: string | null;
  scratch_slot: number | null;
  tuner: boolean;
}

export interface PatchName {
  slot: number;
  name: string;
}

export interface Param {
  name: string;
  max: number;
  default: number;
  explanation: string;
  shown_as?: { offset?: number; options?: string[] };
}

export interface EffectInfo {
  id: string;
  name: string;
  group: string;
  positions: number;
  dsp_percent: number;
  description: string;
  params: Param[];
}

export interface EffectSummary {
  name: string;
  group: string;
  positions: number;
  dsp_percent: number;
  description: string;
}

export interface HistoryEntry {
  id: number;
  time: number; // seconds since 1970
  label: string;
  source: "app" | "claude" | string;
  reason: string;
}

export interface HistorySummary {
  position: number;
  entries: HistoryEntry[];
}

export interface GigEntry {
  song: string;
  tone?: Tone;
  from_slot?: number;
  slot?: number;
  artist?: string;
  notes?: string;
  tempo?: number;
  key?: string;
  guitar?: string; // which guitar the song is played on (else its patch's guitar, see guitars())
  pickup?: string; // the guitar's pickup selector for the song: "Bridge", "Neck", "2"…
  tuning?: string; // "Eb", "Drop D", "D A D G B E"… (none is standard): see tuning.ts
  cues?: string; // effects to switch as the song goes, a line each: "1:05 Octave on" (see cues.ts)
  lyrics?: string;
  synced?: string; // the lyrics with a [mm:ss.xx] time per line (from LRCLIB), for scrolling
  duration?: number; // the recording's length in seconds
}

/** A song's recording, kept by the daemon for the ghost band. */
export interface TrackInfo {
  key: string;
  name: string; // the file it came from
  type: string;
  size: number;
  added: number; // seconds since 1970
}

/** Where a song's recording is kept: its artist and title, as a key ("" if it has no title). */
export const trackKey = (e: { song: string; artist?: string }) =>
  e.song.trim()
    ? `${e.artist ?? ""} ${e.song}`.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80)
    : "";

/** Where the stage should go (POST /api/stage, the stage MCP tool): `song` first, then the rest
 * in that song. `nudge` is in bars; `ago`: seconds since it was said (live moves). */
export interface StageMove {
  song?: string | number;
  line?: string;
  part?: string;
  at?: number;
  nudge?: number;
  action?: "pause" | "go" | "top";
  live?: boolean;
  ago?: number;
}

/** Which guitar each slot's tone is for, and every guitar named so far (most used first). */
export interface Guitars {
  slots: Record<string, string>;
  names: string[];
}

/** The phone remote, as this computer sees it (the code only reaches this computer). */
export interface RemoteInfo {
  on: boolean;
  url: string | null; // http://<this computer on the network>:8372
  devices: { id: string; name: string; paired: number; last_seen: number }[];
  tailscale?: { url: string | null; https_url: string | null; problem: string | null };
  code?: string | null;
  code_expires?: number | null; // seconds since 1970
}

/** A song that changed on the pedal since its gig was loaded. */
export interface GigChange {
  song: string;
  slot: number;
  patch: string;
  now: string;
  change?: string;
}

export interface Backup {
  name: string; // "auto/2026-10-23_101500"
  time: number; // seconds since 1970
  auto: boolean; // kept when the pedal was plugged in
  slots: number;
  first: boolean; // the oldest one: nothing to compare with
  changed: { slot: number; was: string | null; now: string | null }[]; // since the one before
}

export interface LyricsHit {
  found: boolean;
  song: string;
  artist?: string;
  lyrics?: string;
  synced?: string;
  duration?: number;
  source?: string;
}

export interface Gig {
  id?: string;
  name: string;
  start_slot: number;
  patches: GigEntry[];
  loaded?: {
    time: number;
    backup: string;
    // chain: the patch's effects as the gig loaded it, on or off
    slots: { song: string; slot: number; patch: string; chain?: { effect: string; on: boolean }[] }[];
  };
}

export interface GigSummary {
  id: string;
  name: string;
  songs: number;
  start_slot: number;
  loaded?: Gig["loaded"];
}

export interface PlanStep {
  order: number;
  song: string;
  slot: number;
  patch: string;
  replaces: string;
  replaces_own: boolean; // the slot holds what this gig put there last time
  overwrites_real_patch: boolean;
}

export interface ChatTool {
  name: string;
  input: Record<string, unknown>;
}

export interface ChatMessage {
  role: "user" | "claude";
  text: string;
  tools?: ChatTool[];
  error?: string;
}

export interface ChatInfo {
  busy: boolean;
  session: string | null;
  messages: ChatMessage[];
  available: boolean;
}

export type TalkState = "idle" | "listening" | "transcribing" | "heard";

export interface TalkInfo {
  state: TalkState;
  mic: "laptop" | "phone";
  input: string | null;
  inputs: string[];
  installed: boolean;
  wake?: boolean; // this computer's mic is listening for "Hey Claude"
}

export type ChatEvent =
  | { type: "chat"; kind: "user"; text: string }
  | { type: "chat"; kind: "text"; delta: string }
  | ({ type: "chat"; kind: "tool" } & ChatTool)
  | { type: "chat"; kind: "done"; text: string }
  | { type: "chat"; kind: "error"; text: string }
  | { type: "chat"; kind: "new" };

export type TalkEvent = {
  type: "talk";
  state: TalkState;
  mic?: TalkInfo["mic"];
  text?: string;
  problem?: string;
  to?: "stage"; // the stage view takes these words (n counts them)
  n?: number;
  ago?: number; // seconds since the words started being said (heard words)
} & Partial<TalkInfo>;

/* Level match (/api/levelmatch): every song as loud as the UTB strum. Numbers in dB have 2
   decimals; times are seconds since 1970. */

export type LmSetup = "swap" | "split";
export type LmCable = "guitar" | "aux" | "split"; // "split" only as the reply on the split rig
export type LmSource = "app" | "claude";
export type LmStepKey = "di" | "calibrate" | "baseline" | "propose" | "versions" | "approve" | "save";
export type LmStepStatus = "todo" | "doing" | "done" | "skipped";
export type LmPatchStatus = "todo" | "working" | "approved" | "saved" | "removed";
export type LmJobKind = "probe" | "hiz" | "tone" | "calibrate" | "record" | "measure" | "listen" | "record_all";
export type LmNoteKind = "proposal" | "finding" | "question" | "note";
export type LmDecisionKind = "approve" | "deny" | "remove" | "note";

// name: probe "delay" | "gain" | "echo" | "clipping" | "marker" | "mute" | "dial";
//       calibrate "level" | "clipping" | "response" | "null" | "marker" | "dial"; hiz "gain" | "clipping" | "snr"
export interface LmCheck { kind: "probe" | "calibrate" | "hiz"; name: string; passed: boolean; text: string }

export interface LmRig {
  setup: LmSetup; // kept in session.json, unlike the cable
  output: string; // part of a WASAPI output name: "BenQ"
  input: string; // part of a WASAPI input name: "Rocksmith"
  playback_gain_db: number; // added to the DI before it goes out; split: from the Hi-Z gain or a gain solve, never by hand
  offset_db: number; // added to every level the recorder reads; split: Hi-Z channel gain over pedal channel gain
  delay_ms: number | null; // round trip, from the last calibrate
  baseline_slope: number | null; // the DI patch's squash slope; split: the Empty patch's
  calibrated_at: number | null; // swap: an offset solve needs it; cleared by a failed dial check
  probed_at: number | null; // set only by a probe whose checks all passed; cleared by a failed dial check
  hiz_gain_db: number | null; // split: the Hi-Z channel's return against the sent signal
  hiz_at: number | null; // set only by a Hi-Z gain whose checks all passed
  gain_at: number | null; // split: the last passing calibrate with solve gain; it sets the playback level as hiz_at does
  loop_db: number | null; // split: the pedal channel's loop gain, from the first passing calibrate after a Hi-Z gain
  dial_at: number | null; // split: the last passed dial check, or the calibrate that stored loop_db
  checks: LmCheck[]; // from the last probe, the last calibrate and the last Hi-Z gain
}

/** A footswitch change in a DI clip. `effect`: split clips only. */
export interface LmMark { at_s: number; on: boolean; effect?: string }

export interface LmClip {
  name: string;
  setup: LmSetup; // the rig's setup when recorded
  seconds: number;
  peak_db: number; // raw dBFS, no offset
  loudness_lufs: number; // raw, no offset
  noise_db: number; // 10th percentile of the 50 ms block RMS over the kept take, raw dBFS
  song: string;
  marks: LmMark[];
  recorded_at: number;
  offset_db: number | null; // swap: rig.offset_db when recorded; split: 0; null reads as 0
  clipped: number; // raw samples at or over 0.999
  problems: string[];
}

/** A real effect switch that a measure replays. `landed_s`: clip seconds, null when skipped. */
export interface LmStomp { at_s: number; effect: string; on: boolean; landed_s?: number | null }

export interface LmLevels {
  loudness_lufs: number; // DI scale: offset_db included
  vu_db: number; // DI scale
  vu_top_db: number; // DI scale
  peak_db: number; // DI scale
  peak_raw_db: number; // dBFS, no offset
  crest_db: number;
  clipped: number;
  offset_db: number;
}

export interface LmSquash {
  slope: number;
  vs_empty: number; // baseline_slope / slope; 1 / slope with no baseline
  in_spread_db: number;
  out_spread_db: number;
  gain_soft_db: number; // level change on soft playing (20th percentile)
  gain_loud_db: number; // level change on loud playing (90th percentile)
}

export interface LmBand { hz: number; db: number }

export interface LmMetrics extends LmLevels {
  vs_di: { level_db: number; loudness_lu: number };
  vs_reference_lu: number | null; // worked out on read, never stored
  squash: LmSquash | null;
  delay_ms: number;
  drift_ms: number;
  null_db: number;
  eq_vs_di: LmBand[]; // 63, 125, 250, 500, 1000, 2000, 4000, 8000 Hz
}

export interface LmDelta {
  loudness_lu: number;
  vu_db: number;
  peak_db: number;
  crest_db: number;
  squash_vs_empty: number | null;
}

export interface LmMeasure {
  clip: string;
  start_s: number;
  seconds: number;
  measured_at: number;
  take: string; // absolute path of the take WAV
  metrics: LmMetrics;
  // vs_reference worked out on read; vs_previous null when the version before used a clip of the other setup
  deltas: { vs_previous: LmDelta | null; vs_reference: LmDelta | null };
  stomps: LmStomp[]; // as replayed, with landed_s
  spectrum: number[]; // 61 dB values, shape only
  plots: { wave: string; eq: string }; // absolute PNG paths
  problems: string[];
}

export interface LmVersion {
  n: number; // 1 = as backed up
  label: string; // "v1 as backed up", "v3": the version's own name
  tag: string | null; // Cameron's label, 1 to 24 characters: "Softer", "Bolder", "Your patch"; one version per label
  tone: Tone; // for display; the .zptc holds the truth
  changed: string[];
  why: string;
  source: LmSource;
  made_at: number;
  measure: LmMeasure | null;
}

export interface LmListen {
  n: number;
  version: number;
  seconds: number;
  measured_at: number;
  take: string;
  levels: LmLevels;
  vs_reference_lu: number | null; // worked out on read
  spectrum: number[];
  problems: string[];
}

export interface LmNote { at: number; kind: LmNoteKind; text: string; version: number | null; source: LmSource }

export interface LmDecision { at: number; decision: LmDecisionKind; version: number | null; text: string; source: LmSource }

export interface LmStep { key: LmStepKey; label: string; status: LmStepStatus }

export interface LmPatchSummary {
  id: string; // "ref" for UTB, else "p" plus the backup slot: "p107"
  name: string;
  song: string;
  artist: string;
  from_slot: number; // the backup slot; 1 for ref (the pedal slot)
  origin: "backup" | "pedal";
  status: LmPatchStatus;
  steps: LmStep[];
  version_count: number;
  approved: number | null;
  target_slot: number | null;
  saved_slot: number | null;
  saved_version: number | null;
  loudness_gap_lu: number | null; // the newest measured version against the reference, worked out on read
}

export interface LmPatch extends LmPatchSummary {
  picked: number | null; // the version Cameron picked on Compare; not an approve
  clip: string | null;
  start_s: number;
  seconds: number; // 0 = to the end of the clip
  stomp_effects: string[];
  stomps: LmStomp[];
  versions: LmVersion[];
  listens: LmListen[];
  notes: LmNote[];
  decisions: LmDecision[];
}

export interface LmJob {
  id: number;
  kind: LmJobKind;
  patch: string | null;
  doing: string; // "playing v3 through the pedal"
  progress: number | null; // 0..1, null when unknown (waiting for sound)
  started_at: number;
}

/** A song in Record all, as asked for and as recorded. */
export interface LmRecordAllSong {
  pid: string;
  song: string;
  artist: string;
  clip: string | null; // the DI kept, null when skipped or when nothing was kept
  peak_db: number | null; // raw dBFS of the take
  too_hot: boolean | null; // the take peaked over -1 dBFS
  seconds: number | null;
  skipped: boolean;
  problems: string[];
}

/** The result of a Record all job. A stopped job ends with error null and stopped true. */
export interface LmRecordAll {
  songs: LmRecordAllSong[];
  total: number;
  recorded: number;
  skipped: number;
  too_hot: number;
  stopped: boolean;
}

/** A Record all job: LmJob with the song it is on, flat. */
export interface LmRecordAllJob extends LmJob {
  kind: "record_all";
  pid: string;
  song: string;
  artist: string;
  index: number; // 0-based
  total: number;
  phase: "lead" | "recording";
  seconds_left: number; // holds still until the first note
  next: { pid: string; song: string; artist: string } | null;
  peak_db: number | null; // of the take before; null before the first and after a skip
  too_hot: boolean | null;
  takes: LmRecordAllSong[]; // finished songs; the last one shows only in the result
}

export const isRecordAll = (job: LmJob | null | undefined): job is LmRecordAllJob => job?.kind === "record_all";

export interface LmDone { job: LmJob; result: unknown; error: string | null; notice?: string }

export interface LmReference {
  patch: "ref";
  version: number;
  clip: string;
  loudness_lufs: number;
  vu_db: number;
  measured_at: number;
}

export interface LevelMatch {
  installed: boolean; // numpy and sounddevice both import; independent of sim, model or rig
  available: boolean;
  problem: string; // why not, when available is false
  folder: string;
  cable: LmCable | null; // always "split" on the split rig
  rig: LmRig;
  job: LmJob | null;
  last: LmDone | null;
  // skipped: gig songs whose backup slot is Empty or missing
  source: { backup: string; gig: string | null; gig_name: string | null; skipped: string[] } | null;
  reference: LmReference | null; // null while its clip's setup differs from rig.setup
  current: string | null;
  next_slot: number | null;
  clips: LmClip[];
  queue: LmPatchSummary[];
}

export interface LmProbe {
  delay_ms: number | null;
  noise_db: number;
  hum: LmBand[]; // the 5 loudest tones under 2 kHz
  levels: { sent_db: number; back_db: number; gain_db: number; snr_db: number; echo_db: number; clipped: number }[];
  marker_db: number | null; // marker on against marker off; null when no level passed, and on the split rig
  mute_db: number | null; // split: patch volume 0 against patch volume 100; null when no level passed, and on the swap rig
  checks: LmCheck[];
  passed: boolean;
}

export interface LmHiz {
  delay_ms: number; // the round trip through the Hi-Z channel (no pedal in it)
  gain_db: number; // the median gain over the levels that came back
  levels: LmProbe["levels"];
  checks: LmCheck[]; // kind "hiz"
  passed: boolean;
}

export interface LmTone {
  sent_db: number; // the 440 Hz tone's peak as sent: -20 dBFS
  back_db: number; // the 440 Hz sine's peak in the return's steady part, dBFS
  gain_db: number; // back_db - sent_db
  noise_db: number; // the RMS of 3 s of silence, dBFS
  hum_db: number; // the 60 Hz hum in that silence, dBFS as the RMS of a sine
  clipped: number;
  verdict: string; // which half of the loop is broken, or that it works
  passed: boolean; // the loop works
}

export interface LmCalibration {
  clip: string;
  solve: "gain" | "offset"; // "gain" until the rig's playback gain is solved
  playback_gain_db: number;
  offset_db: number;
  delay_ms: number;
  baseline_slope: number | null;
  null_db: number;
  marker_db: number | null; // null on the split rig
  response: { hz: number; db: number; coherence: number }[];
  checks: LmCheck[];
  passed: boolean;
  take: string;
  plots: { eq: string };
}

export interface LmEnvelope { min: number[]; max: number[]; rms: number[] } // linear, -1..1, 4 decimals

export interface LmWave {
  start_s: number;
  seconds: number;
  columns: number;
  di: LmEnvelope | null;
  take: LmEnvelope | null;
  marks: LmMark[]; // relative to start_s
  stomps: LmStomp[]; // relative to start_s
}

export interface LmSpectrum { hz: number[]; curves: { label: string; version: number | null; db: number[] }[] }

export type LmChange = { effect: string | number; knob?: string; value?: number; on?: boolean };
export type LmDevices = { outputs: string[]; inputs: string[]; problem: string };
export type LmSaved = { saved: string; slot: number; kept?: string; patch: LmPatch };
export type LmJobState = { job: LmJob | null; last: LmDone | null };
export type LmRigRequest = { setup?: LmSetup; output?: string; input?: string; playback_gain_db?: number; cable?: "guitar" | "aux" };
export type LmQueueRequest = { backup: string; gig?: string | null; reference_from?: number | null; first_own_slot?: number; replace?: boolean };
export type LmPatchRequest = { song?: string; clip?: string | null; start_s?: number; seconds?: number; stomp_effects?: string[];
  stomps?: LmStomp[]; target_slot?: number | null; current?: boolean };
export type LmCalibrateRequest = { clip?: string; start_s?: number; seconds?: number; solve?: "gain" | "offset" };
export type LmRecordRequest = { clip: string; song?: string; patch?: string; replace?: boolean; min_seconds?: number;
  quiet_seconds?: number; max_seconds?: number };
export type LmMeasureRequest = { version?: number; from_version?: number; changes?: LmChange[]; volume?: number; tone?: Tone;
  why?: string; start_s?: number; seconds?: number; label?: string };
/** label: set Cameron's label (null clears it; one version per label). picked: true picks the version, false clears the pick. */
export type LmLabelRequest = { label?: string | null; picked?: boolean };
export type LmListenRequest = { version?: number; seconds?: number; quiet_seconds?: number };
export type LmRecordAllRequest = { seconds?: number; lead_seconds?: number; only_missing?: boolean; patches?: string[] | null };

export type LevelMatchEvent =
  | { type: "levelmatch"; kind: "job"; job: LmJob | null }
  | { type: "levelmatch"; kind: "level"; db: number; peak_db: number; recording: boolean; seconds: number; marks: LmMark[] } // raw dBFS, last 250 ms
  | { type: "levelmatch"; kind: "changed"; patch: string | null }
  | ({ type: "levelmatch"; kind: "done" } & LmDone);

export type PedalEvent =
  | ({ type: "status" } & Status)
  | { type: "patches"; patches: PatchName[] }
  | { type: "patch"; slot: number; name: string }
  | { type: "current"; slot: number; name: string | null }
  | { type: "live"; tone: Tone }
  | { type: "tuner"; note: string | null; meter: number }
  | { type: "tempo"; bpm: number }
  | { type: "backup"; folder?: string; problem?: string }
  | ({ type: "guitars" } & Guitars)
  | ({ type: "stage"; n: number } & StageMove)
  | ({ type: "history" } & HistorySummary)
  | { type: "gigs"; gigs: GigSummary[]; active: string | null }
  | ChatEvent
  | TalkEvent
  | LevelMatchEvent
  | { type: "footswitch" | "remote" | "midi" | "lock" };

export interface TweakChange {
  effect: number; // 1-based chain number
  knob?: string;
  value?: number;
  on?: boolean;
}

export class ApiError extends Error {}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(data.error ?? `The daemon answered ${res.status}`);
  return data as T;
}

export const api = {
  status: () => call<Status>("GET", "/api/status"),
  /** Switch the app to the other pedal; the daemon restarts its pedal side on the same address. */
  github: () => call<GitHubStatus>("GET", "/api/github"),
  githubSignIn: () => call<{ code: string; url: string }>("POST", "/api/github/sign-in"),
  githubToken: (token: string) => call<GitHubStatus>("PUT", "/api/github", { token }),
  githubSignOut: () => call<GitHubStatus>("POST", "/api/github/sign-out"),
  githubSend: () => call<SyncResult>("POST", "/api/github/send"),
  githubGet: () => call<SyncResult>("POST", "/api/github/get"),
  setMode: (pedal: string) => call<{ mode: string; name: string; restarting: boolean }>("POST", "/api/mode", { pedal }),
  live: () => call<Tone>("GET", "/api/live"),
  patch: (slot: number) => call<Tone>("GET", `/api/patches/${slot}`),
  select: (slot: number) => call<{ slot: number; name: string }>("POST", `/api/patches/${slot}/select`),
  audition: (req: { tone?: Tone; slot?: number }) => call<Tone>("POST", "/api/audition", req),
  play: (tone: Tone) => call<Tone>("POST", "/api/play", { tone }),
  morph: (to: Tone, seconds: number) => call<Tone>("POST", "/api/morph", { to, seconds }),
  undo: () => call<Tone>("POST", "/api/undo"),
  redo: () => call<Tone>("POST", "/api/redo"),
  goTo: (entryId: number) => call<Tone>("POST", `/api/history/${entryId}/play`),
  effects: () => call<{ effects: EffectSummary[] }>("GET", "/api/effects"),
  gig: (id: string) => call<Gig>("GET", `/api/setlists/${id}`),
  backups: () => call<{ backups: Backup[]; folder: string | null }>("GET", "/api/backups"),
  restoreSlot: (backup: string, slot: number) =>
    call<{ slot: number; patch: string; saved_current: string }>("POST", "/api/backups/restore", { backup, slot }),
  lyrics: (song: string, artist?: string) =>
    call<LyricsHit>("GET", `/api/lyrics?${new URLSearchParams({ song, artist: artist ?? "" })}`),
  saveGig: (gig: Gig) => call<Gig>("PUT", `/api/setlists/${gig.id ?? "new"}`, gig),
  deleteGig: (id: string) => call<{ deleted: string }>("DELETE", `/api/setlists/${id}`),
  planGig: (id: string) => call<{ plan: PlanStep[] }>("POST", `/api/setlists/${id}/plan`),
  loadGig: (id: string) => call<{ written: PlanStep[]; backup: string }>("POST", `/api/setlists/${id}/load`),
  exportGig: (first: number, last: number, name: string) =>
    call<Gig>("GET", `/api/gigs/export?first_slot=${first}&last_slot=${last}&name=${encodeURIComponent(name)}`),
  tweak: (req: { changes?: TweakChange[]; volume?: number; name?: string }) => call<Tone>("POST", "/api/tweak", req),
  save: (slot: number, name: string | undefined, replace: boolean) =>
    call<{ saved: string; slot: number; kept?: string }>("POST", `/api/patches/${slot}/save`, { name, replace }),
  effect: (name: string) => call<EffectInfo>("GET", `/api/effects/${encodeURIComponent(name)}`),
  tuner: (on: boolean) => call<{ tuner: boolean }>("POST", "/api/tuner", { on }),
  /** Set one effect of the patch that's playing on or off (a chain number from 1, or a name).
   * With `slot`, only while the pedal is still on that slot. */
  stomp: (effect: number | string, on: boolean, slot?: number) =>
    call<Tone & { skipped?: string }>("POST", "/api/stomp", { effect, on, slot }),
  release: () => call<Status>("POST", "/api/release"),
  chat: () => call<ChatInfo>("GET", "/api/chat"),
  chatSend: (text: string) => call<{ sent: string }>("POST", "/api/chat", { text }),
  chatStop: () => call<ChatInfo>("POST", "/api/chat/stop"),
  chatNew: () => call<ChatInfo>("POST", "/api/chat/new"),
  chatTerminal: () => call<{ session: string | null }>("POST", "/api/chat/terminal"),
  talk: () => call<TalkInfo>("GET", "/api/talk"),
  /** The talk button (`pressed`), the mic, the stage view being open (`stage`: words go to it), or
   * words typed instead of said (`say`). */
  talkSet: (req: { pressed?: boolean; mic?: TalkInfo["mic"]; input?: string; stage?: boolean; say?: string; wake?: boolean }) =>
    call<TalkInfo>("POST", "/api/talk", req),
  /** A recording to turn into words. `ago`: seconds since it started; `wake`: heard hands free
   * (only "Hey Claude..." counts). */
  talkAudio: async (audio: Blob, opts: { ago?: number; wake?: boolean } = {}) => {
    const q = new URLSearchParams();
    if (opts.ago !== undefined) q.set("ago", opts.ago.toFixed(3));
    if (opts.wake) q.set("wake", "true");
    const res = await fetch(`/api/talk/audio${q.size ? `?${q}` : ""}`, { method: "POST", body: audio, headers: { "Content-Type": audio.type || "application/octet-stream" } });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(data.error ?? `The daemon answered ${res.status}`);
    return data as { text: string | null };
  },
  connect: () => call<Status>("POST", "/api/connect"),
  /** A song's recording, or null (from the list, so a song without one isn't a failed request). */
  track: async (key: string) => (await call<{ tracks: TrackInfo[] }>("GET", "/api/tracks")).tracks.find((t) => t.key === key) ?? null,
  trackUrl: (key: string, added?: number) => `/api/tracks/${key}/audio${added ? `?v=${Math.round(added)}` : ""}`,
  putTrack: async (key: string, file: File) => {
    const res = await fetch(`/api/tracks/${key}?name=${encodeURIComponent(file.name)}`, {
      method: "PUT", body: file, headers: { "Content-Type": file.type || "application/octet-stream" },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(data.error ?? `The daemon answered ${res.status}`);
    return data as TrackInfo;
  },
  guitars: () => call<Guitars>("GET", "/api/guitars"),
  stage: (move: StageMove) => call<{ sent: StageMove }>("POST", "/api/stage", move),
  stageState: (state: Record<string, unknown>) => call<{ ok: boolean }>("POST", "/api/stage/state", state),
  setGuitar: (slot: number, guitar: string) => call<Guitars>("PUT", `/api/guitars/${slot}`, { guitar }),
  remote: () => call<RemoteInfo>("GET", "/api/remote"),
  /** A phone pairing itself with the code shown on the computer (the daemon sets its cookie). */
  pair: (code: string, name: string) => call<{ paired: { id: string; name: string } }>("POST", "/api/pair", { code, name }),
  remoteSwitch: (on: boolean) => call<RemoteInfo>("POST", "/api/remote", { on }),
  remoteCode: () => call<RemoteInfo>("POST", "/api/remote/code"),
  remoteForget: (id: string) => call<RemoteInfo>("DELETE", `/api/remote/devices/${id}`),
  deleteTrack: (key: string) => call<{ deleted: string }>("DELETE", `/api/tracks/${key}`),
  /** Songs changed on the pedal since the gig was loaded; and the panic button, putting them back. */
  checkGig: (id: string) => call<{ changed: GigChange[] }>("POST", `/api/setlists/${id}/check`),
  restoreGig: (id: string) => call<{ restored: GigChange[]; backup: string | null }>("POST", `/api/setlists/${id}/restore`),
  /** Level match. Never fails on a daemon that has it: `available` and `problem` say why not. */
  levelMatch: () => call<LevelMatch>("GET", "/api/levelmatch"),
  lmDevices: () => call<LmDevices>("GET", "/api/levelmatch/devices"),
  lmRig: (req: LmRigRequest) => call<LevelMatch>("PUT", "/api/levelmatch/rig", req),
  lmQueue: (req: LmQueueRequest) => call<LevelMatch>("POST", "/api/levelmatch/queue", req),
  lmDecisions: (since = 0, patch = "") =>
    call<{ now: number; decisions: (LmDecision & { patch: string; name: string; song: string })[] }>(
      "GET", `/api/levelmatch/decisions?${new URLSearchParams({ since: String(since), patch })}`),
  lmPatch: (id: string) => call<LmPatch>("GET", `/api/levelmatch/patches/${encodeURIComponent(id)}`),
  lmSetPatch: (id: string, req: LmPatchRequest) => call<LmPatch>("PUT", `/api/levelmatch/patches/${encodeURIComponent(id)}`, req),
  lmProbe: () => call<LmJob>("POST", "/api/levelmatch/probe", {}),
  lmHiz: () => call<LmJob>("POST", "/api/levelmatch/hiz", {}),
  lmTone: () => call<LmJob>("POST", "/api/levelmatch/tone", {}),
  lmCalibrate: (req: LmCalibrateRequest = {}) => call<LmJob>("POST", "/api/levelmatch/calibrate", req),
  lmRecord: (req: LmRecordRequest) => call<LmJob>("POST", "/api/levelmatch/record", req),
  lmRecordAll: (req: LmRecordAllRequest = {}) => call<LmRecordAllJob>("POST", "/api/levelmatch/record_all", req),
  lmRecordAllSkip: () => call<{ job: LmRecordAllJob }>("POST", "/api/levelmatch/record_all/skip", {}),
  lmRecordAllRedo: () => call<{ job: LmRecordAllJob }>("POST", "/api/levelmatch/record_all/redo", {}),
  lmMeasure: (id: string, req: LmMeasureRequest = {}) => call<LmJob>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/measure`, req),
  lmListen: (id: string, req: LmListenRequest = {}) => call<LmJob>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/listen`, req),
  lmNote: (id: string, req: { text: string; kind?: LmNoteKind; version?: number | null }) =>
    call<LmNote>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/notes`, req),
  lmDecide: (id: string, req: { decision: LmDecisionKind; version?: number | null; text?: string }) =>
    call<LmPatch>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/decision`, req),
  lmLabelVersion: (id: string, n: number, req: LmLabelRequest) =>
    call<LmPatch>("PUT", `/api/levelmatch/patches/${encodeURIComponent(id)}/versions/${n}`, req),
  lmSave: (id: string, req: { slot?: number; replace?: boolean } = {}) =>
    call<LmSaved>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/save`, req),
  /** Write an Empty patch over the scratch slot after a job found a leftover there. The old patch is kept in a file. */
  lmClearScratch: () => call<{ cleared: number; kept?: string }>("POST", "/api/levelmatch/scratch/clear", {}),
  lmJob: () => call<LmJobState>("GET", "/api/levelmatch/job"),
  /** End the running job. `keep`: a recording ends and is kept; any other job ends with "stopped". */
  lmStop: (keep = true) => call<{ job: LmJob | null }>("POST", "/api/levelmatch/job/stop", { keep }),
  lmWave: (id: string, q: { version?: number; listen?: number; columns: number }) =>
    call<LmWave>("GET", `/api/levelmatch/patches/${encodeURIComponent(id)}/wave?${new URLSearchParams(
      Object.entries(q).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))}`),
  lmSpectrum: (id: string, versions?: number[]) =>
    call<LmSpectrum>("GET", `/api/levelmatch/patches/${encodeURIComponent(id)}/spectrum${versions?.length ? `?versions=${versions.join(",")}` : ""}`),
  /** Version n's take through the pedal, as WAV for an <audio> element. `at` (the measure's measured_at)
   * gives a new take a new URL, because a measure again writes over the same file. */
  lmTakeUrl: (id: string, n: number, at: number) =>
    `/api/levelmatch/patches/${encodeURIComponent(id)}/versions/${n}/take?at=${Math.round(at * 1000)}`,
  /** Listen n's take, as WAV for an <audio> element. */
  lmListenUrl: (id: string, n: number, at: number) =>
    `/api/levelmatch/patches/${encodeURIComponent(id)}/listens/${n}/take?at=${Math.round(at * 1000)}`,
  /** The patch's whole DI clip, as WAV for an <audio> element. The clip's name and recorded_at give a new DI a new URL. */
  lmDiUrl: (id: string, clip: LmClip) =>
    `/api/levelmatch/patches/${encodeURIComponent(id)}/di?${new URLSearchParams({ clip: clip.name, at: String(Math.round(clip.recorded_at * 1000)) })}`,
};

let allEffects: Promise<EffectSummary[]> | null = null;
/** Every effect the pedal has (fetched once). */
export function effectList(): Promise<EffectSummary[]> {
  allEffects ??= api.effects().then((r) => r.effects, (err) => { allEffects = null; throw err; });
  return allEffects;
}

/** Effect details never change, so each is fetched once. */
const effects = new Map<string, Promise<EffectInfo>>();
export function effectInfo(name: string): Promise<EffectInfo> {
  if (!effects.has(name)) {
    effects.set(name, api.effect(name).catch((err) => { effects.delete(name); throw err; }));
  }
  return effects.get(name)!;
}

/** The pedal's screen text for a stored knob value, from the effect's display rule. */
export function shownText(param: Param | undefined, raw: number): string {
  const rule = param?.shown_as;
  if (rule?.options) return rule.options[raw] ?? String(raw);
  if (rule?.offset !== undefined) return String(raw + rule.offset);
  return String(raw);
}

/** Live events. Reconnects by itself (the daemon may restart). */
export function subscribe(onEvent: (e: PedalEvent) => void, onOpen: (open: boolean) => void): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  let retry: number | undefined;
  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/api/events`);
    ws.onopen = () => onOpen(true);
    ws.onmessage = (m) => onEvent(JSON.parse(m.data));
    ws.onclose = () => {
      onOpen(false);
      if (!stopped) retry = window.setTimeout(open, 1500);
    };
  };
  open();
  return () => {
    stopped = true;
    window.clearTimeout(retry);
    ws?.close();
  };
}
