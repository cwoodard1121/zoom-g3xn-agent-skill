# Track A checklist: level match engine (#9)

Plan: `docs/plans/2026-12-02-level-match-engine.md`. Spec: `docs/specs/2026-12-02-level-match-engine-design.md`.

Track A ticks its tasks and its side of the interface checklist here. A task is ticked once its tests are green, the whole suite passes and the commit is pushed.

## Tasks

- [x] A1. Analysis on synthetic signals (`g3xn/sound.py`, `tests/test_sound.py`, 17 tests)
- [x] A2. Audio: WAV files, devices, the gate and the fake loop (`g3xn/audio.py`, `tests/test_audio.py`, 22 tests)
- [x] A3. Pedal-side hooks (`g3xn/daemon.py` worker, `g3xn/sim.py`, `g3xn/service.py`, `tests/test_levelmatch_hooks.py`, `tests/lm_fixtures.py`, 9 tests)
- [x] A4. The session: queue, plan, notes and decisions (`g3xn/levelmatch.py`, `tests/test_levelmatch.py` StoreTest, 24 tests)
- [x] A5. The jobs: record, probe, Hi-Z gain, calibrate, measure, listen, save (`tests/test_levelmatch.py` EngineTest, 33 tests)
- [x] A6. Daemon routes and the event (`tests/test_levelmatch_daemon.py`, 21 tests)
- [x] A7. MCP tools and the chat (`tests/test_levelmatch_mcp.py`, 9 tests)
- [x] A8. Docs, the extra, the release and the whole suite

## Interface checklist (Track A's side)

A block is ticked here when its Track A route or tool and its named tests are in and green.

- [x] GET /api/levelmatch
- [x] GET /api/levelmatch/devices
- [x] PUT /api/levelmatch/rig
- [x] POST /api/levelmatch/queue
- [x] GET /api/levelmatch/decisions?since=&patch=
- [x] GET /api/levelmatch/patches/{id}
- [x] PUT /api/levelmatch/patches/{id}
- [x] POST /api/levelmatch/probe
- [x] POST /api/levelmatch/hiz
- [x] POST /api/levelmatch/calibrate
- [x] POST /api/levelmatch/record
- [x] POST /api/levelmatch/patches/{id}/measure
- [x] POST /api/levelmatch/patches/{id}/listen
- [x] POST /api/levelmatch/patches/{id}/notes
- [x] POST /api/levelmatch/patches/{id}/decision
- [x] POST /api/levelmatch/patches/{id}/save
- [x] GET /api/levelmatch/job
- [x] POST /api/levelmatch/job/stop
- [x] GET /api/levelmatch/patches/{id}/wave?version=&listen=&columns=
- [x] GET /api/levelmatch/patches/{id}/spectrum?versions=1,3
- [x] POST /api/mode (changed)
- [x] The pedal routes in spec Threads rule 9 (changed)
- [x] event {"type": "levelmatch", "kind": "job" | "level" | "changed" | "done", ...}
- [x] MCP level_match_status
- [x] MCP level_match_setup
- [x] MCP level_match_patch
- [x] MCP level_match_check
- [x] MCP level_match_hiz
- [x] MCP level_match_record
- [x] MCP level_match_listen
- [x] MCP level_match_measure
- [x] MCP level_match_note
- [x] MCP level_match_decisions
- [x] MCP level_match_decide
- [x] MCP level_match_save
- [x] MCP level_match_job

## Deviations

1. A1, `sound.drift`. The plan's outline says drift "returns end lag minus start lag". Test 9 wants 480 ± 2 for a 480-sample stretch over 60 s. The plain difference reads 456, because the two 3 s window centres sit 57 s apart, not 60 s. So `drift` scales the difference by `len / (len - window)` and returns the drift over the whole excerpt. That is also the number `stretch(take, -drift)` needs.
2. A1, `sound.align`. A plain argmax of the cross-correlation read 472.6 on test 9. A clock drift smears the peak into a plateau as wide as the drift across one window, and the argmax lands anywhere on it. `align` now returns the centre of the strongest peak: the correlation-weighted mean lag over the run above half its height. A clean delay still reads as its exact sample (test 8).
3. A1, extra names in `g3xn/sound.py`: `clipped(x)` (samples at or over 0.999, used by `levels`), and `k_weight(x, rate=RATE)` takes the rate that the plan says it refuses. These are Track A internals, not part of the contract.
4. A2, `audio._sd()`. The plan says `_sd()` catches `(ImportError, OSError)`. Tests 20 and 22 replace `_sd` with a function that raises, so the callers catch instead: `devices()` and `installed()` catch both errors, and every other caller turns them into the spec's 400 text "level match has no sound here: it needs numpy and sounddevice: pip install g3xn[levelmatch]".
5. A2, test 16 also checks `SoundCard.record`. Its `position()` reads 0.05 s per block read, and None after. No other test covers `record` on the fake module, and the test count stays 22.
6. A2, extra names in `g3xn/audio.py`: `patch_sound(block, patch)` (SimLoop's default process), `strum()` (SimLoop's default guitar), `TakeGate.seconds` (kept so far, for the `level` event), `TakeGate.fed`, and `SoundCard.names` and `SoundCard.channels`. `SoundCard.close()` and `SimLoop.close()` stop the loop for good, so the engine makes one loop per job.
7. A2, device names match in any case: "benq" finds "BenQ GW2475H (Intel(R) Display Audio)".
8. A2, `SoundCard` finds its output and its input on one device list. A PortAudio reload numbers every device again. So when the input needs a reload, the output's number from before it is stale. Test 19 also checks this case: the Rocksmith replugged, and the stream opens on the BenQ's new number.
9. A1, `sound.levels`. The plan says `offset_db` is added to loudness and VU. A -99 reading means nothing played, so it stays -99 and gets no offset. Peak always gets the offset.
10. A3, `daemon._effect_in`. The plan keeps it as an alias of `service.effect_in` for old callers. The stomp route was its only caller, so that route now calls `service.effect_in`, and the alias is gone.
11. A3, the watcher stamp. The plan says the worker stamps `time.perf_counter()` and passes the events. The spec's contract is `fn(pedal, events)`, so the worker passes no stamp. It calls the watchers first, right after `pedal.events()` returns, so a watcher that stamps its own time on entry gets the same moment.
12. A3, `service.write_patch` checks `problems()` before it keeps the old patch, so a refused write leaves no file in `replaced/`. Its text is `pedal.write`'s: "refusing to write: ...". `write_tone` now goes through it, so a bad tone over a full slot names the bad tone first.
13. A3, `tests/test_levelmatch_hooks.py` has two classes. `HooksTest` (5 tests) needs no worker. `WatchTest` (4 tests) runs a `PedalWorker` and skips without the app extra, as `test_daemon.py` does.
14. A3, `VirtualPedal.press` takes the raw chain position, as `turn_knob` and `set_enabled` do. MS 1959 takes two positions. So in the A4 fixture's p107 chain (Comp, MS 1959, AnalogCho), AnalogCho sits at raw position 3, not 2. A5 tests 23 and 29 press position 3 for AnalogCho.
15. A4, `save`, `slot_for` and `_pedal` came in A4, not A5. StoreTest tests 18 and 21 call `save`. A5 adds the busy refusal to `save`, `build_queue`, `set_rig` and `set_patch`, because no job exists before A5.
16. A4, no job exists yet, so a plan step reads done, skipped or todo. A5 adds `doing` together with the jobs.
17. A4, a gig entry whose backup slot is `reference_from` joins ref's song. It makes no patch, so `reference_from` stays out of the queue.
18. A4, the queue also leaves out the backup's scratch slot (150). Fact 1 puts Cameron's own patches in slots 76 to 149. The scratch slot holds whatever was auditioned last, and the spec never saves to it.
19. A4, `next_slot()` also skips each slot that a queue patch holds as `target_slot`, so two patches never get the same slot.
20. A4, a slot sent to `save` follows the `target_slot` rules: 1 to the last slot, not the scratch slot, and slot 1 for ref only. A save may still land on another patch's `saved_slot`, as the spec says.
21. A4, texts the spec does not give: "a slot is 1 to %d", "slot %d is the scratch slot: pick another", "no Empty slot is left from 2 up: send the slot", "a note needs text" (a note, or a note decision, without text), "a note is a proposal, finding, question or note", "a decision is approve, deny, remove or note", "a stomp is {at_s, effect, on}: %r", "start_s and seconds are 0 or more", and "name the %s device: part of its name is enough". An empty device name matches every device, so it is refused.
22. A4, `approve` and `deny` without a version take the newest measured version. With no measure yet, they take the newest version.
23. A4, a measure whose clip is from the other rig reads on another scale. So its `vs_reference_lu` and `deltas.vs_reference` are null, and it gets no problem 3. A listen's `vs_reference_lu` reads only on the swap rig, because Listen runs only there.
24. A4, a WAV dropped into `di/` without a `.json` gets its numbers and `problems: []`. The spec says "Its numbers ... are worked out once". A `.json` that does not load counts as missing, and its numbers are worked out again. A WAV that does not read is left out of `clips`. So `state()` never fails on a clip.
25. A4, ref's v1 has the label "v1 from pedal slot 1". A backup patch's v1 has "v1 as backed up".
26. A4, fixtures. `temp_folder(test)` and `backup_folder(test)` take the test case, so their folders go away with it. `volume_gain` waits for A5, its first user. The fixture UTB is Comp, MS 1959 (hidden knob 8 at 1) and AnalogCho (off), at patch volume 109. The hooks test's own helper is now `chorus_and_amp`, so it does not clash with `lm_fixtures.utb`.
27. A4, `StoreTest` also skips without the app extra, because it runs a `PedalWorker`.
28. A5, calibrate storage. Every finished calibrate keeps its numbers and sets `calibrated_at`, also when a check failed. Measure waits for a calibrated rig: `calibrated_at` set, every calibrate check passed, and on the split rig `hiz_at` set. The plan step reads done on the same rule. A failed dial check is applied last, so it clears `calibrated_at` and `probed_at` after the calibrate stored them.
29. A5, probe. A chirp level comes back when its peak is 20 dB over the silence. `back_db` is the return's peak, `gain_db` its least-squares gain against the chirp, and `snr_db` is `back_db` minus the noise. The marker and mute pings play at the top level that came back with no clipped sample. A probe with no level back ends with the `NOTHING_BACK` text. A failed probe keeps the last `probed_at`. Only a failed dial check clears it.
30. A5, `busy()` returns the running job's kind, or None. The busy text names that kind: "level match is busy (listen): wait, or stop it first".
31. A5, stop. `stop(keep=True)` keeps the take so far for record and listen only. Probe, Hi-Z gain, calibrate and measure end with the error "stopped" and keep nothing. `close()` is `stop(keep=False)`. `stop` returns `{"job"}`: the job still running after 5 s, else null.
32. A5, the Hi-Z gain job leaves the scratch slot on the Empty patch at patch volume 0. The next probe or calibrate puts its own patch there first.
33. A5, `devices()` comes with its route in A6. No A5 test calls it.
34. A5, record marks and cuts. The watcher reads the pedal's echoes on each idle pass and the edit buffer every 0.1 s. A mark sits at the last sample of the last block recorded before the watcher saw the change. A cut keeps the take up to 0.5 s before it, with the problem "the pedal left the scratch slot at N s: the clip ends there" (or "the scratch slot changed at N s: ..."). A cut with nothing kept ends the job with that text and ": nothing was recorded".
35. A5, new versions. A measure writes its new version only when the measure finishes, so a failed or stopped measure leaves no version. Changes or volume without `from_version` build on the newest version. Changes or volume with `version` are refused: "changes and volume make a new version: send from_version, not version". So no unmeasured p107 v2 exists, and test 16 checks the "has no measure yet" text on p106 v1.
36. A5, stored measures. `deltas` holds only `vs_previous`, and the measure holds no `vs_reference_lu`, because the read works them out (deviation 23). `vs_previous` compares with the newest earlier measured version, and reads null when that one played a clip from the other rig. `measure.seconds` is the excerpt's real length. `measure.stomps` holds only the stomps inside the excerpt, with `landed_s` in clip seconds and null for a skipped stomp.
37. A5, calibrate. `seconds=0` plays to the clip's end. The gain solve plays the excerpt once to solve, then once more to confirm with the marker switch at the midpoint. The level check reads the confirm pass. The eq plot draws the DI and the take.
38. A5, Hi-Z gain. The gain is the median over the levels that came back, and the snr check reads the last level played. A pass that moves the gain by more than 0.5 dB gives every split clip recorded before it the unknown dial problem. A pass clears `calibrated_at`, `loop_db` and `dial_at`, because the playback gain changed.
39. A5, texts the spec does not give: "solve is gain or offset", "start_s is past the end of %s (%.1f s)", "%s has no listen %d", "a knob change needs a value: %r", and the passed and failed texts of the delay, gain, echo, clipping, marker, mute, level, response, null and snr checks.
40. A5, extra names: `sound.echo_db(ref, rec)` and `sound.tones(x)` for the probe's echo and hum, and `audio.TOO_HOT`, the text that `_padded` and the engine both give for a playback that clips.
41. A5, tests. The split tests play the synthetic DI 6 dB softer: `split_first()` halves it, and so does test 29. The tests' Hi-Z channel adds 6 dB, and the DI's 0.5 peak would then read as clipped.
42. A6, save and the gig lock. `LevelMatch.save` takes `check(slot)`, and the daemon passes its gig lock check. It runs after the busy, approved and replace checks and after `slot_for`. So the lock check reads the slot that is really written, and busy still comes first.
43. A6, `/api/tuner/read` also answers 409 busy during a job. The spec lists `/api/tuner` only. The tuner mutes the pedal, so a tuner read during a take spoils the take.
44. A6, `Backups._path_of` is now the public `Backups.folder(name)`. The queue route uses its name checks for a backup's name and takes an absolute path as it is. Any other name answers 400 "there's no backup folder 'NAME'".
45. A6, `PUT /patches/{id}`: a null field other than `clip` and `target_slot` counts as left out.
46. A6, a text the spec does not give: "versions is a list of version numbers: versions=1,3", for a spectrum `versions` that is not a list of numbers.
47. A6, the daemon's `playing()` and the engine's `heard()` share one helper, `tried(view, source, reason, merge)`. `source_of(request)` reads the `x-g3xn-source` header. `heard()` posts `tried` to the event loop, so live and history events leave in order.
48. A6, tests. `lm_fixtures.temp_folder` and `backup_folder` also take a test class, so a class's daemon and backup last for the class. `RoutesTest` starts a daemon per test, so the cable starts unsaid in each. `test_rig_and_cable` also checks `GET /devices` on the fake module. `BusyRoutesTest` plays a 30 s synthetic DI at real time and stops the listen after each test. The tests' daemons get footswitches that list no MIDI inputs.
49. A7, `level_match_patch` sends only the arguments given. `clip=""` sends null (no DI), and `target_slot=0` sends null (none). `show=False` sends `current: false`, which changes nothing.
50. A7, a text the spec does not give: "kind is probe or calibrate", for `level_match_check` with another kind.
51. A7, `level_match_job(stop=True)` stops the job and then reads `GET /job`, so it returns `{job, last}` as the spec's table says. With `wait` it waits after the stop. Past `WAIT_SECONDS`, a waiting `level_match_job` returns `{job, last}` with the job still running.
52. A7, `level_match_setup` with no rig field and no backup returns `GET /api/levelmatch`. A gig goes only with a backup, because the queue needs one.
53. A7, tests. `ToolsTest` starts a daemon per test with a 30 s synthetic DI at 8 times real time, so the default calibrate excerpt (15 s from 5 s) fits. `use_daemon` also unsets `G3XN_DAEMON`. `test_status_and_setup` also checks `playback_gain_db` and the "no patch" error. `test_listen` records 2 s.
54. A8, `uv.lock`. The committed lock was older than `pyproject.toml`. It had no `voice` extra, and its project version read 0.1.0. So `uv lock` also adds the voice extra's packages (faster-whisper and what it needs) and the version 0.3.1. Nothing else in the lock changes.
55. A8, the SKILL.md tools sit in their own "Level match" section with its own table, after "Gigs", because they work only while the app runs.
56. A6, a test added after review. `test_notes_decisions_save` also loads a gig into slot 3 and locks it. Level match save into slot 3 then answers 409 with the lock text (spec edge case 11). The test count stays 21.
