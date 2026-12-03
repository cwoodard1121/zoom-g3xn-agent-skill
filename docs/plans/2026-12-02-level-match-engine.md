# Plan: level match engine and the Levels screen (#9)

Spec: docs/specs/2026-12-02-level-match-engine-design.md

## How this plan runs

Two agents build it at the same time. Track A is the backend: `g3xn/*`, `tests/*`, `README.md`, `pyproject.toml`, `uv.lock`, `desktop/release.js`, `skills/zoom-g3xn/SKILL.md` and its checklist file. Track B is the frontend: `app/src/*` and its checklist file. No file belongs to both tracks. The spec's "Data and interfaces" section is the only contract between them. Neither track changes it. A track that finds a gap in the contract stops and asks.

Each track has its own worktree and branch, so two agents never share a git index.

| Track | Worktree | Branch | Its own checklist file |
|---|---|---|---|
| A | `C:\Users\camer\Desktop\aiprojects\zoom-levelmatch-a` | `feat/level-match-engine-a` | `docs/plans/2026-12-02-level-match-engine-a.md` |
| B | `C:\Users\camer\Desktop\aiprojects\zoom-levelmatch-b` | `feat/level-match-engine-b` | `docs/plans/2026-12-02-level-match-engine-b.md` |

The spec's section "Rules decided while Cameron was away" holds defaults Claude picked. The build uses them as written. Cameron can change any of them later.

The orchestrator does this before the tracks start, in `zoom-levelmatch` on `feat/level-match-engine`:

```
git add docs/specs/2026-12-02-level-match-engine-design.md docs/plans/2026-12-02-level-match-engine.md docs/research/level-match-trial.md
git commit -m "docs(levelmatch): spec and plan for the level match engine (#9)"
git worktree add ../zoom-levelmatch-a -b feat/level-match-engine-a feat/level-match-engine
git worktree add ../zoom-levelmatch-b -b feat/level-match-engine-b feat/level-match-engine
cd ../zoom-levelmatch-b/app && npm ci
```

After both tracks finish, the orchestrator merges `feat/level-match-engine-a` and then `feat/level-match-engine-b` into `feat/level-match-engine`, and runs the Verification below there.

This plan file stays as it is while the tracks run. Each track copies the interface checklist's block titles into its own checklist file, ticks its side there, and writes its deviations there. Neither track edits this file or the other track's checklist file.

Every commit stages files by explicit path only, for example `git add g3xn/sound.py tests/test_sound.py`. Never `git add -A`, `git add .` or `git commit -a`.

Neither track touches the real pedal, a MIDI port or an audio device. Every test runs on `VirtualPedal`, `SimLoop` and a fake `sounddevice` module.

The worktrees have no `.venv`. From a worktree root, Python is `../zoom/.venv/Scripts/python.exe`. The plan writes it as `PY`.

```
PY=../zoom/.venv/Scripts/python.exe
$PY -m unittest discover -s tests -p test_sound.py      # one file
$PY -m unittest discover -s tests                        # everything
```

Baseline on 2026-12-02: `Ran 113 tests`, `OK (skipped=2)`. `cd app && npm run build` ends with `✓ built in 0.6s` (the time varies).

## File structure

| File | Track | Change |
|---|---|---|
| `g3xn/sound.py` | A | New. Analysis in numpy only: loudness, VU, peak, crest, clipping, alignment, drift, squash, response, null, EQ bands, spectrum, envelopes, PNG pictures |
| `g3xn/audio.py` | A | New. 24-bit WAV, WASAPI devices by name, left-channel playback, `TakeGate`, `SoundCard`, `SimLoop` with an optional Hi-Z channel, `installed()` |
| `g3xn/levelmatch.py` | A | New. The session, the rig setup, the queue, the plan steps, versions, notes, decisions, and the jobs (the Hi-Z gain included) |
| `g3xn/daemon.py` | A | `PedalWorker.watch` and `unwatch`, the `/api/levelmatch` routes, the `levelmatch` event, the new kwargs, the mode-switch refusal, the lifespan close, `app_builder` and `pedal_factory` wiring |
| `g3xn/service.py` | A | `effect_in` (moved from `daemon._effect_in`) and `write_patch` |
| `g3xn/sim.py` | A | `VirtualPedal.press(position, echo=False)` |
| `g3xn/mcp_server.py` | A | Thirteen `level_match_*` tools and the INSTRUCTIONS paragraph |
| `g3xn/chat.py` | A | The level match lines in `SYSTEM_PROMPT` (A7 item 5) |
| `pyproject.toml` | A | The `levelmatch` extra |
| `uv.lock` | A | `uv lock` after the new extra |
| `desktop/release.js` | A | Keeps numpy and sounddevice with its PortAudio DLL in the frozen daemon. The prerequisite comment names the `levelmatch` extra |
| `docs/plans/2026-12-02-level-match-engine-a.md` | A | New. Track A's tick boxes and deviations |
| `docs/plans/2026-12-02-level-match-engine-b.md` | B | New. Track B's tick boxes and deviations |
| `skills/zoom-g3xn/SKILL.md` | A | Level match lines in the tool table |
| `README.md` | A | A "Level match (optional)" section |
| `tests/lm_fixtures.py` | A | New. A temporary backup folder, a gig, synthetic DIs, process functions, a started `PedalWorker` |
| `tests/test_sound.py` | A | New. 17 tests |
| `tests/test_audio.py` | A | New. 22 tests |
| `tests/test_levelmatch_hooks.py` | A | New. 9 tests |
| `tests/test_levelmatch.py` | A | New. 57 tests |
| `tests/test_levelmatch_daemon.py` | A | New. 21 tests |
| `tests/test_levelmatch_mcp.py` | A | New. 9 tests |
| `app/src/api.ts` | B | The `Lm*` types, `LevelMatchEvent`, the `api.lm*` calls |
| `app/src/pedal.tsx` | B | `State.levelmatch` and its reducer case, `lmInstalled` read on each link, an error toast on a failed job |
| `app/src/App.tsx` | B | The "Levels" rail link, shown only when `lmInstalled`, and the view |
| `app/src/views/LevelMatch.tsx` | B | New. The page, the start panel and the queue |
| `app/src/components/LevelRig.tsx` | B | New. The setup switch, cable buttons or the split line with Hi-Z gain, devices, readouts, probe, calibrate, the job line, the live meter |
| `app/src/components/LevelPatch.tsx` | B | New. Plan checklist, actions, the marks as they land, metrics, versions, notes, decision bar |
| `app/src/components/WaveView.tsx` | B | New. The waveform canvas |
| `app/src/components/SpectrumView.tsx` | B | New. The spectrum canvas |
| `app/src/components/ClaudeStrip.tsx` | B | Read-only level match tools in `LOOKS`, labels in `describe` |
| `app/src/styles.css` | B | The `lm-` classes and their 760 px rules |

## Interface checklist

Each block names the spec type, the errors, the Track A test and the Track B caller. Track A ticks the block in its checklist file, and Track B in its own. A block is done when both files tick it. Type names are the spec's.

```
GET /api/levelmatch
  reply    LevelMatch (never fails: available=false and problem say why; installed: numpy and sounddevice import)
  A        lm_state; RoutesTest.test_rig_and_cable, NoSoundTest.test_unavailable_and_job_refused,
           NoSoundTest.test_installed_without_sound, StoreTest.test_installed_is_only_the_imports
  B        api.levelMatch(); pedal.tsx reads installed at startup and on each link (an error reads as false),
           App.tsx shows the "Levels" rail link only when it is true; LevelMatch.tsx loads it on open, on link, on levelmatch.rev
```

```
GET /api/levelmatch/devices
  reply    {outputs: string[], inputs: string[], problem: string}
  A        lm_devices; AudioTest.test_soundcard_finds_devices_by_name_on_wasapi
  B        api.lmDevices(); LevelRig device pickers
```

```
PUT /api/levelmatch/rig
  body     {setup?: "swap" | "split", output?: string, input?: string, playback_gain_db?: number, cable?: "guitar" | "aux"}
  reply    LevelMatch (cable "split" on the split rig)
  errors   400 "playback gain is -20 to +20 dB" · 400 "the cable is guitar or aux"
           400 "Cameron sets the cable with Guitar in or Aux in" (cable with x-g3xn-source claude)
           400 "the rig setup is swap or split" · 400 "Cameron sets the rig setup on the Levels screen" (setup with claude)
           400 "the split rig has no cable to move" · 409 busy
           400 "the split rig takes its playback gain from the Hi-Z channel: measure the Hi-Z gain again"
               (playback_gain_db on the split rig, checked after setup applies)
  rules    a new setup clears calibrated_at and probed_at, sets offset_db 0 and the cable null;
           going to split sets playback_gain_db to -hiz_gain_db when hiz_at is set; back to swap keeps it;
           a refused body changes nothing
  A        lm_rig; RoutesTest.test_rig_and_cable, StoreTest.test_cable_and_rig_rules, StoreTest.test_setup_rules,
           SplitRoutesTest.test_setup_and_cable_routes
  B        api.lmRig(req); LevelRig One cable / Two channels, Guitar in / Aux in, device pickers
```

```
POST /api/levelmatch/queue
  body     {backup: string, gig?: string | null, reference_from?: number | null, first_own_slot?: number, replace?: boolean}
  reply    LevelMatch
  errors   400 "there's no backup folder %r" · 400 "no saved gig %r" · 409 work in the session · 409 busy · 503
  A        lm_queue; RoutesTest.test_queue_and_patch, StoreTest.test_queue_*
  B        api.lmQueue(req); LevelMatch.tsx start panel
```

```
GET /api/levelmatch/decisions?since=&patch=
  reply    {now: number, decisions: (LmDecision & {patch: string, name: string, song: string})[]}
  A        lm_decisions; StoreTest.test_decisions_since, ToolsTest.test_decide_and_decisions_read_back
  B        api.lmDecisions(since, patch) (exported, unused by the screen today)
```

```
GET /api/levelmatch/patches/{id}
  reply    LmPatch
  errors   400 "no patch %r in the walk-through"
  A        lm_patch; RoutesTest.test_queue_and_patch
  B        api.lmPatch(id); LevelPatch loads it on id and levelmatch.rev
```

```
PUT /api/levelmatch/patches/{id}
  body     {song?, clip?: string | null, start_s?, seconds?, stomp_effects?: string[], stomps?: LmStomp[], target_slot?: number | null, current?: boolean}
  reply    LmPatch
  errors   400 no such patch / clip / effect, scratch slot, "slot 1 is for the reference (UTB)",
           "slot %d is already %s's" · 409 busy on this patch
  rules    a split clip's marks become the stomps directly; stomp_effects works on swap clips only;
           a split clip's mark effects are checked against the patch's newest version (ref: its approved version),
           every other effect against v1
  A        lm_set_patch; StoreTest.test_set_patch_*
  B        api.lmSetPatch(id, req); queue click (current), clip, start, length, stomp effects (swap clips), target slot
```

```
POST /api/levelmatch/probe
  body     {}
  reply    LmJob (done.result: LmProbe, with marker_db on the swap rig, mute_db on the split rig)
  errors   400 no sound / no device · 409 cable, busy · 503
  rules    split, once loop_db is set: a dial check; a failed one clears calibrated_at and probed_at
           and flags the split clips recorded since rig.dial_at
  A        lm_probe; EngineTest.test_probe_passes_on_a_clean_loop, test_split_probe_checks_the_mute,
           test_dial_move_fails_the_dial_check
  B        api.lmProbe(); LevelRig Probe button, marker_db or mute_db readout while lm.last is a probe
```

```
POST /api/levelmatch/hiz
  body     {}
  reply    LmJob (done.result: LmHiz)
  errors   400 no sound / no device · 409 "the Hi-Z gain is for the split rig: switch the rig to two channels", busy · 503
  done     error "nothing came back through the Hi-Z channel: plug the aux into the Hi-Z channel, not the pedal"
  rules    a pass clears calibrated_at, loop_db and dial_at; a move of hiz_gain_db over 0.5 dB flags every older split clip
  A        lm_hiz; EngineTest.test_hiz_gain_sets_the_playback_gain, test_hiz_with_the_aux_in_the_pedal_fails,
           test_hiz_gain_differs_by_level_fails, test_split_gates; RoutesTest.test_job_routes_check_before_starting,
           SplitRoutesTest.test_hiz_probe_record_calibrate_measure
  B        api.lmHiz(); LevelRig Hi-Z gain button with its hint, hiz_gain_db readout
```

```
POST /api/levelmatch/calibrate
  body     {clip?: string, start_s?: number, seconds?: number, solve?: "gain" | "offset"}
  reply    LmJob (done.result: LmCalibration; split: solve "offset", marker_db null)
  errors   400 no sound / no clip / playback too hot
           400 "the split rig takes its playback gain from the Hi-Z channel: use solve offset"
           400 "calibrate with solve gain first: the playback gain is not solved on this rig" (swap, calibrated_at null)
           409 cable, busy, "%s clipped while it was recorded: record it again", "measure the Hi-Z gain first",
           "%s was recorded on the %s rig: record it again, or switch the rig back",
           "record a DI on the %s rig first: calibrate plays one" (no clip named, none of the rig's setup, both rigs) · 503
  rules    swap: solve defaults to gain while calibrated_at is null, else offset; split: always offset;
           split loop_db only from a calibrate whose checks all pass; a failed dial check clears
           calibrated_at and probed_at and flags the split clips recorded since rig.dial_at
  A        lm_calibrate; EngineTest.test_calibrate_*, test_split_calibrate_solves_offset_and_stores_loop_db,
           test_dial_move_fails_the_dial_check, test_clip_from_the_other_rig_is_refused, test_split_gates
  B        api.lmCalibrate(req); LevelRig Calibrate with the Solve switch (swap only, locked to Gain while
           calibrated_at is null) and clip picker; disabled while lm.clips holds no clip of lm.rig.setup
```

```
POST /api/levelmatch/record
  body     {clip: string, song?: string, patch?: string, replace?: boolean, min_seconds?, quiet_seconds?, max_seconds?}
  reply    LmJob (done.result: LmClip, with setup, offset_db, noise_db, clipped, marks and problems)
  errors   400 bad or taken clip name, no such patch, "the split rig records a DI for one patch: send patch"
           409 cable, busy, "probe the loop first: the marker is not checked yet",
           "probe the loop first: the mute is not checked yet", "measure the Hi-Z gain first" · 503
  A        lm_record; EngineTest.test_record_di_logs_a_stomp_mark, test_record_needs_a_passed_probe, test_split_gates,
           test_split_record_mutes_the_patch_and_logs_real_stomps, test_noise_under_the_playing_is_a_problem
  B        api.lmRecord(req); LevelPatch Record DI, always with patch: id
```

```
POST /api/levelmatch/patches/{id}/measure
  body     {version?, from_version?, changes?: LmChange[], volume?, tone?: Tone, why?, start_s?, seconds?}
  reply    LmJob (done.result: LmVersion; deltas.vs_previous null when the version before used a clip of the other setup)
  errors   400 no such version / effect, "give one of version, from_version or tone", playback too hot
           409 cable, not calibrated, no DI, clipped DI, busy,
           "%s was recorded on the %s rig: record it again, or switch the rig back" · 503
  A        lm_measure; EngineTest.test_measure_*, test_new_version_*, test_stomps_*, test_clip_from_the_other_rig_is_refused
  B        api.lmMeasure(id, req); LevelPatch Play through vN
```

```
POST /api/levelmatch/patches/{id}/listen
  body     {version?: number, seconds?: number, quiet_seconds?: number}
  reply    LmJob (done.result: LmListen)
  errors   400 "listen is at most 240 s", no such version · 409 cable, busy,
           "Listen needs the guitar in the pedal: switch the rig to one cable" · 503
  A        lm_listen; EngineTest.test_listen_measures_live_playing, test_split_gates, SplitRoutesTest.test_setup_and_cable_routes
  B        api.lmListen(id, req); LevelPatch Listen, disabled on the split rig with the 409 text as its tooltip
```

```
POST /api/levelmatch/patches/{id}/notes
  body     {text: string, kind?: LmNoteKind, version?: number | null}
  reply    LmNote (source from x-g3xn-source)
  errors   400 no such patch, empty text, unknown kind
  A        lm_note; StoreTest.test_notes_and_decisions_record_their_source
  B        api.lmNote(id, req); not called by the screen (Claude's notes), shown in the feed
```

```
POST /api/levelmatch/patches/{id}/decision
  body     {decision: LmDecisionKind, version?: number | null, text?: string}
  reply    LmPatch
  errors   400 no such patch / version, a note without text, unknown decision,
           "quote what Cameron said in text" (approve or remove from claude without text)
           409 "%s is saved in slot %d" (remove while saved_slot is set)
  A        lm_decide; StoreTest.test_notes_and_decisions_record_their_source, test_deny_clears_approved,
           test_remove_refused_while_saved, test_claude_approve_needs_words
  B        api.lmDecide(id, req); decision bar Approve / Deny / Remove / Send note
```

```
POST /api/levelmatch/patches/{id}/save
  body     {slot?: number, replace?: boolean}
  reply    {saved: string, slot: number, kept?: string, patch: LmPatch}
  errors   400 "send the slot to replace" · 409 "approve a version of %s first", slot holds a patch, locked gig,
           busy, "save or remove %s first: slots follow the set order (or send slot)" · 503
  A        lm_save; EngineTest.test_save_writes_version_bytes_and_keeps_old, StoreTest.test_save_keeps_set_order,
           RoutesTest.test_notes_decisions_save
  B        api.lmSave(id, { slot, replace }); decision bar Save to slot N / Save over slot N, always with the slot shown
```

```
GET /api/levelmatch/job
  reply    {job: LmJob | null, last: LmDone | null}
  A        lm_job; RoutesTest.test_record_calibrate_measure_end_to_end
  B        api.lmJob() (exported; the screen uses events)
```

```
POST /api/levelmatch/job/stop
  body     {keep?: boolean}
  reply    {job: LmJob | null}
  A        lm_stop; EngineTest.test_stop_ends_a_job, RoutesTest.test_job_stop
  B        api.lmStop(keep); LevelRig Stop and keep / Cancel
```

```
GET /api/levelmatch/patches/{id}/wave?version=&listen=&columns=
  reply    LmWave
  errors   400 no such patch / version / listen, "columns is 100 to 4000"
  A        lm_wave; EngineTest.test_plots_and_wave_and_spectrum, RoutesTest.test_wave_and_spectrum_shapes
  B        api.lmWave(id, {version, listen, columns}); WaveView
```

```
GET /api/levelmatch/patches/{id}/spectrum?versions=1,3
  reply    LmSpectrum
  errors   400 no such patch / version, "%s v%d has no measure yet"
  A        lm_spectrum; same tests as /wave
  B        api.lmSpectrum(id, versions); SpectrumView
```

```
POST /api/mode (changed)
  errors   400 "level match is busy (%s): stop it before switching pedals" while a job runs
  A        set_mode; RoutesTest.test_mode_switch_refused_mid_job
  B        nothing new (the existing error toast shows it)
```

```
The pedal routes in spec Threads rule 9 (changed)
  errors   409 "level match is busy (%s): wait, or stop it first" while a probe, hiz, calibrate, record, measure or listen job runs
  A        _refuse_if_lm_busy; BusyRoutesTest, one test per route group
  B        nothing new (the existing error toast shows it)
```

```
event {"type": "levelmatch", "kind": "job" | "level" | "changed" | "done", ...}
  shapes   the spec's Event section; one "job" event on connect, after "gigs"
  rates    job at most 2/s, level 4/s from record and listen only
  level    db: RMS of the last 250 ms of raw input in dBFS · peak_db: highest raw sample of the last 250 ms in dBFS
           (both without offset) · recording: the gate is open · seconds: kept so far, 0 while waiting
           marks: LmMark[], the marks so far during a record (at_s 0 while waiting), [] during a listen
  A        LevelMatch._emit; RoutesTest.test_events_job_level_changed_done,
           EngineTest.test_split_record_mutes_the_patch_and_logs_real_stomps, SplitRoutesTest.test_hiz_probe_record_calibrate_measure
  B        LevelMatchEvent in PedalEvent; pedal.tsx State.levelmatch; error toast on done; LevelPatch lists the marks as they land
```

The 13 MCP tools follow. Every tool calls the daemon with `X-G3xn-Source: claude`. Without the app, every tool returns the `NO_APP` error (`NoAppTest.test_tools_need_the_app`). A tool with `wait=True` polls `GET /job` as the spec says.

```
MCP level_match_status(patch="")
  calls    GET /api/levelmatch, or GET /api/levelmatch/patches/{patch}
  returns  LevelMatch | LmPatch (rig.setup shows which rig)
  A        ToolsTest.test_status_and_setup, SplitToolsTest.test_hiz_and_status_show_the_split_rig
  B        ClaudeStrip LOOKS (shown as a look, no label)
```

```
MCP level_match_setup(backup="", gig="", output_device="", input_device="", playback_gain_db=None, replace=False)
  calls    PUT /rig when a rig field is given, then POST /queue when backup is given
  returns  LevelMatch
  note     no setup and no cable argument: no tool sets either; playback_gain_db is for the swap rig,
           and on the split rig the daemon's 400 comes back as {"error": ...}
  A        ToolsTest.test_status_and_setup, SplitToolsTest.test_hiz_and_status_show_the_split_rig
  B        ClaudeStrip describe: "Set up level match"
```

```
MCP level_match_patch(patch, song=None, clip=None, start_s=None, seconds=None, stomp_effects=None, stomps=None, target_slot=None, show=True)
  calls    PUT /patches/{patch} (show is current)
  returns  LmPatch
  A        ToolsTest.test_status_and_setup
  B        ClaudeStrip describe: "Set up level match"
```

```
MCP level_match_check(kind="calibrate", clip="", start_s=5.0, seconds=15.0, solve="", wait=True)
  calls    POST /probe or POST /calibrate
  returns  LmProbe | LmCalibration (LmJob without wait)
  A        ToolsTest.test_check_and_measure_wait_return_metrics_and_pngs
  B        ClaudeStrip describe: "Probe the loop" | "Calibrate"
```

```
MCP level_match_hiz(wait=True)
  calls    POST /hiz
  returns  LmHiz (LmJob without wait)
  note     docstring: "Start it only after Cameron says the aux is in the Hi-Z channel."
  A        SplitToolsTest.test_hiz_and_status_show_the_split_rig
  B        ClaudeStrip describe: "Measure the Hi-Z gain"
```

```
MCP level_match_record(clip, song="", patch="", replace=False, wait=False)
  calls    POST /record
  returns  LmJob, or LmClip with wait
  A        ToolsTest.test_record_and_job_wait
  B        ClaudeStrip describe: "Record DI <clip>"
```

```
MCP level_match_listen(patch, version=None, seconds=60.0, wait=True)
  calls    POST /patches/{patch}/listen
  returns  LmListen (LmJob without wait)
  A        ToolsTest.test_listen
  B        ClaudeStrip describe: "Listen to <patch>"
```

```
MCP level_match_measure(patch, version=None, from_version=None, changes=None, volume=None, tone=None, why="", start_s=None, seconds=None, wait=True)
  calls    POST /patches/{patch}/measure
  returns  LmVersion (LmJob without wait)
  A        ToolsTest.test_check_and_measure_wait_return_metrics_and_pngs
  B        ClaudeStrip describe: "Measure <patch> v<n>" | "Try a new version of <patch>"
```

```
MCP level_match_note(patch, text, kind="note", version=None)
  calls    POST /patches/{patch}/notes
  returns  LmNote
  A        ToolsTest.test_note_shows_on_the_patch
  B        ClaudeStrip describe: "Note on <patch>"
```

```
MCP level_match_decisions(since=0.0, patch="")
  calls    GET /decisions?since=&patch=
  returns  {now, decisions}
  A        ToolsTest.test_decide_and_decisions_read_back
  B        ClaudeStrip LOOKS (shown as a look, no label)
```

```
MCP level_match_decide(patch, decision, version=None, text="")
  calls    POST /patches/{patch}/decision
  returns  LmPatch
  A        ToolsTest.test_decide_and_decisions_read_back
  B        ClaudeStrip describe: "<Decision> <patch>"
```

```
MCP level_match_save(patch, slot=None, replace=False)
  calls    POST /patches/{patch}/save
  returns  {saved, slot, kept?, patch}
  A        ToolsTest.test_save
  B        ClaudeStrip describe: "Save <patch>", plus " in slot <n>" when slot is given
```

```
MCP level_match_job(wait=False, stop=False, keep=True)
  calls    GET /job, or POST /job/stop when stop
  returns  {job, last}; with wait it polls until job is null
  A        ToolsTest.test_record_and_job_wait
  B        ClaudeStrip LOOKS (shown as a look, no label)
```

## Track A: backend

Track A builds in this order. Each task ends with its own test file green and the earlier files still green.

### A1. Analysis on synthetic signals

Files: `g3xn/sound.py` (new), `tests/test_sound.py` (new).

Failing test first. `tests/test_sound.py` starts with `import pin_mode` and skips the class when numpy is missing. Every new test file in A2 to A7 skips its classes the same way. Its 17 tests, on 48 kHz synthetic signals made with `np.random.default_rng(1)`:

1. `test_known_gain_reads_as_that_gain`: 20 s of noise at -30 dBFS, and the same times `10**(6/20)`. Loudness, `vu_db` and `peak_db` differ by 6.00 ± 0.01. `levels(x, offset_db=3.0)` raises `peak_db` by 3.00 and leaves `peak_raw_db` as it is.
2. `test_sine_loudness_matches_bs1770`: a 1 kHz sine with peak 0.1 (-20 dBFS) reads -23.0 ± 0.1 LUFS.
3. `test_silence_reads_minus_99`: zeros read -99.0 loudness and (-99, -99) VU.
4. `test_vu_median_and_top`: 10 s at -30 dBFS then 10 s at -20 dBFS. The median sits between them and the top reads -20 ± 0.5.
5. `test_two_to_one_compressor_reads_slope_half`: 600 blocks of 4800 samples. Each block is noise at a level drawn from -40 to -10 dBFS. The take applies a gain of `-(level + 50) / 2` dB per block. `squash(sent, take)["slope"]` is 0.50 ± 0.03.
6. `test_squash_vs_empty_uses_baseline`: the same with `baseline=1.03` gives `vs_empty` 2.06 ± 0.12. Without a baseline, `vs_empty` is 1 / `slope`. Fewer than 20 playing blocks gives None.
7. `test_clipping_counts_samples`: a sine scaled so exactly 100 samples reach 0.999 or more gives `clipped == 100`.
8. `test_align_finds_known_delay_and_polarity`: 2 s of noise, then the same delayed by 3793 samples at half level with -80 dBFS noise. `align` returns 3793. The inverted copy also returns 3793.
9. `test_drift_both_directions`: 60 s of noise. `drift(ref, stretch(ref, 480))` is 480 ± 2, and with -480 it is -480 ± 2.
10. `test_stretch_removes_drift`: `drift(ref, stretch(stretch(ref, 480), -480))` is 0 ± 2.
11. `test_null_and_response_of_plain_gain`: take = 0.5 × DI. `null_db` is under -60. Every response band with energy reads -6.02 ± 0.05 with coherence over 0.99.
12. `test_eq_bands_shape_only`: the same take gives every octave band 0.00 ± 0.05.
13. `test_spectrum_peak_at_tone`: a 1 kHz sine peaks at index 34 (1016 Hz) of `SPECTRUM_HZ`, and the list has 61 values.
14. `test_envelope_columns_and_bounds`: `envelope(x, 500)` has 500 values in each list, with `min <= rms <= max` per column and values in -1..1.
15. `test_png_is_valid`: `write_png` of a 7 × 5 image starts with the PNG signature. IHDR says 5 wide and 7 high. The IDAT data decompresses to `7 * (1 + 3 * 5)` bytes.
16. `test_pictures_write_files`: `wave_picture` and `eq_picture` write PNG files of 1600 and 1200 pixels wide.
17. `test_drift_search_grows_with_length`: 240 s of noise stretched by 1440 samples (30 ms) reads 1440 ± 2 with the default `search_s`.

```
$PY -m unittest discover -s tests -p test_sound.py
ModuleNotFoundError: No module named 'g3xn.sound'
FAILED (errors=1)
```

Code outline for `g3xn/sound.py`. Module docstring in the house style, numpy imported at the top (only `levelmatch.py` loads this module, and lazily). Port the prototype formulas from `tools/levelmatch/measure.py`, `response.py` and `plot.py`, with these changes:

1. `k_weight(x)`: the BS.1770 biquads at 48 kHz in the frequency domain, padded by 1 s (the two biquads `K` in `tools/levelmatch/measure.py`). Any other rate raises `ValueError`.
2. `loudness(x)`: 400 ms blocks every 100 ms, gates -70 and relative -10, -99.0 when empty. Include the last full block.
3. `vu(x)`: 300 ms windows every 100 ms above -60 dBFS, (median, 95th percentile).
4. `levels(x, offset_db=0.0)`: the `LmLevels` dict. `loudness_lufs`, `vu_db`, `vu_top_db` and `peak_db` get `offset_db` added. `peak_raw_db` and `clipped` come from the raw samples. Rounded to 2 places.
5. `align(ref, rec, max_lag_s=0.3, min_lag_s=0.0)`: FFT cross-correlation of `|c|`. Negative lags read from the end of the circular result. It returns an int.
6. `drift(ref, rec, window_s=3.0, search_s=None)`: two-sided `align` of the first and last windows. `None` means `max(0.02, 0.00025 * len(ref) / RATE)`, so 240 s searches ± 60 ms. It returns end lag minus start lag. 0.0 when `len(ref) < 4 * window`.
7. `stretch(x, extra)`: `np.interp` onto `len(x) + extra` points.
8. `squash(sent, take, baseline=None)`: 100 ms blocks, mask `max(-50, p95 - 30)`, at least 20 blocks, `np.polyfit` degree 1. It returns `LmSquash` with `vs_empty = (baseline or 1.0) / slope`.
9. `null_db`, `response` (Welch N 8192, Hann, hop 2048, H1 and coherence, `THIRD_OCTAVES`), `eq_bands` (octave bands, overall level removed).
10. `spectrum(x)`: Welch N 16384, 50 % overlap, the mean power of the bins within c/2^(1/12)..c·2^(1/12) on `SPECTRUM_HZ`, in dB.
11. `envelope(x, columns)`: `np.array_split` into columns, min, max and RMS, rounded to 4 places.
12. `write_png(path, rgb)` from `plot.py`'s writer. `wave_picture(path, tracks, marks=())`: 1600 wide, 160 px per track, each track scaled to its own peak. Marks are 2 px lines, green for on and red for off. `eq_picture(path, curves)`: 1200 × 500, log x from 20 Hz over 3 decades, 60 dB span, grid every 10 dB.

```
$PY -m unittest discover -s tests -p test_sound.py
Ran 17 tests
OK
```

Commit, staged by path (`git add g3xn/sound.py tests/test_sound.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(levelmatch): loudness, squash and EQ analysis in numpy (#9)`

### A2. Audio: WAV files, devices, the gate and the fake loop

Files: `g3xn/audio.py` (new), `tests/test_audio.py` (new).

Failing test first. 22 tests:

1. `test_wav_round_trip_24_bit`: write then read a -6 dBFS sine. The header says mono, 48 kHz, 24-bit. Samples match within 1/8388607.
2. `test_wav_clips_at_full_scale`: a sample of 1.5 reads back as 1.0.
3. `test_read_wav_refuses_other_formats`: a 16-bit WAV raises `ValueError("... is not a mono 48 kHz 24-bit WAV")`.
4. `test_gate_waits_records_and_stops_on_quiet`: blocks of -80, then -20, then -80 dBFS with `min_seconds=1, quiet_seconds=0.5`. States go waiting, recording, done.
5. `test_gate_keeps_one_second_before`: the take starts 20 blocks (1 s) before the first loud block. Its trailing quiet is cut to 1 s. `clipped` counts the kept raw samples at or over 0.999.
6. `test_gate_stops_at_max`: constant -20 dBFS stops at `max_seconds`.
7. `test_soundcard_finds_devices_by_name_on_wasapi`: a fake module replaces `audio._sd`. It lists "BenQ GW2475H (Intel(R) Display Audio)" twice, on MME and on WASAPI. `find_device("BenQ", "output")` returns the WASAPI index. `devices()` lists only WASAPI names.
8. `test_soundcard_plays_left_channel_only`: `left_only(sig)` has shape `(n, 2)`, column 0 equal to `sig` and column 1 all zero.
9. `test_soundcard_unknown_device_is_a_value_error`: `find_device("Nope", "input")` raises `ValueError("there's no WASAPI input called 'Nope': plug it in or pick another")`.
10. `test_simloop_applies_process_and_delay`: `SimLoop(vp, process=lambda x, patch: x * 2, speed=50, delay_ms=79)`. In its `playrec` recording, `sound.align` finds 3792 ± 1 samples of delay after the lead. The level is +6.02 ± 0.05 dB.
11. `test_simloop_refuses_hot_playback`: a peak of 1.0 raises `ValueError` that starts "the playback peaks at".
12. `test_simloop_position_and_stop`: `position()` is None when idle and grows during `playrec` at `speed`. A set `stop` event ends it early.
13. `test_simloop_record_plays_the_guitar_through_the_patch`: `record(on_block)` calls `on_block(block, stamp)` with 2400-sample blocks of `guitar` processed through the virtual pedal's edit buffer, until `on_block` returns False.

Tests 14 to 18 run `SoundCard` on a fake `_sd` module. Its `Stream` reads and writes 2400-frame blocks. It loops output column 0 back to input channel 0 with a 3792-sample delay. Its `PortAudioError` is a plain exception class.

14. `test_soundcard_playrec_returns_the_delayed_signal`: `sound.align` finds 3792 ± 1 samples after the lead, at the same level ± 0.05 dB.
15. `test_soundcard_writes_nothing_on_the_right`: column 1 of every block written is all zero.
16. `test_soundcard_position_counts_blocks`: `position()` is None before `playrec`, and grows 0.05 s per block.
17. `test_soundcard_stop_ends_within_one_block`: a stop event set mid-signal ends `playrec` within one more block.
18. `test_soundcard_portaudio_error_is_plain_words`: a fake `PortAudioError` from `Stream` becomes a `ValueError` in plain words.
19. `test_find_device_reloads_the_list_once`: the fake lists no BenQ until `_terminate()` and `_initialize()` run. `find_device("BenQ", "output")` then finds it, after one reload.
20. `test_devices_without_portaudio_names_the_extra`: an `_sd` that raises `OSError` gives `problem` "it needs numpy and sounddevice: pip install g3xn[levelmatch]".
21. `test_simloop_split_rig_uses_the_hiz_channel`: `SimLoop(vp, hiz=lambda x: x * 2, speed=50)` with the virtual edit buffer at patch volume 0. `record` hands back the guitar at +6.02 ± 0.05 dB. `playrec` with `aux` "pedal" goes through `process`. With `aux` "hiz" it reads +6.02 ± 0.05 dB whatever the pedal plays.
22. `test_installed_needs_numpy_and_sounddevice`: `installed()` is true with the fake `_sd`. It is false when `_sd` raises `ImportError`, and false when it raises `OSError`.

```
$PY -m unittest discover -s tests -p test_audio.py
ModuleNotFoundError: No module named 'g3xn.audio'
FAILED (errors=1)
```

Code outline for `g3xn/audio.py`:

1. Constants `RATE = 48000`, `BLOCK = 2400`. No sounddevice or numpy import at module top. `_sd()` imports sounddevice inside, and `_np()` imports numpy. `_sd()` catches `(ImportError, OSError)`, because a missing PortAudio library raises `OSError`. Tests replace `audio._sd`.
2. `write_wav(path, x)` and `read_wav(path)`: the `wave` module plus numpy, 3-byte little-endian, scale 8388607, clip to full scale, make the folder.
3. `devices()`: `{"outputs", "inputs", "problem"}` from WASAPI devices only. An `ImportError` or `OSError` gives `problem = "it needs numpy and sounddevice: pip install g3xn[levelmatch]"`.
4. `find_device(name, kind)`: the first WASAPI device whose name contains `name` and has channels of that kind. When none matches and no stream is open, it calls `sd._terminate()` and `sd._initialize()` once and looks again. Else `ValueError` with the spec's text.
5. `left_only(sig)`: the two-column array.
6. `TakeGate(gate_db=-60, preroll_s=1.0, min_seconds=20, quiet_seconds=10, max_seconds=240, give_up_s=900)`: `feed(block)` returns "waiting", "recording" or "done". `take()` returns the samples with the pre-roll and 1 s of trailing quiet. `started` holds the index of the first kept sample in the stream, for mark times. `clipped` counts kept raw samples at or over 0.999.
7. `SoundCard(output, input)`: finds both devices in `__init__`, so a missing one raises ValueError at job start. `playrec(signal, lead=0.3, tail=1.0, stop=None)` refuses a peak over 0.99. It opens one `sd.Stream` at 48 kHz float32 with `BLOCK` frames. It writes `left_only` of the padded signal and keeps input channel 0. It counts frames for `position()`: seconds of the padded signal sent so far, lead included, None when idle. It ends on `stop` within one block. `record(on_block, stop=None)` opens an `sd.InputStream` and calls `on_block(block, time.perf_counter())` per block until it returns False. During `record`, `position()` is seconds since the stream started. Any `sd.PortAudioError` becomes `ValueError` in plain words. `close()` stops any stream. Tests 14 to 18 cover it on a fake `_sd`. The real BenQ and Rocksmith first meet it at the success check.
8. `SimLoop(device, process=None, guitar=None, speed=1.0, delay_ms=79.0, noise_db=-82.0)`: the same four methods. It walks the signal in `BLOCK` steps. Before each block it decodes `device.buffer` (the virtual edit buffer) and calls `process(block, patch)`. It delays by `delay_ms`, adds noise, and sleeps so `position()` advances at `speed` times real time. The default `process` scales by patch volume: `10 ** ((volume - 100) / 40)`, and patch volume 0 gives silence. It squashes 2:1 above -30 dBFS per block when a compressor is on. The compressors are Comp, OptComp, RackComp, GrayComp and LMT-76. The default `guitar` is 6 s of decaying noise bursts every 0.5 s, then silence.
9. `SimLoop` gains `hiz=None` and `aux="pedal"`. With `hiz` None it is the swap rig, as above. With `hiz` set it is the split rig. `record` hands back `hiz(guitar)` plus noise, because the guitar sits in the Hi-Z channel. `playrec` goes through the pedal (`process`) when `aux` is "pedal". It goes through `hiz` alone when `aux` is "hiz", because the pedal input is then empty. `aux` is a plain attribute that tests set.
10. `installed()`: True when `import numpy` works and `_sd()` returns a module. False on `ImportError` or `OSError`.

```
$PY -m unittest discover -s tests -p test_audio.py
Ran 22 tests
OK
```

Commit, staged by path (`git add g3xn/audio.py tests/test_audio.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(levelmatch): WAV files, WASAPI devices by name and a fake loop (#9)`

### A3. Pedal-side hooks

Files: `g3xn/daemon.py` (worker only), `g3xn/sim.py`, `g3xn/service.py`, `tests/test_levelmatch_hooks.py` (new), `tests/lm_fixtures.py` (new, `started_worker(vp)` helper).

Failing test first. 9 tests:

1. `test_press_flips_an_effect_like_a_footswitch`: `vp.press(0)` turns chain position 0 on in `vp.buffer`, autosaves it, and sends no echo.
2. `test_press_with_echo_sends_the_edit_echo`: `vp.press(0, echo=True)` makes `pedal.events()` return an `edit` event with `target 0`, `param 0`, `value 1`.
3. `test_watchers_run_between_jobs`: a watcher added with `worker.watch(fn)` gets at least 5 calls in 1 s while idle. Each call gets the pedal and a list of events.
4. `test_a_failing_watcher_is_dropped`: a watcher that raises `RuntimeError` is called once and then never again. The worker keeps running jobs.
5. `test_unwatch_stops_calls`.
6. `test_write_patch_keeps_hidden_knobs`: a patch with MS 1959 knob 8 at 1 goes through `service.write_patch`. It reads back with knob 8 still at 1.
7. `test_write_patch_refuses_a_full_slot_without_replace`: the canonical "slot %d holds %r..." text. With `replace=True` the old patch is in `vp.backup_root/replaced/`.
8. `test_effect_in_matches_like_stomp`: `service.effect_in(chain, "cho")` finds AnalogCho. A missing name raises `ValueError("this patch has no X (it has ...)")`.
9. `test_a_stomp_job_never_lands_off_the_scratch_slot`: with the pedal on slot 1, a worker job that runs `pedal.set_enabled(0, True)` raises `PedalError`. Slot 1's bytes stay the same.

```
$PY -m unittest discover -s tests -p test_levelmatch_hooks.py
AttributeError: 'VirtualPedal' object has no attribute 'press'
FAILED (errors=9)
```

Code outline:

1. `sim.py`: `press(position, echo=False)` flips `self.buffer.slots[position].enabled`, autosaves like `_apply_edit`, and with `echo` queues the `64 03 01` edit echo.
2. `daemon.py`: `PedalWorker.watchers = []`. `watch(fn)` and `unwatch(fn)` append and remove under a lock. In `_watch`, call the watchers first, right after `self.pedal.events()` returns. Stamp `time.perf_counter()` there and pass the events to each `fn(self.pedal, events)`. The existing handling (`live_view`, `_poll_current`) runs after them, so it never delays a marker read. A `PedalError` goes to the existing handler. Any other exception drops that watcher.
3. `service.py`: `effect_in(chain, which)` is the body of `daemon._effect_in`. `daemon._effect_in = service.effect_in` keeps old callers. `write_patch(pedal, patch, slot, replace=False)` runs `problems()`, `_keep_or_refuse` and `pedal.write`, and returns `{"written", "slot", "kept"?}`. `write_tone` builds the patch and calls it.

```
$PY -m unittest discover -s tests -p test_levelmatch_hooks.py
Ran 9 tests
OK
$PY -m unittest discover -s tests -p test_daemon.py
OK
```

Commit, staged by path (`git add g3xn/daemon.py g3xn/sim.py g3xn/service.py tests/test_levelmatch_hooks.py tests/lm_fixtures.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(levelmatch): worker watchers, a virtual footswitch and write_patch (#9)`

### A4. The session: queue, plan, notes and decisions

Files: `g3xn/levelmatch.py` (new), `tests/test_levelmatch.py` (new, class `StoreTest`), `tests/lm_fixtures.py`.

Fixtures in `tests/lm_fixtures.py`:

1. `backup_folder()`: a temporary folder of 150 `NNN_NAME.zptc` files. Slot 50 is `DEMO`. Slot 94 is `utb`, UTB's chain with MS 1959 knob 8 at 1. Slot 106 is `cant stop`. Slot 107 is `AYGBMG`: Comp (off), MS 1959, AnalogCho (off), patch volume 106. Slot 120 is `OTHER`. Every other slot is `Empty`.
2. `GIG = {"name": "HALOWEEN", "patches": [{"song": "Are You Gonna Be My Girl", "artist": "Jet", "from_slot": 107, "slot": 107}, {"song": "Can't Stop", "slot": 106}, {"song": "Ghost", "from_slot": 130}]}` (slot 130 is Empty). The first entry has both keys, the second only `slot`, the third only `from_slot`.
3. `synthetic_di(seconds)`: noise at block levels from -40 to -10 dBFS, peak under -6 dBFS.
4. `volume_gain(x, patch)`: `x * 10 ** ((patch.volume - 100) / 20)`. With Comp on it also squashes 2:1 above -50 dBFS per 100 ms block. With AnalogCho on it doubles the level.
5. `utb_pedal()`: a `VirtualPedal` with UTB's bytes in slot 1, current slot 1.

`lm_fixtures.py` imports numpy inside its functions only, so a test file that imports it still loads and skips without numpy. `started_worker(vp)`: a started `PedalWorker` on it, returned once `connection` is "connected" and every name is read. `fake_sd()` returns a fake sounddevice module with no devices, like the one in A2. `use_fake_sd(test)` puts it in `audio._sd` and puts the old one back on cleanup. Every class in `test_levelmatch.py`, `test_levelmatch_daemon.py` and `test_levelmatch_mcp.py` calls it in `setUp` or `setUpClass`. So `state()` reads `installed` from the fake, and no test loads PortAudio.

`StoreTest` uses `utb_pedal()`, `started_worker` and `sound=None` (the queue, notes and decisions need no sound).

Failing test first. 24 tests:

1. `test_queue_order_ref_gig_then_rest`: ids `["ref", "p107", "p106", "p120"]`, in set order. `ref` has `origin "pedal"`, `from_slot 1`.
2. `test_queue_skips_reference_source_and_demos`: no `p094`, no `p050`, and no Empty slot.
3. `test_queue_reports_skipped_gig_songs`: `source.skipped == ["Ghost"]`.
4. `test_queue_refuses_to_drop_work_without_replace`: after a decision on `p107`, a rebuild raises `PedalError` with "already has work in it". With `replace=True` it works. `old/<time>/session.json` and `old/<time>/versions/` exist. `di/` still holds its clips, and a `takes/001` folder made before the build stays in place.
5. `test_steps_and_status_follow_the_data`: the test builds patch dicts by hand and reads `_summary(p)`. With no calibration, a fresh patch has every step `todo`. A set `rig.calibrated_at` with passed checks turns `calibrate` done. Each other step turns `done` with its data: clip, v1 measure, proposal note, v2 measure, approve, save. A remove skips the rest. A patch with `approved` null and `saved_version` null has `save` todo.
6. `test_ref_starts_approved_and_saved`: `approved 1`, `saved_slot 1`, `saved_version 1`, steps `propose` and `versions` skipped.
7. `test_notes_and_decisions_record_their_source`.
8. `test_decisions_since`: only decisions after `since`, oldest first, with `patch`, `name` and `song`.
9. `test_set_patch_builds_stomps_from_marks`: a clip with marks `[{1.5, on}, {3.0, off}]` and `stomp_effects ["AnalogCho"]` gives two stomps. A clip whose `.json` says `setup "split"`, with marks `[{0.0, on, "AnalogCho"}, {2.0, on, "Comp"}]`, gives those two stomps directly. `stomp_effects ["MS 1959"]` then changes nothing.
10. `test_set_patch_refuses_unknown_effect_and_bad_slots`: an unknown effect, the scratch slot, `target_slot 1` on `p107` ("slot 1 is for the reference (UTB)"), and a slot `p106` already targets ("slot 3 is already p106's").
11. `test_cable_and_rig_rules`: a fresh rig has the spec's defaults. A new device name or playback gain clears `calibrated_at`. A new device name also clears `probed_at`. A cable other than guitar or aux is a `ValueError` ("the cable is guitar or aux"). A cable from source `claude` is a `ValueError` ("Cameron sets the cable with Guitar in or Aux in"). A new `LevelMatch` on the same folder has `cable` null.
12. `test_next_slot_is_lowest_empty_from_two`: with names `{1: "utb", 2: "Empty", 3: "X", 150: "Empty"}` it is 2. With 2 taken it is the next Empty, never 150.
13. `test_session_survives_a_restart`: a new `LevelMatch` on the same folder returns the same `state()`, except `cable`, which starts null.
14. `test_lists_existing_clips_and_writes_their_json`: a WAV dropped into `di/` without a `.json` is listed with its seconds and loudness. It has `offset_db` 0, `clipped` 0, `setup "swap"`, a `noise_db` and no problems. A `.json` appears.
15. `test_unavailable_without_sound_or_on_bass`: `sound=None` gives `available false` with "this virtual pedal has no sound". The `b1xfour` model gives "level match is for the G3Xn for now".
16. `test_queue_reads_from_slot_and_joins_a_shared_patch`: a gig with an extra `{"song": "Seven Nation Army", "from_slot": 107}` gives `p107` the song "Are You Gonna Be My Girl / Seven Nation Army", and the ids stay the same. An entry `{"song": "X", "from_slot": 120, "slot": 140}` queues `p120` in set order.
17. `test_set_patch_applies_fields_in_order`: a new `clip` resets `start_s` and `seconds` to 0 unless the body sets them. With `stomp_effects` set, a new `clip` rebuilds `stomps` from its marks. A body with both `stomp_effects` and `stomps` keeps the `stomps` given.
18. `test_deny_clears_approved`: approve v1 of `p107`, then deny v1. `approved` is null, the `approve` step is todo, and `save` raises "approve a version of p107 first".
19. `test_remove_refused_while_saved`: with `saved_slot` 2 on `p107`, `remove` raises "p107 is saved in slot 2".
20. `test_claude_approve_needs_words`: `approve` and `remove` from source `claude` with empty text raise "quote what Cameron said in text". With text they work.
21. `test_save_keeps_set_order`: approve v1 of `p106` while `p107` is neither saved nor removed. `save("p106")` raises "save or remove p107 first: slots follow the set order (or send slot)". `save("p106", slot=3)` works. `replace=True` without a slot raises "send the slot to replace". Then saving `p107` over slot 3 with `replace=True` clears `p106`'s `saved_slot` and `saved_version`.
22. `test_session_lock_keeps_every_note`: 8 threads add 50 notes each to `p107`. A new `LevelMatch` on the same folder holds all 400.
23. `test_setup_rules`: a fresh rig has `setup "swap"` and null `hiz_gain_db`, `hiz_at`, `loop_db` and `dial_at`. Setup "split" from the app clears `calibrated_at` and `probed_at`, sets `offset_db` 0, and `cable` reads "split". A cable in split is a `ValueError` ("the split rig has no cable to move"). So is `playback_gain_db` 3.0 in split ("the split rig takes its playback gain from the Hi-Z channel: measure the Hi-Z gain again"). A setup from source `claude` is a `ValueError` ("Cameron sets the rig setup on the Levels screen"). Setup "x" is a `ValueError` ("the rig setup is swap or split"). A new `LevelMatch` on the same folder keeps `setup "split"`. With `hiz_at` set and `hiz_gain_db` 6.0 in the session, going to split sets `playback_gain_db` -6.0. Back in swap, `cable` and `calibrated_at` are null, and `playback_gain_db` stays -6.0. From swap, a body with `setup "split"` and `playback_gain_db` 3.0 is the same `ValueError`, and the setup stays "swap". On the split rig the `calibrate` step stays todo with `calibrated_at` and passed checks until `hiz_at` is set too.
24. `test_installed_is_only_the_imports`: with the fixture's fake `_sd`, `installed` is true with `sound=None` and on the `b1xfour` model, while `available` is false. With an `_sd` that raises `ImportError`, `installed` is false and the rest of `state()` is unchanged. With the fake back, `installed` is true again.

```
$PY -m unittest discover -s tests -p test_levelmatch.py
ModuleNotFoundError: No module named 'g3xn.levelmatch'
FAILED (errors=1)
```

Code outline for `g3xn/levelmatch.py` (the store half):

1. Constants: `DI_NAME = "LM DI"`, `SETUPS = ("swap", "split")`, `MARKER = {"effect": "Gt GEQ 7", "on": False, "knobs": {"100": 24, "200": 24, "400": 24, "800": 24, "1.6k": 24, "3.2k": 24, "6.4k": 24, "VOL": 80}}`, `CLIP_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,59}$")`, `MATCH_LU = 1.0`, `HEAVY_SQUASH = 2.0`, `STOMP_POLL_SECONDS = 0.1`, `STOMP_EARLY_SECONDS = 0.02`, `LEAD_SECONDS = 0.3`, `TAIL_SECONDS = 1.0`, `NOISE_DB = -60.0`, `MUTE_DB = -40.0`, `DIAL_DB = 0.5`, `HIZ_SNR_DB = 30.0`, `HIZ_BACK_DB = 20.0`, `STEPS` (key, label) in the spec's order.
2. `LevelMatch.__init__(folder, model, submit, emit, watch=None, unwatch=None, sound=None, heard=None, names=None)` loads `session.json` or starts an empty session with the spec's fresh rig (`dial_at` null too). The cable always starts null. `model` is a `models.Model` or key.
3. `self._lock = threading.RLock()`. Every read for a reply, every change and every `_save()` holds it. Audio playback and pedal waits never hold it. `_save()` writes `session.json.<thread id>.tmp` and `os.replace`s it. Every change calls `_save()` then `_emit("changed", patch=...)`.
4. `build_queue(folder, gig=None, reference_from=94, first_own_slot=76, replace=False)`: reads `NNN_*.zptc` (the `check_backup.py` name rule). A song's backup slot is its `from_slot`, else its `slot`. A second song on the same backup slot joins the first patch's `song` as "A / B". A rebuild moves `session.json`, `versions/`, `plots/`, and the session's own `takes/<patch>/` and `takes/calibrate/` folders into `old/<time>/`. It leaves `di/` and the trial's `takes/001` and similar folders in place. It submits one pedal job that reads slot 1 for `ref`. It writes `versions/<id>/v1.zptc` for every item, and the `ref` approve decision.
5. Steps and status are computed in `_summary(p)` from the data, never stored. So are `vs_reference_lu`, `deltas.vs_reference`, `loudness_gap_lu`, the listen's `vs_reference_lu`, `reference` and problem 3. `_summary` and `patch()` work them out from the stored levels on each read. `reference` reads null while its clip's `setup` differs from `rig.setup`. On the split rig the `calibrate` step also needs `rig.hiz_at`. A running `hiz` job makes the `calibrate` step doing, as `probe` and `calibrate` jobs do.
6. `next_slot()` uses `names()`. `slot_for(pid, slot=None)` applies the spec's rule, with the set-order refusal and the replace-needs-slot rule.
7. `state()` builds `LevelMatch`. `available` and `problem` come from `sound`, the model and an `import numpy` check. `installed` comes from `audio.installed()` alone. `cable` reads "split" on the split rig.
8. `decide`: a deny of the approved version clears `approved`. `remove` refuses while `saved_slot` is set. From source `claude`, `approve` and `remove` need text.
9. `set_rig(source="app", **fields)`: `setup` first, with the spec's rules (route rule 2). `setup` is kept in `session.json`. The cable is not. `playback_gain_db` is checked after `setup` applies, and on the split rig it raises the spec's `ValueError`. The whole body is checked before any field changes, so a refused body changes nothing.
10. `set_patch`: a split clip's marks become `stomps` directly. `stomp_effects` builds stomps from swap clips only. A clip `.json` without `setup` reads as "swap". A split clip's mark effects go through `service.effect_in` on the chain of the patch's newest version. For `ref` that is its approved version. It is the chain a split DI plays. Every other effect named goes through `effect_in` on v1's chain.

```
$PY -m unittest discover -s tests -p test_levelmatch.py
Ran 24 tests
OK
```

Commit, staged by path (`git add g3xn/levelmatch.py tests/test_levelmatch.py tests/lm_fixtures.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(levelmatch): the walk-through session, queue and plan steps (#9)`

### A5. The jobs: record, probe, Hi-Z gain, calibrate, measure, listen, save

Files: `g3xn/levelmatch.py`, `tests/test_levelmatch.py` (class `EngineTest`), `tests/lm_fixtures.py`.

`EngineTest.setUp` builds a `VirtualPedal`, starts a real `PedalWorker` on it (`lm_fixtures.started_worker`), and makes `LevelMatch(tmp, "g3xn", worker.submit, events.append, worker.watch, worker.unwatch, sound=self.make_loop, names=lambda: dict(worker.names))`. `make_loop(o, i)` builds `SimLoop(vp, process=self.process, guitar=..., speed=self.speed, noise_db=self.noise_db, hiz=self.hiz, aux=self.aux)`, keeps it as `self.loop`, and returns it. `self.process` defaults to `volume_gain`, `self.speed` to 8, `self.noise_db` to -82, `self.hiz` to None and `self.aux` to "pedal". Tests that check timing use `speed=1` and clips of 2 to 3 s. `probe_first()` sets the cable to aux, runs a probe, waits for it, and sets the cable to guitar. Every swap test that records calls it first. `split_first()` sets `self.hiz` to `lambda x: x * 2 * self.dial`, where `self.dial` starts at 1. `volume_gain` is multiplied by `self.dial` too, so both channels share the dial. It sets the setup to split from the app and runs the Hi-Z gain with `self.aux = "hiz"`. Then it puts `self.aux` back to "pedal" and runs a probe. Every split test that records calls it first. `tearDown` stops the worker.

Failing test first. 33 tests:

1. `test_record_di_logs_a_stomp_mark`: speed 1, a 2.5 s guitar, `min_seconds=1, quiet_seconds=0.5`. The test waits for the job's `doing` to say "recording" and reads `self.loop.position()`. It converts that to clip seconds by subtracting `lm.gate.started / RATE` (the engine keeps the running gate as `self.gate`). Then it calls `vp.press(0)`. The clip has one mark, `on: true`, with no `effect`, within 0.5 s of that time. The clip has `setup "swap"`. `di/<clip>.wav` and `.json` exist. `level` events arrived, each with `db`, `peak_db`, `recording`, `seconds` and `marks`.
2. `test_record_refuses_aux_and_measure_refuses_guitar`: the two spec messages, as `PedalError`.
3. `test_probe_passes_on_a_clean_loop`: every probe check passes, `delay_ms` 79 ± 1, `marker_db` 0 ± 0.2, `mute_db` null, and `rig.probed_at` is set. Every check has `kind "probe"`. Afterwards the marker is off in the virtual edit buffer.
4. `test_calibrate_solves_gain_and_checks_marker`: with a process of -1 dB, `solve gain` sets `playback_gain_db` 1.0 ± 0.1 and `offset_db` 0. `marker_db` is 0 ± 0.2. Every check passes and has `kind "calibrate"`. `baseline_slope` is 1.00 ± 0.03.
5. `test_calibrate_offset_keeps_gain`: a second calibrate with the process at -4 dB keeps the gain and sets `offset_db` 3.0 ± 0.1.
6. `test_measure_v1_reads_patch_gain`: `p107` v1 at volume 106 reads `vs_di.level_db` +6.0 ± 0.2.
7. `test_new_version_from_changes_keeps_hidden_knobs`: `from_version=1, volume=100` makes v2 with `changed ["Patch volume 106 → 100"]`, and `deltas.vs_previous.loudness_lu` -6.0 ± 0.2. v2's `.zptc` equals v1's bytes except the volume.
8. `test_compressor_reads_as_squash`: a version with Comp on reads `squash.slope` 0.5 ± 0.05.
9. `test_stomps_replay_on_time_and_reset`: speed 1, a 3 s clip, `stomps [{at_s: 1.0, effect: "AnalogCho", on: true}]`. `landed_s` is within 0.3 of 1.0. After the job the virtual edit buffer has AnalogCho off.
10. `test_clipping_is_a_problem`: a +40 dB process gives `clipped > 0`, the clipping problem text, and `squash` null.
11. `test_reference_and_gap`: measuring `ref` v1 (approved) sets `reference`. Measuring a `ref` v2 that nobody approved leaves `reference` unchanged. A later `p107` measure has `vs_reference_lu` and `loudness_gap_lu`. After an approve of `ref` v2, `p107`'s `vs_reference_lu` changes on read, with no new measure. Neither number is in `session.json`.
12. `test_listen_measures_live_playing`: cable guitar, `listen` returns `LmListen` with levels and `vs_reference_lu`.
13. `test_save_writes_version_bytes_and_keeps_old`: approve v2, save to 2. `read_raw(2)` matches v2's file with `same_patch_bytes`. The pedal's current slot is 2 afterwards. Saving to a slot that holds a patch without `replace` raises the canonical text. With `replace` the old patch is kept.
14. `test_stop_ends_a_job`: a long listen stopped with `keep=False` ends with error "stopped". A recording stopped with `keep=True` keeps the clip. A measure stopped mid-take after an AnalogCho stomp leaves AnalogCho off in the virtual edit buffer (the reset runs in `finally`).
15. `test_busy_refuses_a_second_job`: "level match is busy (...): wait, or stop it first". `save` during a listen raises the same busy text.
16. `test_plots_and_wave_and_spectrum`: the PNG paths exist. `wave(pid, version=1, columns=500)` has 500 columns in `di` and `take`, and its `seconds` equals the measure's excerpt. `spectrum(pid)` has curves "DI", "v1", "Reference" of 61 values. `spectrum(pid, versions=[2])` on a version with no measure raises "p107 v2 has no measure yet".
17. `test_record_needs_a_passed_probe`: before any probe, `record` raises "probe the loop first: the marker is not checked yet".
18. `test_record_ends_when_the_scratch_slot_changes`: speed 1. Mid-take the test switches `vp` to slot 1 with `vp.stomp` (a footswitch patch change). The clip ends at most 0.5 s before that moment, and its `problems` has "the pedal left the scratch slot at". A second take, where the test calls `vp.turn_knob(0, 0, 30)` mid-take, ends the same way with "the scratch slot changed at".
19. `test_clipped_di_is_flagged_and_refused`: a +40 dB guitar gives a clip with `clipped > 0` and the "the DI clipped" problem. `calibrate` and `measure` with that clip raise "clipped while it was recorded: record it again".
20. `test_clip_offset_keeps_levels_across_the_dial`: the process ends in a `dial` gain the test sets, so it acts on the DI and the return alike. Record clip A at dial 0 dB, calibrate gain, measure `p107` v1. Set the dial to -4 dB, calibrate offset (`offset_db` 4.0 ± 0.1), record clip B (`offset_db` 4.0). Measure `p107` v1 with clip B: `vs_di.level_db` +6.0 ± 0.2, and `loudness_lufs` within 0.2 of the clip A measure. Set the dial to -8 dB, record clip C, calibrate offset. Clip C has "recorded at an unknown monitor dial: record it again". Clip A does not.
21. `test_switching_patch_mid_measure_skips_stomps`: speed 1, a 3 s clip, a stomp at 2.0 s. At 1.0 s the test switches `vp` to slot 1 with `vp.stomp`. The stomp has `landed_s` null, the measure has problem 6, and slot 1's bytes stay the same.
22. `test_push_is_read_back`: `vp.live_edits_work = False`. Measure v1, then a v2 with one knob changed. The virtual edit buffer equals v2 (`same_sound`) when the take starts.
23. `test_scratch_change_mid_take_is_problem_7`: speed 1. Mid-take the test calls `vp.press(2)` (AnalogCho). The measure has "the scratch slot changed during the take: measure again".

Tests 24 to 33 cover the split rig and the noise check. They use `self.hiz`, `self.aux` and `split_first()`. The p107 chain is Comp at position 0, MS 1959 at 1 and AnalogCho at 2.

24. `test_split_gates`: with the setup at split and no Hi-Z gain yet, `record("x")` without `pid` raises "the split rig records a DI for one patch: send patch". `record("x", pid="p107")` before a probe raises "probe the loop first: the mute is not checked yet". After a probe it raises "measure the Hi-Z gain first", and so does `calibrate()`. `calibrate(solve="gain")` raises "the split rig takes its playback gain from the Hi-Z channel: use solve offset". `listen("p107")` raises "Listen needs the guitar in the pedal: switch the rig to one cable". The probe starts with no cable said. Back on the swap rig, `hiz()` raises "the Hi-Z gain is for the split rig: switch the rig to two channels". The 409 refusals are `PedalError`, and the 400 ones are `ValueError`.
25. `test_split_probe_checks_the_mute`: on the split rig the probe passes with the checks delay, gain, echo, clipping and mute, and no marker check. `marker_db` is null and `mute_db` is under -40. Afterwards the virtual edit buffer holds the Empty patch at patch volume 100. With a process that ignores patch volume, `mute_db` is 0 ± 0.2, the mute check fails, and `probed_at` stays null.
26. `test_hiz_gain_sets_the_playback_gain`: split, `self.aux = "hiz"`. The result has `gain_db` 6.02 ± 0.1, and the checks gain, clipping and snr pass with `kind "hiz"`. `rig.hiz_gain_db` is 6.02 ± 0.1, `playback_gain_db` -6.02 ± 0.1, `hiz_at` set, `calibrated_at`, `loop_db` and `dial_at` null. During the job the virtual edit buffer has patch volume 0.
27. `test_hiz_with_the_aux_in_the_pedal_fails`: split, `self.aux = "pedal"`. The job ends with the error "nothing came back through the Hi-Z channel: plug the aux into the Hi-Z channel, not the pedal". `hiz_at` stays null.
28. `test_hiz_gain_differs_by_level_fails`: a `self.hiz` that squashes 2:1 above -30 dBFS. The gain check fails and `passed` is false. `hiz_at`, `hiz_gain_db` and `playback_gain_db` keep their old values.
29. `test_split_record_mutes_the_patch_and_logs_real_stomps`: speed 1, `split_first()`. The guitar is 3 s of silence, then 2.5 s of strum. `record("aygbmg-split", pid="p107", min_seconds=1, quiet_seconds=0.5)`. While it waits, the virtual edit buffer holds p107 v1's chain at patch volume 0. At 0.5 s into the stream, before the kept audio starts, the test calls `vp.press(2)` (AnalogCho on). Mid-take it calls `vp.press(0)` (Comp on). The clip has `setup "split"`, `offset_db` 0 and two marks. The first is `{at_s: 0, on: true, effect: "AnalogCho"}`. The second is Comp on, within 0.5 s of its press. No "scratch slot changed" problem cuts the take short. `p107.stomps` equals the marks as `LmStomp`s. The last `level` event's `marks` holds both.
30. `test_noise_under_the_playing_is_a_problem`: swap. `probe_first()` runs at the default noise. Then the test sets `self.noise_db = -50` and records with `max_seconds=8`. The clip's `noise_db` is -50 ± 3, and its problems hold "the DI has -50 dBFS of noise under the playing: check the pedal's mixer channel is silent and no Windows sound plays". With the default -82, `noise_db` is under -60 and there is no noise problem.
31. `test_clip_from_the_other_rig_is_refused`: on the swap rig, record clip A, calibrate, and measure `ref` v1 with clip A. `reference` is set. Switch to split with `split_first()`. `reference` reads null. No split clip exists yet. `calibrate(clip="a")` still raises the `PedalError` "a was recorded on the swap rig: record it again, or switch the rig back". The test records split clip B for `ref` and calibrates with it, so `calibrated_at` is set. Then it sets `p107`'s clip to A. A measure of `p107` raises the same "a was recorded on the swap rig" text. Back on the swap rig (setup "swap" from the app, then cable aux), `playback_gain_db` is still -6.02 ± 0.1. `calibrate(clip="a", solve="offset")` raises the `ValueError` "calibrate with solve gain first: the playback gain is not solved on this rig". `calibrate(clip="a")` solves the gain, `playback_gain_db` reads 0 ± 0.1, and `reference` is set again.
32. `test_split_calibrate_solves_offset_and_stores_loop_db`: `split_first()`. Before any split clip exists, `calibrate()` raises the `PedalError` "record a DI on the split rig first: calibrate plays one". Then the test records clip B for `p107`. A first calibrate with a process 40 dB hotter fails its clipping check, and `rig.loop_db` stays null. With the process back, `calibrate()` has `solve "offset"`. `playback_gain_db` stays -6.02 ± 0.1. `offset_db` is 6.02 ± 0.1 and `rig.loop_db` 0 ± 0.1. `rig.dial_at` is set. `marker_db` is null, and there is no marker check and no dial check. The `calibrate` step is done. A measure of `p107` v1 (volume 106) reads `vs_di.level_db` +6.0 ± 0.2.
33. `test_dial_move_fails_the_dial_check`: after the steps of test 32, `self.dial` goes to `10 ** (-3 / 20)`. The probe still stands, so the test records clip C for `p106`. The next calibrate, with clip C, has a failed `dial` check with "the monitor dial moved by -3.0 dB since the Hi-Z gain: put it back, or measure the Hi-Z gain again and record the DIs again". `calibrated_at` and `probed_at` are null. Clip C has "recorded at an unknown monitor dial: record it again", and clip B does not. `record` now raises "probe the loop first: the mute is not checked yet". A probe carries the same failed dial check, and `probed_at` stays null. With `self.dial` back at 1, a probe and a calibrate with clip B pass their dial checks. `rig.dial_at` moves on. Then `self.hiz` becomes `lambda x: x * 2.5 * self.dial` (+1.9 dB), and a Hi-Z gain runs with `self.aux = "hiz"`. Clips B and C both have the unknown monitor dial problem. `loop_db` and `dial_at` are null.

```
$PY -m unittest discover -s tests -p test_levelmatch.py
AttributeError: 'LevelMatch' object has no attribute 'record'
FAILED (errors=33)
```

Code outline (the job half):

1. `_start(kind, pid, work)`: refuses when busy, makes an `LmJob`, and runs `work(job)` on a daemon thread. Every exception goes into `done.error`. At the end it always emits `job` null, then `done`. `_progress(job, doing, progress)` emits `job` at most twice a second.
2. `_pedal(label, fn, touches=())`: `self.submit(label, fn, touches).result(timeout=30)`.
3. `_loop()`: `self.sound(rig.output, rig.input)`, raising the spec's no-sound `ValueError` when `sound` is None. Job routes call it before `_start`, so a missing device answers 400.
4. `_push(patch)`: one pedal job runs `pedal.push(patch)`, reads `edit_buffer()`, and calls `pedal.audition(patch)` when `same_sound` fails. Measure and listen push only through it.
5. `record`: refuse without `rig.probed_at`. Put the DI patch (`Patch.blank(DI_NAME)` plus `MARKER`) on the scratch slot with `_push`, so a live edit that does not land is caught before the take. Probe and calibrate do the same. Then `watch(self._marker_watcher)`, `loop.record(on_block)` with a `TakeGate`, stamps per block, `unwatch` in `finally`. The watcher logs marks from `edit` echoes with `target 0` and `param 0`, and from `edit_buffer()` every `STOMP_POLL_SECONDS`. It compares each read with the DI patch, marker on/off aside. On a difference, or a `patch` event off the scratch slot, it ends the take. The clip keeps the audio up to 0.5 s before that moment and gets the matching problem. A mark's time comes from the block stamps. `on_block` emits `level` 4 times a second from the last 250 ms of raw input. Write the WAV and `.json` with `setup = rig.setup`, `offset_db = rig.offset_db` (0 on the split rig), `clipped` from the gate, `noise_db`, and `problems`. `noise_db` is the 10th percentile of the 50 ms block RMS over the kept take. Above `NOISE_DB` it adds the noise problem. A mark seen before the gate's first kept sample gets `at_s` 0. Assign the clip to `pid` as `set_patch(pid, clip=...)` does.
   On the split rig, `record` refuses without `pid`, without `rig.probed_at` (the mute text) and without `rig.hiz_at`. The DI patch is the patch's newest version (for `ref`, its approved version) with patch volume 0, pushed with `_push`. The watcher logs every position's on/off change with the effect's name. It reads them from `edit` echoes with `param 0` and from each edit-buffer read. It compares each read with that patch, every effect's on/off set alike. `on_block` puts the marks so far into each `level` event.
6. `probe`: as the spec. On the swap rig, after the chirp levels, it plays the highest passing level twice. The first pass has `pedal.set_enabled(0, False)`, the second `pedal.set_enabled(0, True)`. It reports `marker_db`. The marker goes off again in `finally`. On the split rig it `_push`es `Patch.blank(DI_NAME)` with no marker onto the scratch slot, and plays through it. It plays the highest passing level once more at patch volume 0 and reports `mute_db`. Patch volume 100 comes back in `finally`. With `rig.loop_db` set, it adds the dial check from its median gain. A passed dial check sets `rig.dial_at`. A failed one calls `_dial_failed()`. That clears `calibrated_at` and `probed_at`. It also adds "recorded at an unknown monitor dial: record it again" to every split clip recorded since `rig.dial_at`. `rig.probed_at` is set only when every check passed. The result stays in `last` until the next job, and the screen reads `marker_db` or `mute_db` from there.
7. `calibrate`: as the spec. It refuses a clip with `clipped > 0`, and a clip whose `setup` differs from `rig.setup`. The default clip is the newest clip of the rig's setup. With no clip named and no such clip, it raises the 409 "record a DI on the %s rig first: calibrate plays one" before `_start`, on both rigs. On the swap rig, `solve` defaults to gain while `calibrated_at` is null, else offset. An offset solve while `calibrated_at` is null raises the 400 "calibrate with solve gain first: the playback gain is not solved on this rig". On the swap rig it switches the marker on at the excerpt's midpoint with `pedal.set_enabled(0, True)`, and off in `finally`. On the swap rig an offset solve checks how far `offset_db` moved. Past 0.5 dB, it adds the "unknown monitor dial" problem to every swap clip recorded since the previous calibrate. A gain solve subtracts the calibrate clip's `offset_db` from every swap clip's `offset_db`. On the split rig it refuses a gain solve and a rig without `hiz_at`. It `_push`es the Empty patch at patch volume 100 onto the scratch slot, plays through it and solves the offset. With `rig.loop_db` null and every check passed, it stores the loop gain there and sets `rig.dial_at`. A failed calibrate leaves `loop_db` null. With `loop_db` set it adds the dial check. A passed dial check sets `rig.dial_at`, and a failed one calls `_dial_failed()` as the probe does. A failed response check gets the split text.
8. `measure`: the spec's 9 steps. It sends the clip at `rig.playback_gain_db + clip.offset_db` and adds `clip.offset_db` to the DI's levels. Each stomp effect's state at `start_s` comes from the stomps at or before `start_s`. `deltas.vs_previous` is null when the version before was measured with a clip of the other setup. A stomp thread polls `loop.position()` every 5 ms and submits `pedal.set_enabled(position, on)`. A `PedalError` from it skips that stomp and every later one. A take watcher logs the first `patch` event off the scratch slot at the play position. After the take, a pedal job reads `pedal.current()` and the edit buffer. Off the scratch slot it adds problem 6. Its time is the watcher's, else the first refused stomp's, else the take's end. On the scratch slot a `same_sound` difference adds problem 7. The reset push runs in `finally` and skips off the scratch slot. New versions apply `LmChange`s to a copy of the source version's `Patch`. Each change finds its effect with `service.effect_in(patch.chain, effect)`, so a missing effect gives the `effect_in` text. New versions are written to `versions/<id>/v<n>.zptc`. `changed` lines come from comparing old and new knobs, on/off and volume, with `catalog` display text when there is one.
9. `listen`: refuse on the split rig. `_push` the version, record with the gate, analyse. Its `level` events carry `marks: []`.
10. `save(pid, slot, replace=False)`: checks busy first, then the approved version. The slot falls back from `target_slot` to `saved_slot`, so a patch saved before goes back to its own slot. An already saved patch is exempt from the set-order refusal. The spec's rule, one pedal job that hops off the target when needed, calls `service.write_patch` with touches `[slot]`, and selects the saved slot. A save onto another queue patch's `saved_slot` clears that patch's `saved_slot` and `saved_version`.
11. `stop(keep=True)` and `close()`: set the job's stop event, join the thread for up to 5 s, close the loop, `unwatch`.
12. `heard(view, reason)` after every push, when given.
13. `hiz()`: refuse on the swap rig. `_push` the Empty patch at patch volume 0. Record 3 s of silence for the noise, then play the probe's chirp levels with the probe's stop rule. No level 20 dB over the noise ends the job with the spec's error. `gain_db` is the median gain over the levels that came back. The checks are gain, clipping and snr, each with `kind "hiz"`, and they go into `rig.checks`. A pass sets `hiz_gain_db`, `playback_gain_db = -hiz_gain_db` and `hiz_at`, and clears `calibrated_at`, `loop_db` and `dial_at`. When a pass moves `hiz_gain_db` by over 0.5 dB, every split clip recorded before it gets "recorded at an unknown monitor dial: record it again".
14. Measure refuses a patch clip whose `setup` differs from `rig.setup`. The cable gate treats `cable "split"` as `aux` for probe, calibrate and measure.

```
$PY -m unittest discover -s tests -p test_levelmatch.py
Ran 57 tests
OK
```

Commit, staged by path (`git add g3xn/levelmatch.py tests/test_levelmatch.py tests/lm_fixtures.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(levelmatch): record DIs with dummy or real stomps, Hi-Z gain, calibrate, measure versions (#9)`

### A6. Daemon routes and the event

Files: `g3xn/daemon.py`, `tests/test_levelmatch_daemon.py` (new).

Failing test first. The file skips its classes when numpy is missing or `start_in_thread` is None, as `tests/test_daemon.py` does. `RoutesTest` starts `start_daemon(vp, levelmatch_folder=tmp, sound=lambda o, i: SimLoop(vp, process=volume_gain, speed=8))` with the fixture backup folder passed as an absolute path. `NoSoundTest` starts a daemon without `sound`. `BusyRoutesTest` starts one like `RoutesTest`, builds the queue in `setUpClass`, and in each test starts a long listen (cable guitar, `seconds` 60, SimLoop speed 1). Each test stops the listen at its end. `SplitRoutesTest` starts its own daemon with `sound=lambda o, i: SimLoop(vp, process=volume_gain, hiz=lambda x: x * 2, aux=cls.aux, speed=8)`, where `cls.aux` starts at "pedal". It builds the queue in `setUpClass`, so the split setup never leaks into `RoutesTest`. 21 tests:

1. `NoSoundTest.test_unavailable_and_job_refused`: `available false`. `POST /probe` is 400 with "level match has no sound here".
2. `test_rig_and_cable`: cable aux without the header works. A cable with `X-G3xn-Source: claude` is 400 "Cameron sets the cable with Guitar in or Aux in". A cable "x" is 400 "the cable is guitar or aux". `playback_gain_db: "loud"` is 422 with a `detail` list.
3. `test_queue_and_patch`: queue ids, `GET` and `PUT` a patch, 400 for "no patch 'p999' in the walk-through".
4. `test_job_routes_check_before_starting`: six refusals with the spec's codes and texts.

| Code | Text starts |
|---|---|
| 409 | "say which cable is in first" |
| 409 | "probe the loop first" |
| 409 | "calibrate the loop first" |
| 409 | "has no DI yet" |
| 400 | "there's no DI called" |
| 409 | "the Hi-Z gain is for the split rig" (`POST /hiz` on the swap rig) |

5. `test_record_calibrate_measure_end_to_end`: aux, probe, guitar, record (with `vp.press(0)`), aux, calibrate, measure. Poll `GET /job` until `last.job.id` matches. The result is an `LmVersion` with every `LmMetrics` field, `peak_raw_db` included.
6. `test_wave_and_spectrum_shapes`: the field names and lengths of `LmWave` and `LmSpectrum`. `columns=50` is 400.
7. `test_notes_decisions_save`: a note with header `X-G3xn-Source: claude` has `source "claude"`. Approve, then save. The reply has `saved`, `slot`, `patch`. `GET /api/patches` shows the slot's new name.
8. `test_events_job_level_changed_done`: over the WebSocket, one `levelmatch` `job` event after `gigs` on connect. Then, after a probe, a record job sends `job`, `level`, `changed` and `done`, in that order of first arrival. Each `level` event has `db`, `peak_db`, `recording`, `seconds` and `marks`.
9. `test_mode_switch_refused_mid_job`: during a listen, `POST /api/mode {"pedal": "b1xfour"}` is 400 with "level match is busy".
10. `test_job_stop`.
11. `test_heard_records_history`: after a measure, `GET /api/history` has an entry with source "levelmatch".
12. `BusyRoutesTest.test_live_routes_wait`: `/api/audition`, `/api/tweak`, `/api/play` and `/api/morph` are 409 "level match is busy".
13. `BusyRoutesTest.test_history_routes_wait`: `/api/history/{id}/play`, `/api/undo` and `/api/redo`.
14. `BusyRoutesTest.test_patch_routes_wait`: `/api/patches/2/select`, `/api/patches/2/save` and `PUT /api/patches/2`.
15. `BusyRoutesTest.test_gig_routes_wait`: `/api/gigs/load`, `/api/setlists/{id}/load` and `/api/setlists/{id}/restore`.
16. `BusyRoutesTest.test_backup_restore_waits`: `/api/backups/restore`.
17. `BusyRoutesTest.test_stomp_and_release_wait`: `/api/stomp` and `/api/release`.
18. `BusyRoutesTest.test_tuner_and_save_wait`: `/api/tuner` and `POST /api/levelmatch/patches/p107/save`.
19. `NoSoundTest.test_installed_without_sound`: with the fixture's fake `_sd`, `GET /api/levelmatch` has `installed true` and `available false`.
20. `SplitRoutesTest.test_setup_and_cable_routes`: a setup with `X-G3xn-Source: claude` is 400 "Cameron sets the rig setup on the Levels screen". Setup "x" is 400 "the rig setup is swap or split". Setup "split" works, and `GET` shows `cable "split"`. A cable is 400 "the split rig has no cable to move". `playback_gain_db: 3` without the claude header is 400 "the split rig takes its playback gain from the Hi-Z channel: measure the Hi-Z gain again", and `GET` shows the old gain. `POST /patches/p107/listen` is 409 "Listen needs the guitar in the pedal: switch the rig to one cable". `POST /record` without `patch` is 400 "the split rig records a DI for one patch: send patch". `POST /calibrate {"solve": "gain"}` is 400 "the split rig takes its playback gain from the Hi-Z channel: use solve offset".
21. `SplitRoutesTest.test_hiz_probe_record_calibrate_measure`: setup split. With `cls.aux` "hiz", `POST /hiz` ends with an `LmHiz` that passed. With `cls.aux` back at "pedal": probe, record for `p107` with `vp.press(2)` mid-take, calibrate, measure. The probe has `mute_db` set and `marker_db` null. Every `level` event has `marks`, and a later one holds the AnalogCho mark with its `effect`. The clip has `setup "split"`. The measure's `stomps` replay AnalogCho.

```
$PY -m unittest discover -s tests -p test_levelmatch_daemon.py
TypeError: start_in_thread() got an unexpected keyword argument 'levelmatch_folder'
FAILED
```

`RoutesTest` and `SplitRoutesTest` error in `setUpClass` with that `TypeError`. `NoSoundTest` fails on a 404 for `/api/levelmatch`.

Code outline in `daemon.py`:

1. `from . import audio` and `from .levelmatch import LevelMatch` at the top. Both import numpy and sounddevice only inside functions.
2. `create_app(..., levelmatch_folder=None, sound=None)`. Build `levelmatch = LevelMatch(levelmatch_folder or tempfile.mkdtemp(prefix="g3xn-levelmatch-"), model, worker.submit, hub.emit, worker.watch, worker.unwatch, sound, heard, lambda: dict(worker.names))` after `worker`. Document both kwargs in the docstring.
3. `heard(view, reason)` posts its work onto `hub.loop` with `call_soon_threadsafe`. The work emits `live`. When the view is the scratch slot, it records history with source "levelmatch".
4. Pydantic models `LmRigRequest`, `LmQueueRequest`, `LmPatchRequest`, `LmCalibrateRequest`, `LmRecordRequest`, `LmMeasureRequest`, `LmListenRequest`, `LmNoteRequest`, `LmDecisionRequest`, `LmSaveRequest`, `LmStopRequest`, with the spec's defaults. `LmRigRequest.cable` and `LmRigRequest.setup` are `str | None`, not `Literal`s, so a bad cable or setup reaches the engine and answers 400. `POST /hiz` takes no model, like `POST /probe`. `PUT` routes use `model_dump(exclude_unset=True)`.
5. The 20 routes, tag `levelmatch`, before the static mount. `POST /api/levelmatch/hiz` calls `levelmatch.hiz()`. Engine calls go through `await asyncio.to_thread(...)`. The queue route resolves `backup`: an absolute path, else a name under `backups.root` when the daemon keeps backups, else "there's no backup folder %r". Under `--sim`, `backups` is None, so only an absolute path works. It resolves `gig` through `_gig_or_404`. The save route computes `slot_for`, calls `refuse_if_locked([slot])`, then `levelmatch.save`. Source comes from `request.headers.get("x-g3xn-source", "app")`. `PUT /rig` passes the source on, so the engine refuses a cable or a setup from Claude.
6. `set_mode`: refuse with the spec's text when `want is not model and levelmatch.busy()`, before the `switch is None` check. A new `_refuse_if_lm_busy()` raises the 409 "level match is busy (%s): wait, or stop it first" while a job runs. The routes in spec Threads rule 9 call it first.
7. `events()`: after `gigs_event()`, send `{"type": "levelmatch", "kind": "job", "job": levelmatch.job()["job"]}`.
8. `lifespan` `finally`: `await asyncio.to_thread(levelmatch.close)` before `worker.stop`.
9. `start_in_thread(..., levelmatch_folder=None, sound=None)` passes both on.
10. `pedal_factory`: `for_model.devices = devices`. `app_builder.build`: real gives `os.path.join(os.path.dirname(model.history_file), "levelmatch")` and `audio.SoundCard`. Sim gives `None` and a sound lambda built after `make(model)` has run in `build`, so `make.devices[model.key]` exists: `d = make.devices[model.key]`, then `lambda o, i: audio.SimLoop(d)`.
11. The module docstring's event list gains the `levelmatch` line.

```
$PY -m unittest discover -s tests -p test_levelmatch_daemon.py
Ran 21 tests
OK
$PY -m unittest discover -s tests -p test_daemon.py
OK
```

Commit, staged by path (`git add g3xn/daemon.py tests/test_levelmatch_daemon.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(daemon): level match routes and events (#9)`

### A7. MCP tools and the chat

Files: `g3xn/mcp_server.py`, `g3xn/chat.py`, `tests/test_levelmatch_mcp.py` (new).

Failing test first. Same skip guard as `tests/test_mcp.py` (`mcp_server` or `start_in_thread` is None), plus numpy. `ToolsTest` starts the daemon as in A6, writes `{"url": ...}` to a temporary `mcp_server.DAEMON_FILE`, sets `mcp_server.open_pedal = None` and `mcp_server.WAIT_POLL = 0.05`. The tests set the cable over HTTP with `PUT /api/levelmatch/rig` and no claude header, as Cameron's buttons do. `SplitToolsTest` starts its own daemon with `sound=lambda o, i: SimLoop(vp, process=volume_gain, hiz=lambda x: x * 2, aux="hiz", speed=8)`, and sets the setup to split over HTTP the same way. 9 tests:

1. `test_status_and_setup`: the test sets cable aux over HTTP. `level_match_setup(backup=<abs>, gig=...)` returns `LevelMatch` with the queue. `level_match_patch("p107", stomp_effects=["AnalogCho"])` makes `p107` the current patch. `level_match_status("p107")` returns that `LmPatch`.
2. `test_record_and_job_wait`: cable aux over HTTP, `level_match_check("probe")`, then cable guitar over HTTP. `level_match_record("are-you-gonna-be-my-girl", patch="p107")` returns a job. `level_match_job(wait=True)` returns `{job: null, last}`, and `last.result` is an `LmClip`.
3. `test_check_and_measure_wait_return_metrics_and_pngs`: `level_match_check("calibrate")` returns `passed true`. `level_match_measure("p107", from_version=1, volume=100, why="match the reference")` returns `LmVersion` with `metrics`, `deltas` and plot paths that exist on disk.
4. `test_note_shows_on_the_patch`: `level_match_note("p107", "Jet's rhythm tone is a cranked AC30, light comp", kind="proposal")` shows on `level_match_status("p107")["notes"]` with `source "claude"`, and the `propose` step is done.
5. `test_decide_and_decisions_read_back`: an approve made over HTTP as the app shows up in `level_match_decisions(since=0)` with `source "app"`. `now` from that call returns nothing new next time. `level_match_decide("p107", "approve")` with no text returns the error "quote what Cameron said in text". With `text="approve v2, sounds right"` it works.
6. `test_save`: after an approve, `level_match_save("p107")` writes slot 2.
7. `test_listen`.
8. `NoAppTest.test_tools_need_the_app`: with a missing daemon file, every one of the 13 tools returns `{"error": "level match runs inside the g3xn app: start it (g3xn-app or g3xn-daemon) and try again"}`.
9. `SplitToolsTest.test_hiz_and_status_show_the_split_rig`: `level_match_hiz()` waits and returns an `LmHiz` with `passed true`. `level_match_status()["rig"]["setup"]` is "split". No tool has a `setup` or `cable` argument (`inspect.signature` on all 13).

```
$PY -m unittest discover -s tests -p test_levelmatch_mcp.py
AttributeError: module 'g3xn.mcp_server' has no attribute 'level_match_setup'
FAILED (errors=9)
```

Code outline:

1. `WAIT_POLL = 1.0`, `WAIT_SECONDS = 270`, `NO_APP` text. `_lm(method, path, body=None)` calls `_pedal(lambda _: {"error": NO_APP}, method, "/api/levelmatch" + path, body, needs_pedal=False)`. Patch ids go through `urllib.parse.quote(pid, safe="")`.
2. `_lm_wait(started)`: the spec's polling rule. It polls until `last.job.id` equals `started["id"]`, then returns `last.result` or `{"error": last.error}`. `level_match_job(wait=True)` polls until `job` is null and returns `{job, last}`.
3. Thirteen `@server.tool()` functions with the spec's signatures. No tool has a `cable` or `setup` argument. `level_match_hiz(wait=True)` posts `/hiz` and waits like `level_match_check`. Its docstring says: "Start it only after Cameron says the aux is in the Hi-Z channel." `level_match_status`'s docstring says: "rig.setup says which rig: swap (One cable) or split (Two channels)." Docstrings written for Claude: when to use each, what each argument means, and the spec's docstring lines. `level_match_setup`: "Ask Cameron to press Guitar in or Aux in. playback_gain_db is for the swap rig: the split rig takes its playback gain from the Hi-Z gain." `level_match_record`: "Guitar volume at 9." `level_match_decide`: "Record only a decision Cameron made. Put his words in text." `level_match_save`: "Ask Cameron before you save." `level_match_setup` sends `PUT /rig` only with the rig fields given, then `POST /queue` when `backup` is given, and returns the last reply.
4. INSTRUCTIONS gains one paragraph on the loop. It names the walk-through order, the cable buttons, the setup switch and the one-time Hi-Z gain. It says: one or two knobs per version, in the pedal's words. Keep the level equal while Cameron judges tone. Let him judge the stomped part last. Call `level_match_decisions` before each new version. Read the PNG paths to see the waveform and the EQ. It also carries the spec's words: "On the split rig Cameron plays dry and stomps the song's switches. Read the logged stomps back to him before the first measure." And: "Past patch volume 120, raise a level effect after the amp (OutputBST, Gt GEQ 7 VOL or the amp's VOL). Never add gain before the amp. Keep compression light and per song: no heavy squash with make-up gain."
5. `chat.py` `SYSTEM_PROMPT` gains: "On the Levels screen, work through the patch's plan with the level_match tools. One or two knobs per version, said in the pedal's words. Read their decisions back before the next version, and save only what they approved." It also gains the two split sentences and the same three sentences on patch volume 120 and compression.

```
$PY -m unittest discover -s tests -p test_levelmatch_mcp.py
Ran 9 tests
OK
$PY -m unittest discover -s tests -p test_mcp.py
OK
```

Commit, staged by path (`git add g3xn/mcp_server.py g3xn/chat.py tests/test_levelmatch_mcp.py docs/plans/2026-12-02-level-match-engine-a.md`): `feat(mcp): level match tools for Claude (#9)`

### A8. Docs, the extra, the release and the whole suite

Files: `README.md`, `skills/zoom-g3xn/SKILL.md`, `pyproject.toml`, `uv.lock`, `desktop/release.js`.

There is no failing test. No test runs `release.js`. The check is the whole suite, `node --check desktop/release.js`, and a look at the five files.

1. `pyproject.toml`: `levelmatch = ["numpy>=1.24", "sounddevice>=0.4"]   # level match: record, play back and measure`. Then run `uv lock`, and commit `uv.lock` with `pyproject.toml`.
2. `README.md`: a "Level match (optional)" section after "The app (early)". It covers what the screen does, the setup switch and the cable buttons. It shows both rigs. Swap: BenQ out, aux into the pedal input, Rocksmith in, and the guitar takes the aux's place to record. Split: the guitar in a Hi-Z mixer channel and the aux in the pedal input. Both channels feed the monitor out, and nothing moves. It says the Hi-Z gain is a one-time step. It says how to install it: from source, `pip install "g3xn[levelmatch]"`. The Windows release zip carries it already. It names the session folder. It says guitar volume 9 for every recording. On the split rig it also says: "Guitar volume at 0 while the pedal plays." That covers Probe, Calibrate and Measure. On the swap rig, it says to calibrate with solve offset after the monitor dial moves.
3. `SKILL.md`: one table line per tool group. The groups: setup and status, Hi-Z gain, record and listen, check, measure, note, decisions and decide, save, job. It carries the spec's words on patch volume 120, gain before the amp and light compression. It carries the two split sentences: "On the split rig Cameron plays dry and stomps the song's switches. Read the logged stomps back to him before the first measure." It says Cameron approves, and Claude records only his decisions, with his words. It says Claude never sets the cable or the rig setup.
4. `desktop/release.js`: drop `"--exclude-module", "numpy"` and `"--exclude-module", "sounddevice"`, so no exclude fights the hidden imports. Add `"--hidden-import", "numpy", "--hidden-import", "sounddevice", "--collect-data", "_sounddevice_data"`, with a comment. The comment says level match imports them inside functions, so PyInstaller cannot see them. It also says `_sounddevice_data` holds the PortAudio DLL. The push-to-talk comment becomes: "push to talk (speech to text) is left out of the release: faster_whisper is big, and the desk PC has no mic. numpy and sounddevice stay in for level match." The prerequisite comment at the top says "the repo's .venv with the app, mcp and levelmatch extras".

```
$PY -m unittest discover -s tests
Ran 248 tests
OK (skipped=2)
node --check desktop/release.js
(no output, exit code 0)
```

Commit, staged by path (`git add README.md skills/zoom-g3xn/SKILL.md pyproject.toml uv.lock desktop/release.js docs/plans/2026-12-02-level-match-engine-a.md`): `docs: level match in the README, the skill and the release (#9)`

## Track B: frontend

Track B runs at the same time as Track A, against the spec's types only. Its test is the TypeScript build. Each task first uses what does not exist yet. The build fails with a named error, and the task then adds the missing part. No test framework is added.

```
cd app && npm run build
```

### B1. The contract in api.ts, the state, the rail link

Files: `app/src/App.tsx`, `app/src/views/LevelMatch.tsx` (new, a stub), `app/src/api.ts`, `app/src/pedal.tsx`.

Failing build first. Add to `App.tsx`: `import { LevelMatch } from "./views/LevelMatch";`, `{ id: "levels", label: "Levels" }` at the end of `VIEWS`, and `{view === "levels" && <LevelMatch />}` inside `<main>`. The rail hides the link while level match is not installed. `Shell` reads `const { lmInstalled } = usePedal();` and the rail maps `VIEWS.filter((v) => v.id !== "levels" || lmInstalled)`. Nothing else in `App.tsx` reads `lmInstalled`. This failing build stands in for a test of the rail link hiding, because Track B has no test runner.

```
cd app && npm run build
src/App.tsx: error TS2307: Cannot find module './views/LevelMatch' or its corresponding type declarations.
src/App.tsx: error TS2339: Property 'lmInstalled' does not exist on type 'Pedal'.
```

Then the stub view: `export function LevelMatch()` that calls `api.levelMatch()` in an effect keyed on `[linked, levelmatch.rev]` and renders the title. The file exports a function named `LevelMatch` and also needs the `LevelMatch` type, and TypeScript refuses both names in one file (TS2440). So it imports the type under another name: `import type { LevelMatch as LmState } from "../api";`, and uses `LmState` everywhere in the view. The build now fails with `error TS2339: Property 'levelMatch' does not exist`, `Property 'levelmatch' does not exist on type 'Pedal'` and `Property 'lmInstalled' does not exist on type 'Pedal'`.

Code outline:

1. `api.ts`: every interface from the spec's Types block, exported, with the `Lm` names.
2. `api.ts`: these helper types too.

```ts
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
  why?: string; start_s?: number; seconds?: number };
export type LmListenRequest = { version?: number; seconds?: number; quiet_seconds?: number };
```

3. `api.ts`: `LevelMatchEvent`, added to `PedalEvent`:

```ts
export type LevelMatchEvent =
  | { type: "levelmatch"; kind: "job"; job: LmJob | null }
  | { type: "levelmatch"; kind: "level"; db: number; peak_db: number; recording: boolean; seconds: number; marks: LmMark[] }   // raw dBFS, last 250 ms
  | { type: "levelmatch"; kind: "changed"; patch: string | null }
  | ({ type: "levelmatch"; kind: "done" } & LmDone);
```

4. `api.ts`, in `api`:

```ts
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
lmCalibrate: (req: LmCalibrateRequest = {}) => call<LmJob>("POST", "/api/levelmatch/calibrate", req),
lmRecord: (req: LmRecordRequest) => call<LmJob>("POST", "/api/levelmatch/record", req),
lmMeasure: (id: string, req: LmMeasureRequest = {}) => call<LmJob>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/measure`, req),
lmListen: (id: string, req: LmListenRequest = {}) => call<LmJob>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/listen`, req),
lmNote: (id: string, req: { text: string; kind?: LmNoteKind; version?: number | null }) =>
  call<LmNote>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/notes`, req),
lmDecide: (id: string, req: { decision: LmDecisionKind; version?: number | null; text?: string }) =>
  call<LmPatch>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/decision`, req),
lmSave: (id: string, req: { slot?: number; replace?: boolean } = {}) =>
  call<LmSaved>("POST", `/api/levelmatch/patches/${encodeURIComponent(id)}/save`, req),
lmJob: () => call<LmJobState>("GET", "/api/levelmatch/job"),
lmStop: (keep = true) => call<{ job: LmJob | null }>("POST", "/api/levelmatch/job/stop", { keep }),
lmWave: (id: string, q: { version?: number; listen?: number; columns: number }) =>
  call<LmWave>("GET", `/api/levelmatch/patches/${encodeURIComponent(id)}/wave?${new URLSearchParams(
    Object.entries(q).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))}`),
lmSpectrum: (id: string, versions?: number[]) =>
  call<LmSpectrum>("GET", `/api/levelmatch/patches/${encodeURIComponent(id)}/spectrum${versions?.length ? `?versions=${versions.join(",")}` : ""}`),
```

5. `pedal.tsx`: the state and the reducer case.

```ts
levelmatch: {
  job: LmJob | null;
  level: { db: number; peak_db: number; recording: boolean; seconds: number; marks: LmMark[] } | null;
  rev: number;
  changed: string | null;
  done: (LmDone & { n: number }) | null;
};
// initial: { job: null, level: null, rev: 0, changed: null, done: null }
lmInstalled: boolean;   // initial false; the "Levels" rail link shows only when true
```

`lmInstalled` comes from a new action `{ type: "lm-read"; installed: boolean }`. The effect that reads the chat, the microphone and the guitars whenever the link comes back also calls `api.levelMatch()`. Its reply dispatches `installed: lm.installed === true`. Any error dispatches `installed: false`. `GET /api/levelmatch` never fails on a daemon that has it, so an error means an older daemon (404). Nothing else sets `lmInstalled`. `Pedal` exposes it.

The reducer case `"levelmatch"` switches on `a.kind`:

| kind | change |
|---|---|
| `job` | sets `job`. A null `job` also sets `level` null |
| `level` | sets `level` |
| `changed` | adds 1 to `rev`, sets `changed` |
| `done` | adds 1 to `rev`, sets `done` with `n` one higher, clears `job` and `level` |

In the subscribe callback, a `done` with an `error` other than "stopped" calls `say("Level match: " + e.error, true)`.

```
cd app && npm run build
✓ built in
```

Commit, staged by path (`git add app/src/App.tsx app/src/views/LevelMatch.tsx app/src/api.ts app/src/pedal.tsx docs/plans/2026-12-02-level-match-engine-b.md`): `feat(app): the level match contract and the Levels rail link (#9)`

### B2. Waveform and spectrum canvases

Files: `app/src/components/WaveView.tsx` (new), `app/src/components/SpectrumView.tsx` (new), `app/src/views/LevelMatch.tsx` (a temporary use).

Failing build first. In the stub view, render `<WaveView wave={null} />` and `<SpectrumView spectrum={null} highlight={null} />` with their imports.

```
cd app && npm run build
error TS2307: Cannot find module '../components/WaveView'
```

Code outline:

1. `WaveView({ wave, label }: { wave: LmWave | null; label?: string })`: a `<canvas className="lm-glass" role="img" aria-label=...>`. Draw in a function called from a `ResizeObserver` and when `wave` changes. Size the bitmap from `clientWidth` and `clientHeight` times `devicePixelRatio` (the `.lm-glass` class has no padding, so nothing squashes). Colours from CSS variables as `Scope.tsx` reads them. The envelopes are raw samples in -1..1, and the view scales each track to its own peak. The DI's min and max band in `--plate-dim` at alpha 0.5 on the top half. The take's band in `--vfd` with its RMS in `--vfd-bright` on the bottom half. A centre line per half in `--vfd-ghost`. Marks as 1 px lines in `--go` (on) and `--led` (off). A mark with an `effect` (split clips) carries the effect name in VT323. Replayed stomps as dashed `--vfd-bright` lines at `landed_s` when set, else at `at_s`, with the effect name in VT323. Both times are already relative to `start_s`. Seconds along the bottom every 10 s. Empty wave: draw only the centre lines.
2. `SpectrumView({ spectrum, highlight }: { spectrum: LmSpectrum | null; highlight: number | null })`: the same canvas setup. x log from 20 Hz to 20 kHz. y from +10 to -50 dB relative to the DI's top. Grid at 50, 100, 200, 500, 1k, 2k, 5k and 10k Hz and every 10 dB in `--vfd-ghost`. "DI" in `--plate-dim`, "Reference" in `--go`, versions in `--vfd` at alpha 0.45, the `highlight` version in `--vfd-bright` at 2 px. A legend under the canvas as `.chips`, in HTML.
3. Both honour `prefers-reduced-motion` by drawing without any entry animation.

```
cd app && npm run build
✓ built in
```

Commit, staged by path (`git add app/src/components/WaveView.tsx app/src/components/SpectrumView.tsx app/src/views/LevelMatch.tsx docs/plans/2026-12-02-level-match-engine-b.md`): `feat(app): waveform and spectrum views for level match (#9)`

### B3. The rig bar

Files: `app/src/components/LevelRig.tsx` (new), `app/src/views/LevelMatch.tsx`.

Failing build first. In the view, render `<LevelRig lm={lm} onState={setLm} />` with its import. The build fails with TS2307.

Code outline. Props `{ lm: LevelMatch; onState: (s: LevelMatch) => void }`.

1. A `.lm-rig` black panel. Michroma label "RIG".
2. The setup `.segmented` switch: "One cable" (`swap`) and "Two channels" (`split`), `aria-pressed` from `lm.rig.setup`. A click calls `act(() => api.lmRig({ setup }), toast)` and passes the reply to `onState`. The toast for One cable is "One cable. Press Guitar in or Aux in." The toast for Two channels depends on the reply's `rig.hiz_at`. While it is null: "Two channels. Hi-Z gain first, then Probe." Once it is set: "Two channels. Probe, then record." The switch is disabled while a job runs.
3. On the swap rig: a `.segmented` switch: Guitar in, Aux in, `aria-pressed` from `lm.cable`. A click calls `act(() => api.lmRig({ cable }), () => "Guitar in. Guitar volume at 9. Record a DI or listen." / "Aux in. Probe, calibrate or measure.")` and passes the reply to `onState`. On the split rig the switch is replaced by the line "Guitar → Hi-Z channel · aux → pedal". Next to it go a "Hi-Z gain" button (`act(() => api.lmHiz())`) and a glass readout of `rig.hiz_gain_db` ("not measured" while null). Under the button, small text: "One time: plug the aux into the Hi-Z channel, press Hi-Z gain, then put the aux back in the pedal and press Probe". The button is disabled while a job runs.
4. Under the switches, a reminder line in small text: "Do Not Disturb on, BenQ volume 100 %, monitor dial untouched." On the split rig a second line: "Leave both channels' gain, fader and monitor send where they are. Nothing can see the Hi-Z channel's own gain knob." And a third: "Guitar volume at 0 while the pedal plays."
5. Output and input `<select>`s from `api.lmDevices()` (loaded once). They show `lm.rig.output` and `lm.rig.input` even when not listed. A change calls `api.lmRig`. `problem` from `lmDevices` shows as `.detail-note.error`.
6. Glass readouts (`.vfd`, VT323): playback gain, recorder offset, delay, Empty baseline, "probed 13:58" or "not probed", and "calibrated 14:02" or "not calibrated". The probe readout shows only while `lm.last`, or the newest `done` event, holds a `probe` job. It shows `marker_db` on the swap rig and `mute_db` on the split rig. After any other job, or a restart, the readout is blank. `LmRig` keeps neither number.
7. Probe, and Calibrate. Calibrate has a Solve `.segmented` switch: Gain or Offset, with the default from `rig.calibrated_at`. While `rig.calibrated_at` is null, the switch is locked to Gain, and Offset has the title "calibrate with solve gain first: the playback gain is not solved on this rig". Under it, small text: "After the monitor dial moves, calibrate with Offset before you record another DI." On the split rig the Solve switch is hidden, and Calibrate always sends `solve: "offset"`. Calibrate also has a clip `<select>` from `lm.clips`, and start and length number fields (5 and 15). A clip with `clipped > 0`, or with a `setup` other than `lm.rig.setup`, shows in the list but is disabled. Both buttons are disabled unless `lm.cable` is "aux" or "split" and no job runs. On the split rig Calibrate is also disabled until `rig.hiz_at` is set, with the title "measure the Hi-Z gain first". On both rigs Calibrate is disabled while `lm.clips` holds no clip of `lm.rig.setup`. Its title is then "record a DI on the swap rig first: calibrate plays one", or the same with "split".
8. `rig.checks` in three groups by `kind`: "Probe", "Calibrate" and "Hi-Z gain". Each check shows its text and an LED: `.lm-pass` lit green, `.lm-fail` lit red.
9. The job line for `levelmatch.job ?? lm.job`: its `doing` text, a `.meter-bar` for `progress`, and a Stop button. A record job gets "Stop and keep" (`api.lmStop(true)`). Other jobs get "Cancel" (`api.lmStop(false)`).
10. The live meter while `levelmatch.level` is set. It is a segment meter in the `.tuner-meter` style from -60 to 0 dBFS, fed by `db` (raw RMS of the last 250 ms) with a peak tick at `peak_db`. Both are raw input with no offset, so the scale is true dBFS. The dB value shows in VT323, with "waiting for you to play" while `recording` is false, or "recording 12.3 s" from `seconds`.

```
cd app && npm run build
✓ built in
```

Commit, staged by path (`git add app/src/components/LevelRig.tsx app/src/views/LevelMatch.tsx docs/plans/2026-12-02-level-match-engine-b.md`): `feat(app): the level match rig bar with the setup switch and the cable buttons (#9)`

### B4. One patch: plan, actions, metrics, versions, notes, decisions

Files: `app/src/components/LevelPatch.tsx` (new), `app/src/views/LevelMatch.tsx`.

Failing build first. In the view, render `<LevelPatch id={current} lm={lm} />` with its import. TS2307.

Code outline. Props `{ id: string; lm: LevelMatch }`. It reads `api.lmPatch(id)` on `id` and on `levelmatch.rev`, and keeps it in state.

1. Header: song as the h2, patch name, status badge, where it came from and where it goes. "From backup slot N" for `origin "backup"`, "From pedal slot 1" for `ref`. "Saves to slot N" from `target_slot ?? saved_slot ?? (id === "ref" ? 1 : lm.next_slot)`. Every slot number goes through `num()`.
2. The plan checklist: `patch.steps` as a numbered list with an LED per step. The LED is amber for doing, green for done and dim for todo. A skipped step is struck through.
3. Actions:
   1. Record DI: a clip name field (default the song in lowercase with dashes) and Record, with the line "Guitar volume at 9." beside it. On the split rig the line is "Guitar volume at 9. Stomp the song's switches on the pedal as at a gig." On the swap rig it is enabled only with `lm.cable === "guitar"` and `lm.rig.probed_at` set. Without a probe it says "Probe the loop first: Aux in, then Probe." On the split rig it is enabled with `lm.rig.probed_at` and `lm.rig.hiz_at` set. Without them it says "Probe the loop first." or "Measure the Hi-Z gain first." It always calls `api.lmRecord({ clip, song, patch: id })`, so the split rig gets the open patch's id.
   2. While a record job runs for this patch, a `.lm-marks` list shows `levelmatch.level.marks` as they land. Each line holds the effect (or "marker" on the swap rig), "on" or "off", and the time in VT323.
   3. Clip, start and length fields, and a stomp effects field (comma list of names from v1's chain). The stomp effects field shows only when the clip's `setup` is "swap". Changes call `api.lmSetPatch`. The patch's clip shows its `problems` as `.detail-note.error` under the field.
   4. A version `<select>` (newest first) and "Play through vN" (`api.lmMeasure(id, { version })`). Enabled only with `lm.cable` "aux" or "split", `rig.calibrated_at` set, and a clip with `clipped` 0 and the rig's `setup`.
   5. Listen (`api.lmListen(id, { version })`), enabled only with guitar. On the split rig it is disabled, with the title "Listen needs the guitar in the pedal: switch the rig to one cable".
4. Waveform: `api.lmWave(id, { version: picked, columns: 1200 })` when the picked version has a measure, else `{ columns: 1200 }`. `<WaveView>` with the label "DI and vN".
5. Spectrum: `api.lmSpectrum(id, shown)` where `shown` holds the versions ticked in the versions list (default the newest two). `<SpectrumView highlight={picked}>`.
6. Metrics: a `.plan` panel with `.plan-table`. One column for the reference and one per measured version. A version column whose measure's `clip` has a `setup` other than `lm.rig.setup` gets `.lm-other-rig` (dimmed). The view finds the clip's `setup` in `lm.clips`. A version whose `deltas.vs_previous` is null shows no change line. That happens when the version before used a clip from the other rig. The lines:

| Line | Value |
|---|---|
| Loudness | `loudness_lufs`, LUFS (DI scale) |
| Against reference | `vs_reference_lu`, LU, signed with U+2212 |
| VU | `vu_db`, dB (DI scale) |
| VU top | `vu_top_db`, dB (DI scale) |
| Peak | `peak_db`, dB (DI scale) |
| Recorder peak | `peak_raw_db`, dBFS |
| Crest | `crest_db`, dB |
| Clipped | `clipped`, samples |
| Squash | `squash.vs_empty` as "1.2 : 1" |
| Delay | `delay_ms`, ms |
 Under each version value, its change against the version before in small text. A "matched" badge when `|vs_reference_lu| <= 1`. Every number in VT323.
7. Versions: newest first. Label, `changed` lines, `why`, source ("Claude" or "You"), problems as `.detail-note.error`, a tick box for the spectrum.
8. Notes: Claude's notes newest first, with kind, version and time. Listens as small cards with their levels.
9. The decision bar, `.lm-decide`, sticky at `bottom: var(--claude-h, 0px)`. It holds Approve vN (`.button.primary`), Deny vN, Remove (`.button.danger`), and a note field with Send note. After an approval it adds Save. N is `target_slot ?? saved_slot ?? (id === "ref" ? 1 : lm.next_slot)`. Save says "Save to slot N" and always sends `{ slot: N }`. When `names[N] !== "Empty"` it says "Save over slot N" and sends `{ slot: N, replace: true }`. That is the app's one-click rule, and the old patch is kept. Save is disabled while an earlier queue patch in `lm.queue` is neither saved nor removed, unless this patch has a `target_slot` or a `saved_slot`. The bar then says "Save or remove <song> first: slots follow the set order." Remove is disabled while `saved_slot` is set. Toasts: "Approved v3 of AYGBMG.", "Saved AYGBMG to slot 2. The pedal now plays it. The old patch was kept."

```
cd app && npm run build
✓ built in
```

Commit, staged by path (`git add app/src/components/LevelPatch.tsx app/src/views/LevelMatch.tsx docs/plans/2026-12-02-level-match-engine-b.md`): `feat(app): the level match patch panel with approve and save (#9)`

### B5. The page: guards, start panel, queue

Files: `app/src/views/LevelMatch.tsx`.

Failing build first. Replace the stub's body with the final layout that calls `<StartPanel onState={setLm} />` and `<QueueList lm={lm} current={current} onPick={pick} />` before they exist. TS2304 "Cannot find name 'StartPanel'".

Code outline:

1. A 1 to 3 line opening comment. Imports in the house order.
2. Guards: no connected pedal gives the NoTone-style `.empty.vfd` message. `lm.available === false` gives `lm.problem` in `.empty.vfd`.
3. `StartPanel` has a backup `<select>`, a gig `<select>` and Build the queue. The backups come from `api.backups()`, newest first. The default is "2026-12-02_194655" when listed. The gigs come from `usePedal().gigs.list`, with HALOWEEN as the default. Build the queue calls `api.lmQueue({ backup, gig })`. `ApiError` carries only the message, not the status. So the view spots the rebuild case by an error message that starts with "the walk-through already has work in it". It then offers Start again (`replace: true`), with the line "The old walk-through is kept."
4. `QueueList`: a list of `.lm-item` buttons. Each shows the status LED, the song and the patch name. With no song it shows the patch name once. It also shows `saved_slot ?? target_slot` through `num()`. `.is-open` on the current one, `.is-removed` dimmed. A click calls `api.lmSetPatch(id, { current: true })` so Claude knows what Cameron looks at.
5. Layout, top to bottom: the title "Level match" and the sub "Every song as loud as your UTB strum. One patch at a time." Then the rig bar. Then `.levels`, with the queue on the left and `<LevelPatch>` on the right.
6. `current` follows `lm.current` when it changes, so Claude's `show` brings a patch onto the screen.
7. A new `done` event, seen by `levelmatch.done.n`, gives a toast when it has no error:

| Job kind | Toast |
|---|---|
| `record` | "DI recorded: 81.7 s, 1 stomp." (the count of `marks`) |
| `calibrate` | "Calibrated: playback +1.5 dB, delay 79 ms." |
| `measure` | "v3 measured: 0.4 LU from the reference." |
| `probe` | "Probe passed." |
| `hiz` | "Hi-Z gain: +6.0 dB. Put the aux back in the pedal." |

A result with `problems` (a clip or a version) shows its first problem as an error toast instead.

8. `source.skipped` shows under the queue: "Not in the backup: Ghost".

```
cd app && npm run build
✓ built in
```

Commit, staged by path (`git add app/src/views/LevelMatch.tsx docs/plans/2026-12-02-level-match-engine-b.md`): `feat(app): the Level match screen (#9)`

### B6. Styles and the Claude strip

Files: `app/src/styles.css`, `app/src/components/ClaudeStrip.tsx`.

The failing check here is a class list. This prints every `lm-` class the components use that `styles.css` does not define:

```
cd app && comm -23 <(grep -oh 'lm-[a-z-]*' src/views/LevelMatch.tsx src/components/Level*.tsx src/components/WaveView.tsx src/components/SpectrumView.tsx | sort -u) <(grep -oh '^\.lm-[a-z-]*\|[ ,]\.lm-[a-z-]*' src/styles.css | tr -d ' ,.' | sort -u)
```

Before this task it prints every class. After it prints nothing.

Code outline:

1. `.levels`: grid `290px minmax(0, 1fr)`, gap 32px, `align-items: start`, padding-bottom 30px. In the 760 px block: `minmax(0, 1fr)`.
2. `.lm-rig`: a black unit like `.master` (1px black border, 3px lip, 2px corners). Add `.lm-rig` and `.lm-decide` to the dark-surface selector lists for `.button`, `.button.primary` and glass text fields (styles.css 589-607).
3. `.lm-glass`: like `.scope-glass` without padding, height 160px for the wave and 220px for the spectrum (`.lm-glass.tall`).
4. `.lm-item` with `.is-open` and `.is-removed`, `.lm-steps` with LEDs, `.lm-pass`, `.lm-fail`, `.lm-notes`, `.lm-marks`, `.lm-metrics` inside `.plan`, `.lm-decide` sticky at `bottom: var(--claude-h, 0px)`. `.lm-other-rig` dims a metrics column, as `.is-removed` dims a queue item.
5. Corners 2px at most, no soft shadows, amber text only on glass or black, Michroma only for uppercase labels. Any transition goes inside the reduced-motion rule.
6. `ClaudeStrip.tsx`: add `level_match_status`, `level_match_decisions` and `level_match_job` to `LOOKS`. `describe` cases: `level_match_measure` gives "Measure <patch> v<n>" or "Try a new version of <patch>". `level_match_record` gives "Record DI <clip>". `level_match_listen` gives "Listen to <patch>". `level_match_check` gives "Probe the loop" or "Calibrate". `level_match_hiz` gives "Measure the Hi-Z gain". `level_match_note` gives "Note on <patch>". `level_match_decide` gives "<Decision> <patch>". `level_match_save` gives "Save <patch>" plus " in slot <n>" when a slot is given. `level_match_setup` and `level_match_patch` give "Set up level match".

```
cd app && npm run build
✓ built in
```

Commit, staged by path (`git add app/src/styles.css app/src/components/ClaudeStrip.tsx docs/plans/2026-12-02-level-match-engine-b.md`): `style(app): the Level match screen in the rack look (#9)`

## Verification

1. `.venv/Scripts/python -m unittest discover -s tests`. In the merged worktree that is `../zoom/.venv/Scripts/python.exe -m unittest discover -s tests`. Expected: `Ran 248 tests`, `OK (skipped=2)`.
2. `cd app && npm run build`. Expected: `✓ built in`, with no TypeScript errors.
3. `node --check desktop/release.js`. Expected: no output, exit code 0. No test runs the release build itself.
4. After both tracks merge, a sim run with no hardware. Under `--sim` the backup list holds only the virtual pedal's own temporary backups. So the queue comes from a POST with an absolute path, not from the Start panel:

```
B=C:/Users/camer/g3xn-backups/2026-12-02_194655
../zoom/.venv/Scripts/python.exe -m g3xn.daemon --sim "$B" --port 8399
curl -s -X POST http://127.0.0.1:8399/api/levelmatch/queue -H "content-type: application/json" -d "{\"backup\": \"$B\"}"
```

The reply lists `ref` and the own patches. Under `--sim`, `ref` is the backup's slot 1, so its reference numbers mean nothing. Then open `http://127.0.0.1:8399/#levels`. The rail shows "Levels". Press Aux in and Probe. Press Guitar in and record (SimLoop plays its fake strum). Press Aux in, calibrate, and measure `ref` and one song. Check the waveform, the spectrum, the metrics and the decision bar, and take a screenshot. Under `--sim`, Claude's MCP calls still go to the real pedal, so this run uses the screen only.

Then press Two channels. The rig bar shows "Guitar → Hi-Z channel · aux → pedal", the Hi-Z gain button with its hint, and the second reminder line. Listen is disabled with its tooltip. Press Hi-Z gain. The sim loop has no Hi-Z channel, so the job ends with the error toast "Level match: nothing came back through the Hi-Z channel: ...". Under `--sim` the split flow stops there. No manual run shows the split record panel or its marks before hardware. The Track A split tests cover that flow. Press One cable to go back.
5. The rail link hiding, against an older daemon. `main` has no `/api/levelmatch` routes. Port 8370 is the daemon's default, so close the g3xn app first.

```
git worktree add --detach ../zoom-before main
cd ../zoom-before && ../zoom/.venv/Scripts/python.exe -m g3xn.daemon --sim --port 8370
cd ../zoom-levelmatch/app && npm run dev
```

Open `http://127.0.0.1:5173` (the dev server sends `/api` to port 8370). The rail has no "Levels" link, and the rest of the app works. Stop the old daemon, and start the merged worktree's daemon with `--sim --port 8370`. When the link comes back, the rail shows "Levels". Remove the worktree after: `git worktree remove ../zoom-before`.
6. On the desk PC with Cameron, after the build: the spec's Open questions first, then its Success check. In that run `SoundCard` meets the real BenQ and Rocksmith devices for the first time. The Hi-Z gain, the mute check and the marker check also run on the real G3Xn for the first time. Cameron unplugs and replugs the Rocksmith during the session, then presses Probe, to check the device-list reload.

## Deviations

None here. Track A writes its deviations in `docs/plans/2026-12-02-level-match-engine-a.md`, and Track B in `docs/plans/2026-12-02-level-match-engine-b.md`.
