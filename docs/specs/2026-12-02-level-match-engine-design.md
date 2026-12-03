# Level match engine and the Levels screen (#9)

## Goal

Cameron goes through every patch from the 2026-12-02 backup, one patch at a time. For each patch the app records his DI and plays it back through versions of the patch. It measures loudness, squash and EQ, and shows waveforms and spectra. Claude proposes changes in chat. Cameron approves, denies or removes in chat or on the Levels screen. Every kept patch comes out as loud as Cameron strumming UTB, without clipping.

It works on two rigs. On the swap rig one cable moves between the guitar and the aux. On the split rig the guitar has its own mixer channel and nothing moves. Level match is an optional part of the app, so a friend can install it on its own.

## Facts

1. The pedal was wiped on 2026-12-02 on purpose. Every old patch is in `~/g3xn-backups/2026-12-02_194655`: 150 `.zptc` files, 66 of them Cameron's own in slots 76 to 149.
2. Pedal slot 1 holds UTB v4, the approved reference. It came from backup slot 94.
3. The HALOWEEN gig is the saved gig `new-gig-c9d401`. It lists 17 songs. Each entry's `from_slot` (106 to 134) is the backup slot of its patch. In `g3xn/gig.py`, `from_slot` is where a song's patch comes from, and `slot` pins where it goes. In this gig both are equal.
4. The trial rig is in `docs/research/level-match-trial.md`. The BenQ monitor jack feeds the aux cable into the pedal input. The pedal feeds the mixer, and the mixer's monitor out feeds the Rocksmith adapter. Both devices run WASAPI at 48 kHz. Round trip 79 ms. The loop is flat within 0.5 dB from 80 Hz to 4 kHz. Playback gain +1.5 dB. Recorder offset 3.27 dB at monitor dial 5. The Empty patch reads a squash slope of 1.03. The trial probe read 78.7 to 79.6 ms across its chirp levels.
5. Tone JSON loses hidden knob values. `Patch.from_dict(service.tone(p))` fails `pedal.same_sound` for 22 of the 66 own patches. On UTB the MS 1959's ninth stored knob value goes from 1 to 0.
6. The G3Xn does not always report a footswitch on/off (comment in `PedalWorker._poll_current`). The worker reads the edit buffer once a second between jobs. Nobody has checked yet on hardware that an edit-buffer read catches a physical footswitch press.
7. `VirtualPedal` has no sound. It cannot fake an effect footswitch either.
8. numpy and sounddevice are only in the `voice` extra. The venv has no scipy, soundfile or pyloudnorm.
9. The prototype scripts in `tools/levelmatch/` run at module top level. They hard-code the G3Xn and `~/.g3xn/levelmatch`. Their drift check searches positive lags only. Their stomp clock is wall time, not the audio position. Nothing puts a stomped effect back after a take.
10. One pedal worker thread runs every pedal action. A long job blocks every other pedal action and the watch loop.
11. MCP calls to the daemon time out after 300 s.
12. Paired phones reach every `/api` route except `/api/remote*` and `/api/github*`.
13. `Pedal.stomp` sends its edit with `any_slot=True`. It switches an effect in whatever patch plays, and autosave stores it. `Pedal.set_enabled` refuses with `PedalError` when the pedal is off the scratch slot. The prototype `measure.py` used `set_enabled`.
14. The G3Xn model has `check_live_edits=False` (`g3xn/models.py`). On the scratch slot, `pedal.push` sends only live edits and never reads them back. `VirtualPedal.live_edits_work = False` makes the virtual pedal drop them.
15. `History` has its own lock (`g3xn/history.py`).
16. sounddevice reads PortAudio's device list once, when it loads. The trial found that replugging changes the WASAPI devices. Nobody has checked yet that a reload finds a replugged device.
17. After the trial, Cameron changed his rig: "go DI to a different port on my mixer then we dont have to swap the aux all the time". His guitar now goes into its own mixer channel with Hi-Z switched on. The aux cable stays in the pedal input for good. Both mixer channels feed the monitor out into the Rocksmith. Nothing on this rig has been measured yet. Every number in Fact 4 is from the swap rig.
18. `desktop/release.js` freezes the daemon with PyInstaller. It passes `--exclude-module numpy` and `--exclude-module sounddevice`, because push to talk is left out of the release. `voice.voice_installed()` also needs faster_whisper, and the release excludes that too. sounddevice keeps its PortAudio DLL in the `_sounddevice_data` package. g3xn imports sounddevice inside functions, so PyInstaller cannot see it.

## Decisions

These are Cameron's. They are not reopened here.

| Question | Options | Choice |
|---|---|---|
| What does "same volume" mean? | peak level / VU level / perceived loudness | Perceived loudness: BS.1770 K-weighted and gated. The VU-style 300 ms level shows next to it |
| As loud as what? | equal patch gain / song loudness | Each song comes out as loud as Cameron strumming UTB |
| Past patch volume 120? | gain before the amp / lower the set and raise a level effect after the amp | Lower the whole set and raise a level effect after the amp (OutputBST, Gt GEQ 7 VOL, amp VOL). Minimal clipping. Guitar volume 9 is the standard for every recording |
| Compression? | one setting for the set / per song | Light and per song, without heavy squash plus make-up gain. Claude researches each song's target and proposes. Cameron listens and approves |
| Modes? | walk-through / do-it-all | Both. This build is the walk-through: per patch, remove or enhance, approve in chat or on the screen. The do-it-all mode comes later |
| Slot layout? | keep the old slots / pack them | UTB in slot 1, then kept patches in the HALOWEEN gig's set order, then the rest, no gaps |
| Test signal? | test tones / Cameron's playing | Cameron's dry guitar, recorded through the Empty patch (cable state "guitar in"). Then the aux cable goes into the pedal input (cable state "aux in"), and the PC replays the take through any patch, left channel only. On the split rig the guitar records through its own mixer channel, and the aux stays in the pedal input |
| Stomps inside a song? | typed times / a dummy stomp | On the swap rig: while Cameron records a DI, the Empty patch carries a marker effect that changes nothing. He stomps it. The engine logs the moment and replays the real effect's on/off at that moment |
| Backend only, or the GUI too? | backend / both | Both. A new Level match screen in `app/src`, in the existing look |
| Which rig? | swap the one cable between guitar and aux / give the guitar its own mixer channel | Both, as two rig setups. Split is Cameron's rig now: the guitar goes into its own channel with Hi-Z on, and nothing moves (Fact 17). Swap stays, because only it has been measured on hardware |
| What does Cameron play on the split rig? | the patch / dry | Dry. The PC replays the take through the pedal afterwards. His words: "i trust the recorded sound", "i dont even wanna play the patch on my guitar", "i wanna just bang out patches like this" |
| How is it installed? | in every install / an optional part | An optional part a friend can install on its own, without a redesign: "make sure this is modulated so then my friend can install this specific part of the app ... dont redesign it" |
| How does the split rig set its playback level? | the Hi-Z gain with the aux moved / a take and a calibrate with solve gain | Both. Cameron, 2026-12-03: the Hi-Z channel boosts as much as the pedal channel, so calibrate by Gain on the split rig instead of moving the aux |

## Design choices made here

| Question | Choice | Why |
|---|---|---|
| How is a version kept? | As `.zptc` bytes. Tone JSON is for display only | Fact 5 |
| How are dummy stomps caught? | A watcher hook in the pedal worker. Between jobs it reads edit echoes, and it reads the edit buffer every 0.1 s | Fact 6. A job per poll emits two status events and floods the event queue |
| Which marker effect? | On the swap rig: Gt GEQ 7 at chain position 1. Every band is at 24 (0 dB), VOL 80, stored off | Nobody has measured that it is silent. Probe measures it before any DI is recorded and reports `marker_db`. Calibrate checks it again |
| How does a stomp reach the pedal? | `pedal.set_enabled(position, on)`, never `pedal.stomp` | `set_enabled` refuses off the scratch slot, so a stomp never lands in a real patch (Fact 13) |
| Is a push trusted? | No. After each push in measure and listen, the engine reads the edit buffer back. On a difference it writes the whole patch | Fact 14 |
| What clock do stomps use? | The audio sample position, for marks and for replays. Each replayed stomp keeps its landed time | Fact 9 |
| Which `min_seconds` default? | 20, not the trial's 30 | So a short UTB strum ends on quiet |
| Is the cable state kept? | No. It starts null each time the app starts | Cameron can move the cable while the app is closed |
| How does long work run? | Jobs on the engine's own thread. A route starts a job and answers at once. Events report progress. MCP tools wait by polling | Facts 10 and 11 |
| Which pedal? | The G3Xn only | The marker effect and every trial number are G3Xn facts |
| Where does UTB come from? | Pedal slot 1, as the queue item `ref`. Backup slot 94 stays out of the queue | Fact 2 |
| Which slot does a kept patch get? | Its `target_slot` when set. Else the slot it was saved to before. Else the lowest Empty slot from 2 up at save time. The scratch slot never. Without a slot in the request, save waits until every earlier queue patch is saved or removed | Saving in queue order packs the set in set order with no gaps (Decisions: slot layout) |
| May a paired phone use it? | Yes, like every other pedal route | Cameron holds the guitar at the desk. Approving from the phone saves a walk to the PC. Every write keeps the old patch |
| Sound in tests and under `--sim`? | None by default. `--sim` gets `SimLoop`, a fake loop over the virtual pedal. Tests inject `SimLoop` with their own process function | Tests never open an audio device |
| Who owns audio streams? | `g3xn/audio.py`, one stream at a time, owned by the engine. `voice.py` stays as it is | One owner for this feature. Merging the two is later work |
| Dependencies? | Analysis in numpy only. A new extra: `levelmatch = ["numpy>=1.24", "sounddevice>=0.4"]` | Fact 8 |
| Is the rig setup kept? | Yes, in `session.json`. A fresh rig is `swap` | The split rig stays wired. The cable state is still not kept |
| What does the pedal play during a split DI? | The patch's newest version (for `ref`, its approved version) at patch volume 0 on the scratch slot | The pedal stays silent on the shared monitor bus while Cameron plays dry. He stomps the song's real footswitches, as at a gig |
| How are split stomps caught? | The same watcher. It logs every effect's on/off change with the effect's name. Those marks become the patch's stomps | No marker to translate. Typed stomps stay a first-class fallback, because nobody has proven the poll catches a footswitch press (Fact 6) |
| Is the mute checked? | Yes. A split probe plays the Empty patch at patch volume 0 and needs a return 40 dB under volume 100 | A pedal that is not silent adds its noise to every split DI |
| How does a split DI reach the pedal at guitar level? | One of two ways. A one-time Hi-Z gain job measures the Hi-Z channel, and `playback_gain_db` is minus that gain. Or a calibrate with solve gain plays a split take through the Empty patch and solves `playback_gain_db` so the return equals the take (`rig.gain_at`) | The DI comes through the Hi-Z channel, so taking its gain off gives the guitar's own level. The gain solve takes off the pedal channel's gain instead. That is the guitar's own level only when both channels boost the same, which is Cameron's word on his mixer (Decisions) |
| Which scale do split takes read on? | The DI's. Calibrate sets `offset_db` to the Hi-Z channel's gain over the pedal channel's. A split clip's `offset_db` is 0 | One monitor dial feeds both channels. A dial move changes both the same |
| How is a monitor dial move caught on the split rig? | `loop_db`, stored by the first passing calibrate after a Hi-Z gain, and by every passing calibrate with solve gain. Then a `dial` check on every later probe and calibrate. A failed dial check flags the clips recorded since `rig.dial_at` | The dial also moves the Hi-Z gain, so the DIs and the playback gain stop matching |
| Can a clip cross rigs? | No. Each clip keeps its `setup`. Calibrate and measure refuse a clip from the other rig. The reference reads null on the other rig | Their scales differ. Today's trial numbers are on the swap scale (Fact 17) |
| How does the app hide level match when it is not installed? | `installed` in `GET /api/levelmatch`. The rail shows "Levels" only when it is true | A friend installs it as an optional part. Nothing else in the app changes |
| Is level match in the release zip? | Yes. `desktop/release.js` keeps numpy and sounddevice with its PortAudio DLL | The release zip runs on a computer with no Python, so it is the easy install. Fact 18 |

## Design

### The walk-through

1. Cameron opens Levels. He picks the backup and the gig, and presses Build the queue. The queue starts with `ref`, UTB from pedal slot 1. The gig's songs follow in set order, then the rest of his patches by backup slot.
2. He presses Aux in, then Probe. The probe checks the loop: delay, gain, noise, hum and echo. It also checks that the marker effect changes nothing. Record stays refused until a probe passes.
3. He plugs the guitar into the pedal, presses Guitar in, and sets the guitar volume to 9. He records a short strum DI for `ref`. Then he records a DI for the first song. He stomps the marker where the song switches an effect.
4. He presses Aux in and moves the cable. He presses Calibrate. The engine solves the playback gain, finds the delay and the Empty baseline, and checks the marker again.
5. He measures `ref` v1 with the strum DI. That sets the reference loudness for the set.
6. For each patch: the engine measures v1 (the patch as backed up). Claude researches the song and posts a proposal note. Claude makes v2, v3 and so on, one or two knobs per round. Each version plays the whole DI through the pedal with the stomps in place. Cameron hears it through his speakers.
7. Cameron answers in chat or on the screen: Approve, Deny with a note, Remove, or Note. Claude reads his decisions back.
8. An approved version is saved to its slot. The next patch starts at step 3 with its own DI.

On the split rig, steps 2 to 4 go this way instead. The other steps stay the same.

1. Cameron presses Two channels once. He turns the guitar volume to 0 and presses Probe. The probe checks the loop and that patch volume 0 mutes the pedal. (The other way to set the playback level: one time only, he plugs the aux into the Hi-Z channel and presses Hi-Z gain, then puts the aux back and probes.)
2. The guitar stays in the Hi-Z channel at volume 9. He records the UTB strum DI for `ref` again, then the first song's DI. The pedal plays that song's patch at volume 0. He stomps the song's real switches, as at a gig. Claude reads the logged stomps back to him before the first measure.
3. He turns the guitar volume to 0 and presses Calibrate. The first calibrate solves the gain: it plays the take through the Empty patch and sets the playback level. It finds the delay and the Empty baseline too. Later calibrates solve the offset and check the monitor dial. After a Hi-Z gain, the first calibrate solves the offset.

The guitar stays in the Hi-Z channel the whole time, so its hum reaches the return. The rule on the split rig: "Guitar volume at 0 while the pedal plays." That means Probe, Calibrate and Measure. Only Record wants volume 9.

### The rig, its setup and the cable state

The rig holds the setup, `swap` or `split`. It holds the output device name, default "BenQ", and the input device name, default "Rocksmith". Each is part of a WASAPI device name. The rig also holds the playback gain, the recorder offset, the delay and the Empty baseline. On the split rig it also holds the Hi-Z gain and the loop gain. It also holds `dial_at`, the time of the last passed dial check. A fresh rig is setup `swap`, output BenQ, input Rocksmith, `playback_gain_db` 0, `offset_db` 0. `delay_ms`, `baseline_slope`, `hiz_gain_db`, `hiz_at`, `gain_at`, `loop_db` and `dial_at` are null. Devices are found by name on the "Windows WASAPI" host API, never by number. When a name is not found and no stream is open, the engine reloads PortAudio's device list once. Then it looks again (Fact 16).

The setup says how Cameron wired the rig:

| Setup | Screen name | Wiring |
|---|---|---|
| `swap` | One cable | One cable moves. Guitar in: the guitar is in the pedal input, and the DI records through the DI patch with the marker. Aux in: the aux cable is in the pedal input |
| `split` | Two channels | The guitar is in a mixer channel with Hi-Z switched on. The aux stays in the pedal input. Both channels feed the monitor out into the Rocksmith. Nothing moves |

Cameron picks the setup on the Levels screen. Claude cannot set it: `PUT /rig` refuses a setup sent with `x-g3xn-source: claude`. The setup is kept in `session.json`. A new setup clears `calibrated_at`, `probed_at` and `gain_at`. It sets `offset_db` to 0, because the offset means something else on each rig. It sets the cable state to null. Going to split also sets `playback_gain_db` to `-hiz_gain_db` when `hiz_at` is set. Going back to swap keeps that gain. `calibrated_at` is then null, so the first swap calibrate must solve the gain (see Calibrate and probe). That brings the swap gain back.

On the split rig the playback gain comes only from the Hi-Z gain or a calibrate with solve gain. `PUT /rig` refuses `playback_gain_db` there with 400 `"the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain"`.

On the swap rig the cable state is `guitar`, `aux` or `null` (not said yet). Cameron sets it with the Guitar in and Aux in buttons. Claude cannot set it: `PUT /rig` refuses a cable sent with `x-g3xn-source: claude`. The engine cannot see the cable. The state gates each action. The cable is not kept: it starts null each time the app starts. On the split rig the cable state reads `split`, and `PUT /rig` refuses a cable.

| Action | Swap needs | Split needs |
|---|---|---|
| Record a DI | `guitar`, and a passed probe | a passed probe and a patch (no playback level yet: a gain solve plays a take, so the take comes first) |
| Listen | `guitar` | refused: the guitar is not in the pedal |
| Probe, Measure | `aux` | nothing more |
| Calibrate | `aux`, and a DI of the swap rig | a DI of the split rig. An offset solve also needs the playback level (`rig.hiz_at` or `rig.gain_at`) |
| Hi-Z gain | refused | nothing more (Cameron moves the aux into the Hi-Z channel first) |
| Notes, decisions, save, patch settings, queue | either, or none | nothing more |

Playback puts the signal on the left channel only. The right channel stays silent. A stereo plug in the mono pedal jack shorts the right channel, so a silent right channel is harmless.

### The DI patch and the dummy stomp (swap)

The DI patch is an Empty patch named "LM DI" with the marker effect at chain position 1, stored off. Patch volume 100, the same as the pedal's Empty patch. On the swap rig the engine auditions it on the scratch slot before it records a DI, calibrates or probes.

While a DI records, the engine adds a watcher to the pedal worker. On each idle pass (about every 50 ms) the watcher reads the pedal's edit echoes. Every 0.1 s it also reads the edit buffer. When the marker's on/off state changes, it logs a mark. The recorder stamps each 50 ms audio block with `time.perf_counter()` and its first sample number. A mark's time is the sample position when the change was seen. It counts seconds from the start of the clip. A change before the take's first kept sample is clamped to `at_s` 0, on both rigs. Marks are accurate to about 0.15 s. Claude or Cameron can edit the stomps of a patch afterwards.

The watcher also compares each edit-buffer read with the DI patch, ignoring the marker's on/off (`same_sound` with the marker set alike). A difference means another client or the pedal changed the scratch slot. The take then ends there. The clip keeps the audio up to 0.5 s before that moment, and its `problems` gets `"the scratch slot changed at %.1f s: the clip ends there"`.

Each patch has `stomp_effects`: the real effects the marker stands for, for example `["AnalogCho"]`. Setting them builds the patch's `stomps` from a swap clip's marks. Each mark becomes one stomp per effect, with the same time and on/off. `stomps` can also be set directly, like the trial's `61.7=AnalogCho:on`.

When the pedal leaves the scratch slot during a DI recording, the take ends there. The clip keeps the audio up to 0.5 s before that moment. Its `problems` gets `"the pedal left the scratch slot at %.1f s: the clip ends there"`. This holds on both rigs.

### The split DI and real stomps (split)

On the split rig, `POST /record` needs `patch`. Without it, it answers 400 `"the split rig records a DI for one patch: send patch"`. The engine puts that patch's newest version on the scratch slot, with patch volume 0. For a fresh patch that is v1, the backup bytes. For `ref` it is the approved version. Patch volume 0 keeps the pedal silent on the shared monitor bus while Cameron plays dry. Cameron stomps the song's real footswitches, as at a gig.

The watcher works as on the swap rig, with two changes. It logs every effect's on/off change, not only the marker's. Each mark carries the effect's name: `{at_s, on, effect}`. It compares each edit-buffer read with the split DI patch, ignoring every effect's on/off, not only the marker's. A volume or knob change still ends the take with `"the scratch slot changed at %.1f s: the clip ends there"`.

A split clip's marks become the patch's stomps directly: one stomp per mark, with its effect, time and on/off. The engine checks each mark's effect against the chain a split DI plays. That is the patch's newest version, for `ref` its approved version. So a mark for an effect Claude added in v3 stays valid. `stomp_effects` stays for swap clips, and it changes nothing for a split clip. Typed stomps stay a first-class fallback: `PUT /patches/{id}` with `stomps`, or Claude's `level_match_patch(stomps=...)`. Nobody has proven yet on hardware that the edit-buffer poll catches a physical footswitch press (Fact 6).

### The clip's scale, clipping and noise

Each clip stores its `setup`, the rig's setup when it was recorded. A clip without the field reads as `swap`, so the trial clip is a swap clip. Calibrate and measure refuse a clip whose setup differs from the rig's, with 409 `"%s was recorded on the %s rig: record it again, or switch the rig back"`. Cameron records the UTB reference strum again on the split rig. The trial's numbers are on the swap scale.

Each clip stores `offset_db`. On the swap rig it is the rig's `offset_db` when it was recorded. A clip without the field reads as 0. It says how far the monitor dial sat below the dial of the last gain solve. On the split rig a clip's `offset_db` is always 0. Every playback sends a clip at `rig.playback_gain_db + clip.offset_db`, so the DI reaches the pedal at guitar level. Wherever a take is compared with its DI (`vs_di`, `eq_vs_di`, `null_db`, the squash input), `clip.offset_db` is added to the DI's levels.

The recorder counts `clipped` samples on the raw stream, at or over 0.999, before the WAV is written. When `clipped` is over 0, the clip's `problems` gets `"the DI clipped %d samples: turn the monitor dial down, calibrate (offset), and record it again"`. Measure and calibrate refuse such a clip with 409 `"%s clipped while it was recorded: record it again"`.

Each clip stores `noise_db`: the 10th percentile of the 50 ms block RMS over the kept take, in raw dBFS. Above -60 dBFS the clip's `problems` gets `"the DI has %.0f dBFS of noise under the playing: check the pedal's mixer channel is silent and no Windows sound plays"`. This holds on both rigs. Measure and calibrate do not refuse such a clip.

### Measuring a version

1. The engine checks the cable (`aux`, or the split rig), the calibration and the patch's DI clip. It checks that no job runs. The clip must exist, come from the rig's setup and not have clipped.
2. It cuts the excerpt from the clip (`start_s`, `seconds`, 0 = to the end) and applies `rig.playback_gain_db + clip.offset_db`. It refuses when the peak passes 0.99.
3. It works out each stomp effect's state at `start_s` from the stomps at or before `start_s`. A pedal job pushes the version, in that state, onto the scratch slot (`pedal.push`). The same job reads the edit buffer and compares it with that patch (`same_sound`). On a difference it calls `pedal.audition(patch)`, which writes the whole patch.
4. The engine thread plays the signal with 0.3 s of silence before and 1.0 s after, and records the return.
5. A stomp thread watches the loop's play position. 0.02 s before each stomp is due, it submits `pedal.set_enabled(position, on)` to the pedal worker. After the job ends, it stores `landed_s`. When the pedal is off the scratch slot, `set_enabled` raises `PedalError`. That stomp and every later one are skipped, with `landed_s` null, and the take goes on. Any other failure of a stomp job (a missed reply, a stall) is skipped the same way and never ends the stomp thread. Every short pedal job waits at most 30 s. Past that the job ends with `"the pedal did not finish <what> within 30 s"`. A pedal job still queued then is cancelled, and the worker skips it, so it never runs late. A pedal job the worker already started runs to its end, and its answer is dropped.
6. During the take, a watcher logs the first `patch` event off the scratch slot, at the play position. When the take ends, a pedal job reads `pedal.current()` and the edit buffer. Off the scratch slot it adds problem 6. Its time is the watcher's, else the first refused stomp's due time, else the end of the take. On the scratch slot it compares the buffer with the version in its state at the end of the excerpt (`same_sound`). A difference adds problem 7.
7. A pedal job pushes the version again, with the same read-back as step 3. Every stomped effect is back in its stored state. This step runs in `finally`, after a stop or an error too. It skips when the pedal is off the scratch slot, because a push there switches slots. The next push puts the scratch slot right.
8. Analysis: alignment, drift correction, levels, squash, EQ, spectrum and problems (see Levels below).
9. It writes the take WAV, the wave PNG and the EQ PNG, and updates the session. It emits `changed`, then `done` with the version.

`position()` is seconds of the padded signal sent so far, lead included, and None when idle. During a record it is seconds since the stream started. `landed_s` is clip seconds: `start_s + position - lead` when the stomp job returned.

A version comes from one of three places. `version: n` measures an existing version again. `from_version: n` with `changes` and `volume` makes a new version from version n's bytes. `tone` makes a new version from tone JSON (hidden knob values then take defaults). With none of these, the newest version is measured. The engine writes `changed` for a new version in the pedal's knob names: `"Comp ATTCK 1 → 0"`, `"Patch volume 109 → 104"`, `"AnalogCho on → off"`. It uses the catalog's display text when the knob has one.

The reference is the measure of `ref`'s approved version. A measure of `ref`'s approved version sets it. Other `ref` measures do not. The reference reads null while its clip's setup differs from `rig.setup`. `vs_reference_lu`, `deltas.vs_reference`, `loudness_gap_lu`, `LmListen.vs_reference_lu`, `matched` and problem 3 are worked out from the stored levels each time a patch is read. They are never stored, so an earlier match never shows a stale number.

### Calibrate and probe

On the swap rig, probe plays through the DI patch. It records 3 s of silence for noise and hum. Then it plays 60 ms log chirps from 150 Hz to 5 kHz. The chirp levels are -46, -40, -34, -28, -22 and -16 dBFS. It stops raising the level when the return peak passes -12 dBFS. Each level reports delay, return level, gain, signal-to-noise, the strongest echo after 20 ms, and clipped samples. Then it plays the highest level that passed twice more, marker off and then marker on (`pedal.set_enabled(0, ...)`). It reports `marker_db`, the second return against the first. The marker goes back off in `finally`. A probe whose checks all pass sets `rig.probed_at`. A probe that fails a check, or ends with an error, clears it. Record answers 409 `"probe the loop first: the marker is not checked yet"` until then.

On the split rig the probe puts the Empty patch on the scratch slot at patch volume 100. It has no marker. The probe plays its chirps through that patch. The delay, gain, echo and clipping checks run as on the swap rig. There is no marker check, and `marker_db` is null. Then it plays the highest level that passed once more, through the Empty patch at patch volume 0. It reports `mute_db`: that return against the volume-100 return. The Empty patch goes back to patch volume 100 in `finally`. On the swap rig `mute_db` is null. Until a split probe passes, record answers 409 `"probe the loop first: the mute is not checked yet"`.

The first column is each check's `name`.

| Probe check | Rig | Pass |
|---|---|---|
| delay | both | each level within 10 ms of the median (each chirp opens its own stream, and streams start up to ~6 ms apart) |
| gain | both | the same on every level within 0.5 dB |
| echo | both | no echo above -30 dB |
| clipping | both | 0 clipped samples |
| marker | swap | `marker_db` within 0.2 dB |
| mute | split | `mute_db` under -40 dB |
| dial | split, once `rig.loop_db` is set | the loop gain within 0.5 dB of `rig.loop_db` |

Calibrate plays a DI excerpt. The default is the newest clip of the rig's setup, from 5 s, for 15 s. When the body names no clip and the rig's setup has none, calibrate answers 409 `"record a DI on the %s rig first: calibrate plays one"`. It compares each half with the DI. It refuses a clip that clipped while it was recorded, and a clip from the other rig. On the swap rig it plays through the DI patch. Halfway through, it switches the marker on with `pedal.set_enabled(0, True)`. It switches it off again in `finally`.

1. `solve: "gain"` sets `playback_gain_db` so the return equals the DI, and `offset_db` to 0. It plays a second pass to confirm. It is the default until the playback gain is solved on the rig: on the swap rig while `calibrated_at` is null, on the split rig while `hiz_at` and `gain_at` are both null. An offset solve then answers 400 `"calibrate with solve gain first: the playback gain is not solved on this rig"`. A setup change clears `calibrated_at`, so no swap measure runs at the split gain. Calibrate at the same monitor dial setting the DI was recorded at. The solve keeps the scale the clips and the stored measures are on. A clip recorded at offset c plays at the solved gain, so the solve stores `playback_gain_db` as the solved gain less c, and `offset_db` as c. Clip offsets do not change. A solved gain past 20 dB either way ends the job with `"the return comes back %+.0f dB from the DI, past the 20 dB the playback gain makes up: turn that mixer channel up (or down), then try again"`.
2. `solve: "offset"` keeps the gain. It plays the clip at `playback_gain_db + clip.offset_db`. It sets `offset_db` to minus the return's level against the DI, with `clip.offset_db` added to the DI. It is the default once the playback gain is solved on the rig. Use it after the monitor dial moved.

On the swap rig, after the monitor dial moves, calibrate with solve offset before you record another DI. An offset solve on the swap rig checks how far `offset_db` moved. Past 0.5 dB, every swap clip recorded since the previous calibrate gets the problem `"recorded at an unknown monitor dial: record it again"`. On the split rig a failed dial check gives split clips the same problem (see below).

On the split rig, calibrate puts the Empty patch on the scratch slot at patch volume 100, with no marker and no marker check. It plays the clip through that patch at `playback_gain_db`. It also stores the delay and the Empty baseline. The split rig takes both solves:

1. `solve: "offset"` needs the playback level, `rig.hiz_at` or `rig.gain_at`, else 409 `"set the playback level first: measure the Hi-Z gain, or calibrate with solve gain"`. It sets `offset_db` to minus the return against the DI: the Hi-Z channel's gain over the pedal channel's.
2. `solve: "gain"` is Cameron's way, in place of the Hi-Z gain (Decisions, 2026-12-03). It needs no Hi-Z gain. It solves `playback_gain_db` so the return equals the take, and sets `offset_db` to 0. The take already carries the Hi-Z boost, so its first pass goes through two boosts and can clip. A first pass that clips plays again 12 dB lower, at most three times. A pass sets `rig.gain_at` and `calibrated_at`, so Record and Measure count it as the Hi-Z step. It also stores its loop gain in `rig.loop_db` and sets `rig.dial_at`, and it adds no `dial` check: a gain solve sets the level again, so it is the way back after the monitor dial moved. When `gain_at` was set and the playback gain moves over 0.5 dB, every split clip recorded before it gets the problem `"recorded at an unknown monitor dial: record it again"`. The solve gives the guitar's own level only when the Hi-Z channel boosts as much as the pedal channel. Cameron says his mixer does. On the split rig a failed response check has the text `"the Hi-Z channel and the pedal channel differ: check both channels' EQ is flat"`.

A calibrate stores `playback_gain_db`, `offset_db`, `delay_ms`, `baseline_slope` and `calibrated_at` only when every check passed. A failed calibrate keeps the last good numbers and stores only its checks. So a failed gain solve leaves `calibrated_at` null, and the next calibrate solves the gain again. A probe, Hi-Z gain or calibrate that ends with an error, such as "nothing came back", keeps one failed check of its kind with that error as its text (probe `delay`, Hi-Z `gain`, calibrate `level`). The rig bar then never shows an older pass. A setup change drops the probe and calibrate checks of the other rig.

The loop gain is the return against the sent signal, through the pedal channel. While `rig.loop_db` is null, a calibrate whose checks all pass stores its loop gain there. A passing calibrate with solve gain stores it every time. That calibrate also sets `rig.dial_at`. A failed calibrate leaves `loop_db` as it was, so a bad loop gain is never kept. Once `loop_db` is set, every probe and every offset calibrate on the split rig adds the check `dial`. A passed dial check sets `rig.dial_at` to its time. A failed dial check has the text `"the monitor dial moved by %+.1f dB since the playback level was set: put it back, or set it again (Hi-Z gain, or calibrate with Gain) and record the DIs again"`. A failed dial check also does three things:

1. It clears `calibrated_at`, so Measure waits for a passed calibrate.
2. It clears `probed_at`, so Record waits for a passed probe.
3. Every split clip recorded since `rig.dial_at` gets the problem `"recorded at an unknown monitor dial: record it again"`. The dial moved some time after `dial_at`, so the engine cannot tell which of those clips still match.

| Calibrate check | Rig | Pass |
|---|---|---|
| level | both | the return within 0.5 dB of the DI after the solve |
| clipping | both | 0 clipped samples |
| response | both | flat within 1 dB from 80 Hz to 4 kHz (third-octave bands, coherence over 0.9) |
| null | both | under -10 dB |
| marker | swap | `marker_db` (the second half against the first) within 0.2 dB |
| dial | split, offset solve, once `rig.loop_db` is set | the loop gain within 0.5 dB of `rig.loop_db` |

A calibrate stores the delay, the Empty baseline slope and the checks in the rig. Changing a device name, or the swap rig's playback gain by hand, clears `calibrated_at`. Changing a device name also clears `probed_at`. `rig.checks` keeps the last probe's checks, the last calibrate's checks and the last Hi-Z gain's checks, each with its `kind`.

### The Hi-Z gain (split)

The Hi-Z gain is one of the split rig's two ways to set the playback level. The other is a calibrate with solve gain (Calibrate and probe). The Hi-Z gain is a one-time job on the split rig: `POST /api/levelmatch/hiz`, job kind `hiz`. On the swap rig it answers 409 `"the Hi-Z gain is for the split rig: switch the rig to two channels"`. Cameron plugs the aux into the Hi-Z channel instead of the pedal. The job puts the Empty patch at patch volume 0 on the scratch slot, so the pedal channel is silent. It records 3 s of silence for the noise, as the probe does. Then it plays the probe's chirp levels and measures the return through the Hi-Z channel. A level comes back when its return is 20 dB above the noise. When no level comes back, the job ends with the error `"nothing came back through the Hi-Z channel: plug the aux into the Hi-Z channel, not the pedal"`. The result is an `LmHiz`. Its `gain_db` is the median gain over the levels that came back.

| Hi-Z check | Pass |
|---|---|
| gain | the same on every level that came back, within 0.5 dB |
| clipping | 0 clipped samples |
| snr | over 30 dB on the highest level played |

A Hi-Z gain whose checks all pass sets `rig.hiz_gain_db` to `gain_db`, the return against the sent signal. It sets `rig.playback_gain_db` to `-hiz_gain_db` and sets `rig.hiz_at`. It clears `calibrated_at`, `rig.gain_at`, `rig.loop_db` and `rig.dial_at`. It also clears `probed_at`, because the aux moves back to the pedal input afterwards, and a probe from before the Hi-Z gain no longer counts. The Empty patch goes back to patch volume 100 in `finally`. A split DI record puts the version back at its own volume in `finally` too, so no job leaves the pedal muted. A passed Hi-Z gain can move `hiz_gain_db` from its old value. Past 0.5 dB, every split clip recorded before it gets the problem `"recorded at an unknown monitor dial: record it again"`. A failed Hi-Z gain changes none of those. Afterwards Cameron puts the aux back in the pedal input. He presses Calibrate once a split DI exists, because calibrate plays a clip.

### The test tone

`POST /api/levelmatch/tone` is job kind `tone`, on both rigs. It checks the loop in one press and says which half is broken (rig event E, 2026-12-03). It needs no cable state, no probe and no queue. On the swap rig it puts the DI patch on the scratch slot. On the split rig it puts the Empty patch at patch volume 100 there. It records 3 s of silence for the noise and the 60 Hz hum, as the probe does. Then it plays 2 s of 440 Hz at -20 dBFS peak on the left channel, with a 10 ms fade at each end. It reads the return from 0.7 s to 1.9 s into the recording, as the 440 Hz sine in it (`sound.sine_db`, a least-squares fit). So noise and hum barely move the reading. The result is an `LmTone`. The tone stores nothing: the rig, its checks, `probed_at` and `calibrated_at` stay as they were.

The verdict names the first thing wrong, in this order:

| Verdict | When |
|---|---|
| `nothing came back: check the aux cable, the pedal output, and that channel's monitor knob` | the 440 Hz sine in the return is under 20 dB over the 440 Hz sine in the silence |
| `it came back %+.1f dB louder than sent: turn that channel's monitor knob down to where the loop is near 0 dB` | `gain_db` over +6 dB, or a recorded sample clipped |
| `noise at %.0f dBFS: turn the guitar volume to 0` | `noise_db` over -60 dBFS |
| `the tone came back at %+.1f dB: the loop works` | none of the above. `passed` is true only here |

"Nothing came back" is a verdict, not a job error, so the noise and the return level stay in the result.

### Listen

With the guitar in, Cameron plays live through a version on the scratch slot. The engine pushes the version with the same read-back as measure step 3. It records the return with the gate and measures levels and the spectrum against the reference. A listen has no DI, so it has no squash, EQ against the DI or null. Listen needs the guitar in the pedal. On the split rig it answers 409 `"Listen needs the guitar in the pedal: switch the rig to one cable"`.

### Recording and the gate

Guitar volume 9 is the standard for every recording. A recording waits up to 900 s for a 50 ms block above -60 dBFS RMS. It keeps 1 s before that block. It stops after `quiet_seconds` of blocks under -60 dBFS once `min_seconds` are in, or at `max_seconds`, or on Stop. It trims the trailing quiet to 1 s. Guitar hum can hold the gate open. Turning the guitar volume to 0, or pressing Stop, ends the take. While it records, the engine emits 4 `level` events per second. During a DI recording each `level` event carries the marks so far. The screen shows each stomp as it lands. On the split rig the recorder hears the Hi-Z channel and the muted pedal channel together.

### Levels and what the numbers mean

| Number | How |
|---|---|
| `loudness_lufs` | BS.1770 integrated mono loudness: K-weighting at 48 kHz, 400 ms blocks with 75 % overlap, absolute gate -70, relative gate -10. -99 when no block passes |
| `vu_db`, `vu_top_db` | RMS of 300 ms windows every 100 ms, above -60 dBFS: the median and the 95th percentile |
| `peak_db` | the highest sample in dB, offset added |
| `peak_raw_db` | the highest recorded sample in dBFS, no offset. The recording side's real headroom |
| `crest_db` | peak minus the RMS of the whole take |
| `clipped` | samples at or over 0.999 full scale in the recording, before any offset |
| `offset_db` | the rig offset added to every level above, so readings at any dial compare. On the split rig it is the Hi-Z channel's gain over the pedal channel's |
| `vs_di.level_db`, `vs_di.loudness_lu` | the take against the bare DI excerpt. The take has the rig offset added, the DI has `clip.offset_db` added |
| `vs_reference_lu` | `loudness_lufs` minus the reference's `loudness_lufs`, worked out on read |
| `squash.slope` | a straight-line fit of output dB on input dB over 100 ms blocks, input from the sent signal, blocks above max(-50, 95th percentile - 30) |
| `squash.vs_empty` | the rig's `baseline_slope` divided by `slope`. 1.19 means the patch evens playing out by about 1.2 to 1. With no baseline, `vs_empty` is 1 / `slope` and problem 4 is set |
| `delay_ms` | the round trip found by FFT cross-correlation over 0 to 300 ms |
| `drift_ms` | the clock drift. The excerpt's first 20 s line up first. Their lag belongs to their loudness-weighted middle, because drift smears the peak. From there, 1 s windows every 0.5 s are matched one after the other, each to a fraction of a sample (normalised cross-correlation with a parabola through the peak). A straight line through those matches gives where sample 0 sits and how fast the recorder drifts, and the take is read at those positions by linear interpolation. The BenQ and the Rocksmith drift about 120 ppm, and that leaves the take a whole millisecond off the DI without this, so calibrate's null check fails. When under 2 windows match (a heavy patch), the old way runs: 3 s windows at the start and the end, searched ± max(20 ms, 0.25 ms per second of excerpt). `clipped` and `peak_raw_db` read the recording itself, not the take, because reading between samples pulls a peak that only just touches full scale under it |
| `null_db` | the residual after the best scale of the DI, against the take. Meaningful on the DI patch only |
| `eq_vs_di` | octave bands 63 Hz to 8 kHz, take against DI, after removing the overall level difference |
| `spectrum` | Welch power (16384-point Hann, 50 % overlap), smoothed to 1/6 octave on 61 centres `20 * 2**(k/6)`, in dB |

`loudness_lufs`, `vu_db`, `vu_top_db` and `peak_db` include `offset_db`. They read as dB on the DI's scale, not dBFS. `peak_raw_db` is the one dBFS reading.

A version's `problems` names what Cameron or Claude needs to act on:

1. The recording side clipped: `"the recording side clipped %d samples: turn the monitor dial down, then calibrate again (recorder offset)"`. `squash` is then null, and `eq_vs_di` and `spectrum` are not valid (clipping adds false treble).
2. Heavy squash, `squash.vs_empty` over 2.0: `"heavy squash: it evens playing out by %.1f to 1"`.
3. Out of volume, patch volume 120 and `vs_reference_lu` under -1: `"patch volume is at 120 and it is still %.1f LU quiet: lower the set and raise a level effect after the amp"`. Worked out on read, like `vs_reference_lu`.
4. No Empty baseline: `"calibrate first: there is no Empty baseline for the squash"`.
5. A stomp landed more than 0.15 s late: `"AnalogCho on landed %.2f s late"`.
6. The pedal left the scratch slot during the take: `"the pedal left the scratch slot at %.1f s"`.
7. The scratch slot did not match the version when the take ended: `"the scratch slot changed during the take: measure again"`.
8. A stomp never landed while the pedal stayed on the scratch slot (a missed reply, a stalled worker): `"AnalogCho on at 30.0 s did not land: measure again"`, one per stomp.
9. The sound devices lost blocks during the take (an overflow or an underflow of the duplex stream): `"the sound devices lost %d blocks of audio during the take: measure again"`. `SoundCard.dropped` counts them for each `playrec`. A calibrate with lost blocks fails with the same text, ending "calibrate again", and stores nothing.

A version is matched when `vs_reference_lu` is within ±1 LU.

`deltas.vs_previous` compares a measure with the measure of the version before. It is null when those two measures used clips of different setups, because the two rigs read on different scales. The metrics table dims every column whose measure used a clip from the other rig.

### Saving

Save checks in this order: busy, then the approved version. It answers 409 busy while any level match job runs. It needs an approved version. The slot is the request's `slot`, else the patch's `target_slot`, else its `saved_slot`, else 1 for `ref`, else the session's `next_slot`. So a patch saved before goes back to its own slot. Without a slot in the request, save keeps the set order. It answers 409 `"save or remove %s first: slots follow the set order (or send slot)"` while an earlier queue patch is neither saved nor removed. A patch that is already saved is exempt. `replace: true` needs `slot`, else 400 `"send the slot to replace"`. The daemon calls `refuse_if_locked([slot])` first. The engine writes the version's own `.zptc` bytes, not the edit buffer, so a replayed stomp is never stored. A slot that holds a patch needs `replace: true`, and the old patch is kept in `<backups>/replaced/`. When the save lands on another queue patch's `saved_slot`, that patch's `saved_slot` and `saved_version` are cleared. When the pedal sits on the target slot, the engine hops to the scratch slot first. After the write, the pedal switches to the saved slot, as `save_to_slot` does. The worker re-reads the slot's name and emits a `patch` event. The screen shows the slot before Save.

### Threads and safety

1. The engine runs one job at a time on its own thread. A second job is refused with 409 "level match is busy".
2. Every pedal action goes through `worker.submit`. Each pedal job is short: push, `set_enabled`, read, write.
3. Audio imports (numpy, sounddevice) happen inside functions. The daemon loads without the `levelmatch` extra. `state()` reports `installed` from `audio.installed()`, which tries both imports inside a function.
4. The `sound` kwarg of `create_app` defaults to None, which means no sound. Tests never open a device.
5. `start_in_thread` and `app_builder.build` both pass the new kwargs.
6. Lifespan's `finally` calls `levelmatch.close()`. It stops a job, closes the stream and removes the watcher.
7. `POST /api/mode` refuses a pedal switch while a job runs.
8. A version that changes the scratch slot calls `heard(view, reason)`. That emits `live` and records the time machine with source "levelmatch". It runs on the event loop through `hub.loop.call_soon_threadsafe`, so live and history events leave from the event loop in order.
9. The jobs are probe, Hi-Z gain, test tone, calibrate, record, measure and listen. While one runs, every other route that changes what the pedal plays answers 409 `"level match is busy (%s): wait, or stop it first"`. The routes: `/api/audition`, `/api/tweak`, `/api/play`, `/api/morph`, `/api/history/{id}/play`, `/api/undo`, `/api/redo`, `/api/patches/{n}/select`, `/api/patches/{n}/save`, `PUT /api/patches/{n}`, `/api/gigs/load`, `/api/setlists/{id}/load`, `/api/setlists/{id}/restore`, `/api/backups/restore`, `/api/backup`, `/api/stomp`, `/api/release`, `/api/tuner`. Level match's own save is refused the same way. While that save writes, no job starts: `busy()` reads "save", and a job answers `"level match is busy (save): wait, or stop it first"`. Clear the scratch slot works the same way, and `busy()` reads "clear" while it writes. A MIDI footswitch bound to a pedal action does nothing during a job, and the app gets a `footswitch` event with that busy text as its `error`. A footswitch bound to talk still works.
10. One `threading.RLock` guards the session. Every read for a reply, every change and every `_save()` holds it. Audio playback and pedal waits never hold it.

### The Levels screen

The rail gets a link "Levels" (one word, so the 136 px rail does not wrap). The link shows only when `GET /api/levelmatch` says `installed` is true. The app reads it once at startup and each time the link to the daemon comes back. An error hides the link too: an older daemon answers 404. Nothing else in the app changes when `installed` is false. The view title is "Level match".

1. Top: the rig bar on a black panel.
   1. A setup switch: "One cable" (swap) and "Two channels" (split), as a segmented switch.
   2. On the swap rig: two cable buttons, Guitar in and Aux in, as a segmented switch. On the split rig they are replaced by the line "Guitar → Hi-Z channel · aux → pedal". Next to it go a "Hi-Z gain" button and a glass readout of `hiz_gain_db`. The button has the hint "One time: plug the aux into the Hi-Z channel, press Hi-Z gain, then put the aux back in the pedal and press Probe".
   3. The output and input device pickers. Glass readouts for playback gain, recorder offset, delay and Empty baseline. Probe, Test tone and Calibrate buttons. While `last` holds a test tone's result, its verdict shows under the buttons. While `last.error` is the scratch slot error, that error shows with a "Clear the scratch slot" button, and only then. While `last` holds a probe's result, a readout shows it: `marker_db` on the swap rig, `mute_db` on the split rig. After another job or a restart the readout is blank, and `rig.checks` still shows the probe's checks. Calibrate is disabled while `clips` holds no clip of the rig's setup. Its title then shows the 409 text. A Gain/Offset solve picker sits next to Calibrate on both rigs. Offset is disabled until the playback gain is solved on the rig. On the split rig the picker has the hint "Hi-Z gain, or record a take and calibrate with Gain: both set the playback level".
   4. The check results: probe, calibrate and Hi-Z gain apart. The running job with a progress bar and Stop. A live level meter while a recording runs.
   5. A reminder line: "Do Not Disturb on, BenQ volume 100 %, monitor dial untouched." On the split rig a second line: "Leave both channels' gain, fader and monitor send where they are. Nothing can see the Hi-Z channel's own gain knob." And a third: "Guitar volume at 0 while the pedal plays."
2. Left column: the queue. Each patch shows its song, its patch name, its status and its slot through `num()`.
3. Right column: the current patch.
   1. The plan checklist with the seven steps from the step table below. Each step has an LED for todo, doing, done or skipped.
   2. Actions: Record DI (guitar in, "Guitar volume at 9."), Measure, Listen, a version picker, and the clip, start and length. The clip's `problems` show under the clip. On the split rig the Record DI hint is "Guitar volume at 9. Stomp the song's switches on the pedal as at a gig." The Record DI action always sends the open patch's id. While a DI records, the record panel lists each mark as it lands: effect, on or off, and time. On the split rig Listen is disabled, with the 409 text as its tooltip.
   3. The waveform: the DI in grey and the take in amber, aligned, with stomp marks as lines.
   4. The spectrum: the DI, each picked version and the reference, overlaid, shape only.
   5. The metrics table: one column per measured version plus the reference. Loudness, against the reference, VU, peak (DI scale), recorder peak (dBFS), crest, clipped and squash. Each version shows its change against the version before. A column whose measure used a clip from the other rig is dimmed.
   6. The versions list: what changed, why, who made it, and its problems.
   7. Claude's notes feed.
   8. A sticky decision bar above the Claude strip: Approve vN, Deny vN, Remove, and a note box with Send. After an approval it adds Save to slot N. The Save button always sends the slot it shows. Since it always sends a slot, the screen keeps the set order itself. Save is disabled while an earlier queue patch is neither saved nor removed, unless this patch has a `target_slot` or a `saved_slot`.

The screen reads `GET /api/levelmatch` on open, when the link comes back, and when a `changed` or `done` event arrives. It reads the open patch the same way. It draws the waveform and the spectrum from `/wave` and `/spectrum`. Every pedal value sits on glass in VT323 amber. The ClaudeStrip stays visible under the view.

### Claude in the chat

The MCP server gets fourteen `level_match_*` tools. They work only through the running app. Without it they answer "level match runs inside the g3xn app: start it (g3xn-app or g3xn-daemon) and try again". `INSTRUCTIONS`, the chat's `SYSTEM_PROMPT` and `skills/zoom-g3xn/SKILL.md` describe the loop. Change one or two knobs per round, and say each change in the pedal's words. Keep the level the same while Cameron judges tone. Play the whole take with the stomps, and let Cameron judge the stomped part last. Read his decisions back before the next version. All three also say: "On the split rig Cameron plays dry and stomps the song's switches. Read the logged stomps back to him before the first measure." All three also carry Cameron's decisions in these words: "Past patch volume 120, raise a level effect after the amp (OutputBST, Gt GEQ 7 VOL or the amp's VOL). Never add gain before the amp. Keep compression light and per song: no heavy squash with make-up gain."

Cameron approves and removes, in chat or on the screen. Claude records only a decision Cameron made, with his words in `text`. Claude never sets the cable or the rig setup. It asks Cameron to press Guitar in or Aux in, or One cable or Two channels. Claude starts the Hi-Z gain only after Cameron says the aux is in the Hi-Z channel.

## Surfaces

The daemon's HTTP API under `/api/levelmatch`, the `levelmatch` WebSocket event, MCP tools and the Levels screen in the app. The Windows release build (`desktop/release.js`) changes too. The README gains a section "Level match (optional)". It says how to install it from source: `pip install "g3xn[levelmatch]"`. It also says the Windows release zip carries it already.

## Data and interfaces

### Words

| Word | Meaning |
|---|---|
| Setup | how Cameron wired the rig: `swap` (One cable) or `split` (Two channels) |
| Swap rig | one cable moves: the guitar or the aux goes into the pedal input |
| Split rig | the guitar is in the Hi-Z channel, the aux stays in the pedal input, nothing moves |
| Hi-Z channel | the mixer channel with Hi-Z switched on that the guitar plugs into on the split rig |
| Pedal channel | the mixer channel the pedal feeds |
| Hi-Z gain | the Hi-Z channel's return against the sent signal, measured once with the aux in the Hi-Z channel |
| Loop gain | the pedal channel's return against the sent signal through the Empty patch: `rig.loop_db` |
| Empty patch | a blank patch with no effects, at patch volume 100 unless a step says 0 |
| DI clip | Cameron's dry guitar, recorded through the DI patch (swap) or the Hi-Z channel (split). Mono, 48 kHz, 24-bit WAV in `di/` |
| Mark | a footswitch change in a DI clip: `{at_s, on, effect?}`. Swap: the marker's, with no `effect`. Split: any effect's, with its name |
| Stomp | a real effect switch that a measure replays: `{at_s, effect, on}` |
| Version | one state of a patch, kept as `.zptc` bytes. v1 is the patch as backed up |
| Take | the recording of a version playing the DI, lined up with the DI |
| Listen | a recording of Cameron playing live through a version |
| Patch id | `ref` for UTB, else `p` plus the backup slot: `p107` |
| Reference | the measurement of `ref` that every song is matched to |

### Files

The session folder is `<pedal home>/levelmatch`: `~/.g3xn/levelmatch` for the G3Xn. Under `--sim` and in tests it is a temporary folder.

```
session.json                 rig (with its setup), source, queue, versions, notes, decisions, current (not the cable)
di/<clip>.wav                DI clips (the trial's under-the-bridge.wav is read as it is)
di/<clip>.json               {"song", "marks", "recorded_at", "seconds", "peak_db", "loudness_lufs", "offset_db", "clipped", "problems", "setup", "noise_db"}
versions/<patch>/v<n>.zptc   each version's patch bytes
takes/<patch>/v<n>.wav       the lined-up take of a version
takes/<patch>/listen-<n>.wav a live listen
takes/calibrate/<time>.wav   calibration takes
plots/<patch>-v<n>-wave.png  the DI and the take, with stomp lines
plots/<patch>-eq.png         the DI, every measured version and the reference, shape only
plots/calibrate-eq.png       the loop response
old/<time>/                  an earlier walk-through, kept when the queue is built again
```

A clip without a `.json` is listed with no song and no marks. Its numbers, `noise_db` included, are worked out once and written to a new `.json`, with `offset_db` 0 and `setup` "swap". `session.json` is written to `session.json.<thread id>.tmp` and moved into place after every change, under the session lock. A `session.json` that does not load, or holds no session, is moved to `session.json.bad-<time>`, and the engine starts a fresh session, so the daemon still starts. A rebuild of the queue moves `session.json`, `versions/`, `plots/`, and the session's own `takes/<patch>/` and `takes/calibrate/` folders into `old/<time>/`. `di/` stays in place, because clips are shared. The trial's `takes/001` and similar folders stay untouched.

### Types

The same names are used in Python dicts, JSON and `app/src/api.ts`. Numbers in dB are rounded to 2 decimals. Times are seconds since 1970.

```ts
type LmSetup = "swap" | "split";
type LmCable = "guitar" | "aux" | "split";   // "split" only as the reply on the split rig
type LmSource = "app" | "claude";
type LmStepKey = "di" | "calibrate" | "baseline" | "propose" | "versions" | "approve" | "save";
type LmStepStatus = "todo" | "doing" | "done" | "skipped";
type LmPatchStatus = "todo" | "working" | "approved" | "saved" | "removed";
type LmJobKind = "probe" | "hiz" | "tone" | "calibrate" | "record" | "measure" | "listen";
type LmNoteKind = "proposal" | "finding" | "question" | "note";
type LmDecisionKind = "approve" | "deny" | "remove" | "note";

// name: probe "delay" | "gain" | "echo" | "clipping" | "marker" | "mute" | "dial";
//       calibrate "level" | "clipping" | "response" | "null" | "marker" | "dial"; hiz "gain" | "clipping" | "snr"
interface LmCheck { kind: "probe" | "calibrate" | "hiz"; name: string; passed: boolean; text: string }

interface LmRig {                 // fresh: "swap", "BenQ", "Rocksmith", 0, 0, null, null, null, null, null, null, null, null, []
  setup: LmSetup;                 // kept in session.json, unlike the cable
  output: string;                 // part of a WASAPI output name: "BenQ"
  input: string;                  // part of a WASAPI input name: "Rocksmith"
  playback_gain_db: number;       // added to the DI before it goes out; split: -hiz_gain_db, never set by hand
  offset_db: number;              // added to every level the recorder reads; split: Hi-Z channel gain over pedal channel gain
  delay_ms: number | null;        // round trip, from the last calibrate
  baseline_slope: number | null;  // the DI patch's squash slope (1.03 in the trial); split: the Empty patch's
  calibrated_at: number | null;   // swap: an offset solve needs it; cleared by a failed dial check
  probed_at: number | null;       // set only by a probe whose checks all passed; cleared by a failed dial check
  hiz_gain_db: number | null;     // split: the Hi-Z channel's return against the sent signal
  hiz_at: number | null;          // set only by a Hi-Z gain whose checks all passed
  gain_at: number | null;         // split: the last passing calibrate with solve gain; it sets the playback level as hiz_at does.
                                  // A setup change and a passing Hi-Z gain clear it
  loop_db: number | null;         // split: the pedal channel's loop gain, from the first passing calibrate after a Hi-Z gain,
                                  // or from each passing calibrate with solve gain
  dial_at: number | null;         // split: the last passed dial check, or the calibrate that stored loop_db; a Hi-Z gain clears it
  checks: LmCheck[];              // from the last probe, the last calibrate and the last Hi-Z gain
}

interface LmMark { at_s: number; on: boolean; effect?: string }   // effect: split only; at_s clamped to 0

interface LmClip {
  name: string;                   // [a-z0-9][a-z0-9-]{0,59}
  setup: LmSetup;                 // the rig's setup when recorded; missing reads as "swap"
  seconds: number;
  peak_db: number;                // raw dBFS, no offset
  loudness_lufs: number;          // raw, no offset
  noise_db: number;               // 10th percentile of the 50 ms block RMS over the kept take, raw dBFS
  song: string;
  marks: LmMark[];
  recorded_at: number;
  offset_db: number | null;       // swap: rig.offset_db when recorded; split: 0; null or missing reads as 0
  clipped: number;                // raw samples at or over 0.999
  problems: string[];             // clipped, left the scratch slot, scratch slot changed, noise, unknown monitor dial
                                  // (swap: an offset solve; split: a failed dial check, or a Hi-Z gain that moved over 0.5 dB)
}

interface LmStomp { at_s: number; effect: string; on: boolean; landed_s?: number | null }   // landed_s: clip seconds, null when skipped

interface LmLevels {
  loudness_lufs: number;          // DI scale: offset_db included
  vu_db: number;                  // DI scale
  vu_top_db: number;              // DI scale
  peak_db: number;                // DI scale
  peak_raw_db: number;            // dBFS, no offset
  crest_db: number;
  clipped: number;
  offset_db: number;
}

interface LmSquash {
  slope: number;
  vs_empty: number;               // baseline_slope / slope; 1 / slope with no baseline
  in_spread_db: number;
  out_spread_db: number;
  gain_soft_db: number;           // level change on soft playing (20th percentile)
  gain_loud_db: number;           // level change on loud playing (90th percentile)
}

interface LmBand { hz: number; db: number }

interface LmMetrics extends LmLevels {
  vs_di: { level_db: number; loudness_lu: number };
  vs_reference_lu: number | null; // worked out on read, never stored
  squash: LmSquash | null;
  delay_ms: number;
  drift_ms: number;
  null_db: number;
  eq_vs_di: LmBand[];             // 63, 125, 250, 500, 1000, 2000, 4000, 8000 Hz
}

interface LmDelta {
  loudness_lu: number;
  vu_db: number;
  peak_db: number;
  crest_db: number;
  squash_vs_empty: number | null;
}

interface LmMeasure {
  clip: string;
  start_s: number;
  seconds: number;
  measured_at: number;
  take: string;                   // absolute path of the take WAV
  metrics: LmMetrics;
  deltas: { vs_previous: LmDelta | null; vs_reference: LmDelta | null };   // vs_reference worked out on read;
                                  // vs_previous null when the version before was measured with a clip of the other setup
  stomps: LmStomp[];              // as replayed, with landed_s
  spectrum: number[];             // 61 dB values on LM_SPECTRUM_HZ, shape only
  plots: { wave: string; eq: string };   // absolute PNG paths
  problems: string[];
}

interface LmVersion {
  n: number;                      // 1 = as backed up
  label: string;                  // "v1 as backed up", "v3"
  tone: Tone;                     // for display; the .zptc holds the truth
  changed: string[];
  why: string;
  source: LmSource;
  made_at: number;
  measure: LmMeasure | null;
}

interface LmListen {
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

interface LmNote { at: number; kind: LmNoteKind; text: string; version: number | null; source: LmSource }

interface LmDecision { at: number; decision: LmDecisionKind; version: number | null; text: string; source: LmSource }

interface LmStep { key: LmStepKey; label: string; status: LmStepStatus }

interface LmPatchSummary {
  id: string;
  name: string;
  song: string;
  artist: string;
  from_slot: number;              // the backup slot; 1 for ref (the pedal slot)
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

interface LmPatch extends LmPatchSummary {
  clip: string | null;
  start_s: number;
  seconds: number;                // 0 = to the end of the clip
  stomp_effects: string[];
  stomps: LmStomp[];
  versions: LmVersion[];
  listens: LmListen[];
  notes: LmNote[];
  decisions: LmDecision[];
}

interface LmJob {
  id: number;
  kind: LmJobKind;
  patch: string | null;
  doing: string;                  // "playing v3 through the pedal"
  progress: number | null;        // 0..1, null when unknown (waiting for sound)
  started_at: number;
}

interface LmDone { job: LmJob; result: unknown; error: string | null }

interface LmReference {
  patch: "ref";
  version: number;
  clip: string;
  loudness_lufs: number;
  vu_db: number;
  measured_at: number;
}

interface LevelMatch {
  installed: boolean;             // numpy and sounddevice both import; independent of sim, model or rig
  available: boolean;
  problem: string;                // why not, when available is false
  folder: string;
  cable: LmCable | null;          // always "split" on the split rig
  rig: LmRig;
  job: LmJob | null;
  last: LmDone | null;
  source: { backup: string; gig: string | null; gig_name: string | null; skipped: string[] } | null;  // skipped: gig songs whose backup slot is Empty or missing
  reference: LmReference | null;  // the measure of ref's approved version, worked out on read; null while its clip's setup differs from rig.setup
  current: string | null;
  next_slot: number | null;
  clips: LmClip[];
  queue: LmPatchSummary[];
}

interface LmProbe {
  delay_ms: number | null;
  noise_db: number;
  hum: LmBand[];                  // the 5 loudest tones under 2 kHz
  levels: { sent_db: number; back_db: number; gain_db: number; snr_db: number; echo_db: number; clipped: number }[];
  marker_db: number | null;       // marker on against marker off; null when no level passed, and on the split rig
  mute_db: number | null;         // split: patch volume 0 against patch volume 100; null when no level passed, and on the swap rig
  checks: LmCheck[];
  passed: boolean;
}

interface LmHiz {
  delay_ms: number;               // the round trip through the Hi-Z channel (no pedal in it)
  gain_db: number;                // the median gain over the levels that came back
  levels: { sent_db: number; back_db: number; gain_db: number; snr_db: number; echo_db: number; clipped: number }[];  // as LmProbe.levels
  checks: LmCheck[];              // kind "hiz"
  passed: boolean;
}

interface LmTone {
  sent_db: number;                // the 440 Hz tone's peak as sent: -20 dBFS
  back_db: number;                // the 440 Hz sine's peak in the return's steady part, dBFS
  gain_db: number;                // back_db - sent_db
  noise_db: number;               // the RMS of 3 s of silence, dBFS
  hum_db: number;                 // the 60 Hz hum in that silence, dBFS as the RMS of a sine (as LmProbe.hum)
  clipped: number;                // recorded samples at or over 0.999
  verdict: string;                // see The test tone
  passed: boolean;                // the loop works
}

interface LmCalibration {
  clip: string;
  solve: "gain" | "offset";       // always "gain" until the rig's playback gain is solved (swap: calibrated_at; split: hiz_at or gain_at)
  playback_gain_db: number;
  offset_db: number;
  delay_ms: number;
  baseline_slope: number | null;
  null_db: number;
  marker_db: number | null;       // null on the split rig
  response: { hz: number; db: number; coherence: number }[];
  checks: LmCheck[];
  passed: boolean;
  take: string;
  plots: { eq: string };
}

interface LmEnvelope { min: number[]; max: number[]; rms: number[] }   // linear, -1..1, 4 decimals

interface LmWave {
  start_s: number;
  seconds: number;
  columns: number;
  di: LmEnvelope | null;
  take: LmEnvelope | null;
  marks: LmMark[];                // relative to start_s
  stomps: LmStomp[];              // relative to start_s
}

interface LmSpectrum { hz: number[]; curves: { label: string; version: number | null; db: number[] }[] }
```

`LM_SPECTRUM_HZ` is `[20 * 2 ** (k / 6) for k in 0..60]`, which is 20 Hz to about 20.5 kHz. `/spectrum` returns it as `hz`.

A step is done when:

| Step | Label | Done | Skipped |
|---|---|---|---|
| `di` | Record the DI | the patch has a clip and the clip exists | the patch is removed |
| `calibrate` | Calibrate the loop | `rig.calibrated_at` is set and every check with `kind` `calibrate` passed. On the split rig `rig.hiz_at` or `rig.gain_at` is set too | never |
| `baseline` | Measure as it was | v1 has a measure | the patch is removed |
| `propose` | Claude's proposal | a note of kind `proposal` exists | `ref`, or the patch is removed |
| `versions` | Try versions | a version from v2 up has a measure | `ref`, v1 approved, or the patch is removed |
| `approve` | Cameron approves | `approved` is set, or the patch is removed | never |
| `save` | Save to slot | `approved` is set and `saved_version` equals it | the patch is removed |

A step is `doing` while a job for that patch works on it. Job kinds map to steps: `record` to `di`. `probe`, `hiz` and `calibrate` to `calibrate`, on every patch. A `measure` of v1 to `baseline`. A `measure` of v2 up, or of a new version, to `versions`. `listen` to no step. Status order: `removed` when the newest approve or remove decision is a remove. Else `saved` when the `save` step is done, else `approved` when `approved` is set. Else `working` when a clip or a measure exists. Else `todo`. `ref` starts with v1 approved and saved to slot 1, with a decision `{"decision": "approve", "version": 1, "text": "approved in the trial on 2026-12-02", "source": "app"}`.

An example version, shortened. The shape is exact. The numbers echo the UTB trial and are only for illustration.

```json
{"n": 4, "label": "v4", "changed": ["Comp ATTCK 1 → 0"], "why": "bring the pick attack back", "source": "claude",
 "made_at": 1764706800.0,
 "tone": {"name": "AYGBMG", "volume": 109, "chain": [{"effect": "Comp", "on": true, "knobs": {"Sense": 3, "ATTCK": 0, "Tone": 3, "VOL": 63}}]},
 "measure": {"clip": "are-you-gonna-be-my-girl", "start_s": 0, "seconds": 81.7, "measured_at": 1764706900.0,
   "take": "C:/Users/camer/.g3xn/levelmatch/takes/p107/v4.wav",
   "metrics": {"loudness_lufs": -11.17, "vu_db": -14.6, "vu_top_db": -9.8, "peak_db": 3.16, "peak_raw_db": -0.11, "crest_db": 17.4, "clipped": 0,
     "offset_db": 3.27, "vs_di": {"level_db": 15.98, "loudness_lu": 17.67}, "vs_reference_lu": 0.4,
     "squash": {"slope": 0.902, "vs_empty": 1.14, "in_spread_db": 21.0, "out_spread_db": 18.9, "gain_soft_db": 16.9, "gain_loud_db": 14.8},
     "delay_ms": 79.04, "drift_ms": -9.8, "null_db": -3.1, "eq_vs_di": [{"hz": 63, "db": -5.2}, {"hz": 2000, "db": 4.1}]},
   "deltas": {"vs_previous": {"loudness_lu": 1.76, "vu_db": 1.84, "peak_db": 0.03, "crest_db": -0.4, "squash_vs_empty": -0.04},
              "vs_reference": {"loudness_lu": 0.4, "vu_db": 0.2, "peak_db": 1.1, "crest_db": 0.9, "squash_vs_empty": 0.02}},
   "stomps": [{"at_s": 61.7, "effect": "AnalogCho", "on": true, "landed_s": 61.72}],
   "spectrum": [-61.2, -58.0],
   "plots": {"wave": "C:/Users/camer/.g3xn/levelmatch/plots/p107-v4-wave.png", "eq": "C:/Users/camer/.g3xn/levelmatch/plots/p107-eq.png"},
   "problems": []}}
```

### Routes

Every route is in `create_app`, before the static mount, tag `levelmatch`. Bodies are JSON. Fields left out keep their value.

| Method and path | Body | Reply |
|---|---|---|
| `GET /api/levelmatch` | none | `LevelMatch` |
| `GET /api/levelmatch/devices` | none | `{outputs: string[], inputs: string[], problem: string}` (WASAPI only) |
| `PUT /api/levelmatch/rig` | `{setup?: LmSetup, output?: string, input?: string, playback_gain_db?: number, cable?: "guitar" \| "aux"}` | `LevelMatch` |
| `POST /api/levelmatch/queue` | `{backup: string, gig?: string \| null, reference_from?: number \| null, first_own_slot?: number, replace?: boolean}` | `LevelMatch` |
| `GET /api/levelmatch/decisions?since=0&patch=` | none | `{now: number, decisions: (LmDecision & {patch: string, name: string, song: string})[]}` |
| `GET /api/levelmatch/patches/{id}` | none | `LmPatch` |
| `PUT /api/levelmatch/patches/{id}` | `{song?: string, clip?: string \| null, start_s?: number, seconds?: number, stomp_effects?: string[], stomps?: LmStomp[], target_slot?: number \| null, current?: boolean}` | `LmPatch` |
| `POST /api/levelmatch/probe` | `{}` | `LmJob` (result `LmProbe`) |
| `POST /api/levelmatch/hiz` | `{}` | `LmJob` (result `LmHiz`) |
| `POST /api/levelmatch/tone` | `{}` | `LmJob` (result `LmTone`) |
| `POST /api/levelmatch/calibrate` | `{clip?: string, start_s?: number, seconds?: number, solve?: "gain" \| "offset"}` | `LmJob` (result `LmCalibration`) |
| `POST /api/levelmatch/record` | `{clip: string, song?: string, patch?: string, replace?: boolean, min_seconds?: number, quiet_seconds?: number, max_seconds?: number}` | `LmJob` (result `LmClip`) |
| `POST /api/levelmatch/patches/{id}/measure` | `{version?: number, from_version?: number, changes?: LmChange[], volume?: number, tone?: Tone, why?: string, start_s?: number, seconds?: number}` | `LmJob` (result `LmVersion`) |
| `POST /api/levelmatch/patches/{id}/listen` | `{version?: number, seconds?: number, quiet_seconds?: number}` | `LmJob` (result `LmListen`) |
| `POST /api/levelmatch/patches/{id}/notes` | `{text: string, kind?: LmNoteKind, version?: number \| null}` | `LmNote` |
| `POST /api/levelmatch/patches/{id}/decision` | `{decision: LmDecisionKind, version?: number \| null, text?: string}` | `LmPatch` |
| `POST /api/levelmatch/patches/{id}/save` | `{slot?: number, replace?: boolean}` | `{saved: string, slot: number, kept?: string, patch: LmPatch}` |
| `POST /api/levelmatch/scratch/clear` | `{}` | `{cleared: number, kept?: string}` |
| `GET /api/levelmatch/job` | none | `{job: LmJob \| null, last: LmDone \| null}` |
| `POST /api/levelmatch/job/stop` | `{keep?: boolean}` | `{job: LmJob \| null}` |
| `GET /api/levelmatch/patches/{id}/wave?version=&listen=&columns=1000` | none | `LmWave` |
| `GET /api/levelmatch/patches/{id}/spectrum?versions=1,3` | none | `LmSpectrum` |

`LmChange` is `{effect: string | number, knob?: string, value?: number, on?: boolean}`, the same as `/api/tweak`. `effect` is a name or a 1-based chain number.

Route rules:

1. `GET /api/levelmatch` never fails. When level match cannot run, `available` is false and `problem` says why.
2. `PUT /rig`: `setup` applies first, then the other fields. `setup` is `swap` or `split`, else 400 `"the rig setup is swap or split"`. A `setup` sent with `x-g3xn-source: claude` answers 400 `"Cameron sets the rig setup on the Levels screen"`. A new setup clears `calibrated_at`, `probed_at` and `gain_at`, sets `offset_db` to 0 and sets the cable to null. Going to split also sets `playback_gain_db` to `-hiz_gain_db` when `hiz_at` is set. Going back to swap keeps that gain. `playback_gain_db` is -20 to +20. The engine checks it against the rig's setup after `setup` applies. On the split rig it answers 400 `"the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain"`. So a body with `setup: "split"` and a gain is refused. A refused body changes nothing. A new `output`, `input` or `playback_gain_db` clears `calibrated_at`. A new `output` or `input` also clears `probed_at`. A `cable` sent with `x-g3xn-source: claude` answers 400 `"Cameron sets the cable with Guitar in or Aux in"`. On the split rig `GET` returns cable `"split"`, and a `cable` answers 400 `"the split rig has no cable to move"`. On the swap rig a cable other than guitar or aux answers 400 `"the cable is guitar or aux"`. Refused while a job runs.
3. `POST /queue`: `backup` is a folder name under the backups root or an absolute path. `gig` is a saved gig id. `reference_from` (default 94) is the backup slot UTB came from, left out of the queue. `first_own_slot` (default 76) is the first backup slot that is Cameron's. The queue is `ref`, then the gig's songs in set order. A song's backup slot is its `from_slot`, else its `slot`. A second song on the same backup slot joins the first patch, whose `song` becomes `"A / B"`. Then come the other non-Empty backup slots from `first_own_slot` up, by slot. A gig entry whose backup slot is Empty or missing is left out, and its song goes into `source.skipped`. Work in the session means any version from v2 up, any measure, or any decision after the `ref` one. With work in it, a rebuild needs `replace: true`. A rebuild moves `session.json`, `versions/`, `plots/` and the session's own `takes/` folders into `old/<time>/`, and leaves `di/` and the trial's takes in place. It reads pedal slot 1 for `ref` (a short pedal job). Refused while a job runs.
4. `GET /decisions`: every decision newer than `since`, across the queue or for one `patch`, oldest first. `now` is the time to pass as `since` next.
5. `PUT /patches/{id}`: `clip` must exist. Fields apply in this order: `clip`, `start_s`, `seconds`, `stomp_effects`, `stomps`. A new `clip` resets `start_s` and `seconds` to 0 unless the body sets them. A new swap clip rebuilds `stomps` from its marks when the patch has `stomp_effects`. A new split clip sets `stomps` to its marks directly, whatever `stomp_effects` holds. Setting `stomp_effects` rebuilds `stomps` from a swap clip's marks, and changes nothing with a split clip. A body with both `stomp_effects` and `stomps` keeps the `stomps` given. Every effect named must be in v1's chain. A split clip's marks are the one exception. They are checked against the chain a split DI plays: the patch's newest version, for `ref` its approved version. `target_slot` is 1 to the last slot, not the scratch slot. Only `ref` may target slot 1: any other patch answers 400 `"slot 1 is for the reference (UTB)"`. A slot that another queue patch holds as `target_slot` or `saved_slot` answers 400 `"slot %d is already %s's"`. `current: true` makes this the patch the screen shows. Refused while a job runs on this patch.
6. Job routes check what they can at once and answer with an error. The order of checks: level match is available, the queue exists (measure, listen and a split record), no job runs. Then the rig setup and the cable. They refuse a split listen, a swap Hi-Z gain and a split record without `patch`. They also refuse an offset solve before the playback gain is solved: on the swap rig while `calibrated_at` is null, on the split rig while `hiz_at` and `gain_at` are null. Then a passed probe (record only), calibration (measure only). Then the clip, its setup and whether it clipped (calibrate and measure). A calibrate that names no clip needs one of the rig's setup. Then the device names and playback clipping. Anything later arrives as `done` with `error`.
7. `POST /record` with `patch` assigns the new clip to that patch. It acts as `PUT /patches/{id}` with `clip`. A clip name that exists needs `replace: true`. `min_seconds` default 20, `quiet_seconds` 10, `max_seconds` 240. The new clip's `setup` is the rig's. Its `offset_db` is `rig.offset_db` on the swap rig and 0 on the split rig. On the split rig `patch` is needed, else 400 `"the split rig records a DI for one patch: send patch"`. A split record needs no playback level, because a calibrate with solve gain plays a take recorded first.
8. `POST /measure`: give at most one of `version`, `from_version` or `tone`. `start_s` and `seconds` default to the patch's. `why` is kept on a new version. The `x-g3xn-source` header (default "app") becomes the version's `source`. A patch clip from the other rig answers 409 `"%s was recorded on the %s rig: record it again, or switch the rig back"`.
9. `POST /listen`: `version` defaults to the newest. `seconds` default 60, at most 240. `quiet_seconds` default 5. On the split rig it answers 409 `"Listen needs the guitar in the pedal: switch the rig to one cable"`.
10. `POST /notes` and `/decision` take `source` from the `x-g3xn-source` header. `approve` and `deny` default `version` to the newest measured version. `note` needs `text`. With source `claude`, `approve` and `remove` need `text` with Cameron's words, else 400 `"quote what Cameron said in text"`. `approve` sets `approved`. A `deny` of the approved version clears `approved`. The `approve` step is then todo, and save answers 409 `"approve a version of %s first"`. `remove` marks the patch removed until a later approve. `remove` answers 409 `"%s is saved in slot %d"` while `saved_slot` is set.
11. `POST /save` is a short pedal job, not an `LmJob`. The reply comes when the slot is written. Save answers 409 busy while any level match job runs, before it checks the approved version.
12. `POST /job/stop`: a recording ends and is kept when `keep` is true (the default). Any other job ends with the error "stopped" and keeps nothing.
13. `GET /wave`: with `version`, the DI excerpt and that version's take, aligned. With `listen`, the listen's take only (`di` null). With neither, the patch's DI excerpt only (`take` null). `columns` is 100 to 4000. The take is trimmed to the excerpt. With `version`, the excerpt is that measure's `clip`, `start_s` and `seconds`, not the patch's current ones. Envelopes are raw samples, no offset, clipped to -1..1. The view scales each track to its own peak. Stomp lines sit at `landed_s` when set, else at `at_s`, made relative to `start_s`.
14. `GET /spectrum`: `versions` defaults to every measured version. Curves come in this order: "DI", then "v<n>" for each version, then "Reference" when there is one. Each curve is shifted so its total power equals the DI's. A named version without a measure answers 400 `"%s v%d has no measure yet"`.
15. `POST /calibrate`: `clip` defaults to the newest clip of the rig's setup. Without `clip` and with no such clip, it answers 409 `"record a DI on the %s rig first: calibrate plays one"`, on both rigs. A clip from the other rig answers 409 `"%s was recorded on the %s rig: record it again, or switch the rig back"`. On the swap rig `solve` defaults to `gain` while `calibrated_at` is null, and to `offset` once it is set. An offset solve while `calibrated_at` is null answers 400 `"calibrate with solve gain first: the playback gain is not solved on this rig"`. On the split rig `solve` defaults to `gain` while `hiz_at` and `gain_at` are null, and to `offset` once either is set. An offset solve before then answers 409 `"set the playback level first: measure the Hi-Z gain, or calibrate with solve gain"`. A `solve` other than gain or offset answers 400 `"solve is gain or offset"`.
16. `POST /hiz`: the split rig only. On the swap rig it answers 409 `"the Hi-Z gain is for the split rig: switch the rig to two channels"`. It needs no queue, no probe and no clip. It never checks the cable, because the split rig has none to move.
17. `POST /tone`: both rigs. It needs no queue, no probe, no clip and no cable state. It refuses only while level match cannot run or a job runs. It changes nothing in the rig.
18. `POST /scratch/clear` is a short pedal job, not an `LmJob`, as save is. It writes an Empty patch over the scratch slot with replace, so `write_patch` keeps the old patch in `<backups>/replaced/` (`kept`). When the pedal sits on the scratch slot, it hops to the slot below for the write and back after. The route answers 409 busy while a job runs, and 409 with the `refuse_if_locked` text while a locked gig holds the scratch slot. A clear drops `last` when its error is the scratch slot error, and drops `rig.checks` with that text.

### Errors

Every error the routes raise answers `{"error": "..."}`. A body of the wrong shape answers 422 `{"detail": [...]}` from FastAPI. Request models type `cable` and `setup` as `str | None`, so a bad cable or setup reaches the engine and answers 400.

| Code | When | Message |
|---|---|---|
| 400 | no sound here | `level match has no sound here: <why>` (why: "this virtual pedal has no sound", "it needs numpy and sounddevice: pip install g3xn[levelmatch]") |
| 400 | not the G3Xn | `level match is for the G3Xn for now` |
| 400 | bad clip name | `a DI name is lowercase letters, digits and dashes, up to 60` |
| 400 | no such clip | `there's no DI called %r` |
| 400 | clip name taken | `there's already a DI called %r: pick another name, or send replace=true` |
| 400 | no such patch | `no patch %r in the walk-through` |
| 400 | no such version | `%s has no version %d` |
| 400 | no such effect | the `service.effect_in` text: `this patch has no %s (it has %s)` |
| 400 | no such backup | `there's no backup folder %r` |
| 400 | no such gig | `no saved gig %r` |
| 400 | no such device | `there's no WASAPI output called %r: plug it in or pick another` (and `input`) |
| 400 | playback too hot | `the playback peaks at %.1f dBFS and clips: lower the playback gain` |
| 400 | bad numbers | `playback gain is -20 to +20 dB`, `columns is 100 to 4000`, `give one of version, from_version or tone`, `listen is at most 240 s` |
| 400 | bad cable | `the cable is guitar or aux` |
| 400 | Claude sets the cable | `Cameron sets the cable with Guitar in or Aux in` |
| 400 | bad setup | `the rig setup is swap or split` |
| 400 | Claude sets the setup | `Cameron sets the rig setup on the Levels screen` |
| 400 | a cable on the split rig | `the split rig has no cable to move` |
| 400 | a split record without `patch` | `the split rig records a DI for one patch: send patch` |
| 400 | `solve` other than gain or offset | `solve is gain or offset` |
| 400 | `playback_gain_db` on the split rig (`PUT /rig`) | `the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain` |
| 400 | an offset solve on the swap rig while `calibrated_at` is null | `calibrate with solve gain first: the playback gain is not solved on this rig` |
| 400 | target slot 1 off `ref` | `slot 1 is for the reference (UTB)` |
| 400 | slot taken in the queue | `slot %d is already %s's` |
| 400 | replace without a slot | `send the slot to replace` |
| 400 | Claude approves or removes without words | `quote what Cameron said in text` |
| 400 | spectrum of an unmeasured version | `%s v%d has no measure yet` |
| 409 | busy | `level match is busy (%s): wait, or stop it first` (also the pedal routes in Threads rule 9, and save) |
| 409 | no passed probe (record, swap) | `probe the loop first: the marker is not checked yet` |
| 409 | no passed probe (record, split) | `probe the loop first: the mute is not checked yet` |
| 409 | an offset solve on the split rig while `hiz_at` and `gain_at` are null | `set the playback level first: measure the Hi-Z gain, or calibrate with solve gain` |
| 409 | Hi-Z gain on the swap rig | `the Hi-Z gain is for the split rig: switch the rig to two channels` |
| 409 | listen on the split rig | `Listen needs the guitar in the pedal: switch the rig to one cable` |
| 409 | a clip from the other rig (calibrate, measure) | `%s was recorded on the %s rig: record it again, or switch the rig back` |
| 409 | no clip of the rig's setup (calibrate without `clip`, both rigs) | `record a DI on the %s rig first: calibrate plays one` |
| 409 | clipped DI (calibrate, measure) | `%s clipped while it was recorded: record it again` |
| 409 | out of set order (save) | `save or remove %s first: slots follow the set order (or send slot)` |
| 409 | remove a saved patch | `%s is saved in slot %d` |
| 409 | wrong cable | `the guitar is plugged in: put the aux cable in the pedal input, then press Aux in` |
| 409 | wrong cable | `the aux cable is plugged in: plug the guitar into the pedal, then press Guitar in` |
| 409 | cable not said | `say which cable is in first: Guitar in or Aux in` |
| 409 | not calibrated | `calibrate the loop first (aux in, the DI patch)` |
| 409 | no DI | `%s has no DI yet: record one with the guitar in` |
| 409 | no queue | `build the queue first: pick the backup and the gig` |
| 409 | work in the session | `the walk-through already has work in it: send replace=true to start again (the old session is kept)` |
| 409 | not approved | `approve a version of %s first` |
| 409 | slot holds a patch | `slot %d holds %r. Ask the user before replacing it, then call again with replace=true (or pick an Empty slot).` |
| 409 | locked gig | the existing `refuse_if_locked` text |
| 503 | pedal not connected | the existing `NotConnected` text |
| 400 | pedal switch mid-job (`POST /api/mode`) | `level match is busy (%s): stop it before switching pedals` |

Job errors in `done.error`: `stopped`, `scratch slot %d holds %r: press Clear the scratch slot (a copy is kept) or pick another scratch slot`, `nothing came back from the pedal: check the aux cable, the pedal's output and the monitor dial`, `nothing came back through the Hi-Z channel: plug the aux into the Hi-Z channel, not the pedal`, `no sound for 900 s: nothing was recorded`, and device or stream failures in plain words.

The split rig adds these texts to results. They are not route errors.

| Where | Text |
|---|---|
| `LmClip.problems`, noise over -60 dBFS (both rigs) | `the DI has %.0f dBFS of noise under the playing: check the pedal's mixer channel is silent and no Windows sound plays` |
| `LmCheck.text` of a failed `dial` check | `the monitor dial moved by %+.1f dB since the playback level was set: put it back, or set it again (Hi-Z gain, or calibrate with Gain) and record the DIs again` |
| `LmClip.problems` of each split clip recorded since `rig.dial_at`, after a failed `dial` check. Also of each older split clip, after a Hi-Z gain, or a second calibrate with solve gain, that moved the level over 0.5 dB | `recorded at an unknown monitor dial: record it again` (the swap rig's text) |
| `LmCheck.text` of a failed `response` check on the split rig | `the Hi-Z channel and the pedal channel differ: check both channels' EQ is flat` |

### Event

One new event type. At most 2 `job` events and 4 `level` events per second.

```json
{"type": "levelmatch", "kind": "job", "job": {"id": 7, "kind": "measure", "patch": "p107", "doing": "playing v2 through the pedal", "progress": 0.42, "started_at": 1764706800.0}}
{"type": "levelmatch", "kind": "level", "db": -31.2, "peak_db": -12.4, "recording": true, "seconds": 12.3, "marks": [{"at_s": 0.0, "on": true, "effect": "AnalogCho"}]}
{"type": "levelmatch", "kind": "changed", "patch": "p107"}
{"type": "levelmatch", "kind": "done", "job": {"id": 7, "kind": "measure", "patch": "p107", "doing": "", "progress": 1, "started_at": 1764706800.0}, "result": {}, "error": null}
```

`job` with `"job": null` means no job runs. `changed` with `"patch": null` means the rig, cable, queue, clips or reference changed. On connect, `/api/events` sends one `job` event after `gigs`.

`level` comes from record and listen only, 4 times a second. `db` is the RMS in dBFS of the last 250 ms of raw input, no offset. `peak_db` is the highest raw sample of the last 250 ms in dBFS, no offset. `recording` is true while the gate is open. `seconds` counts the seconds kept so far, 0 while waiting. `marks` is an `LmMark[]`: during a record, the marks so far, in clip seconds. While the gate waits, every mark reads `at_s` 0. During a listen `marks` is `[]`.

### MCP tools

Each tool calls the daemon over HTTP. A waiting tool polls `GET /api/levelmatch/job` every `WAIT_POLL` seconds (1.0) for up to `WAIT_SECONDS` (270). It polls until `last.job.id` equals the id its POST returned. Then it returns `last.result`, or `{"error": last.error}`, or `{"job": ..., "waiting": "still running: call level_match_job(wait=true)"}`. `level_match_job(wait=True)` waits until `job` is null and returns `{job, last}`.

| Tool | Arguments | Calls | Returns |
|---|---|---|---|
| `level_match_status` | `patch=""` | `GET /api/levelmatch` or `GET /patches/{patch}` | `LevelMatch` or `LmPatch` |
| `level_match_setup` | `backup="", gig="", output_device="", input_device="", playback_gain_db=None, replace=False` | `PUT /rig` when a rig field is given, then `POST /queue` when `backup` is given | `LevelMatch` |
| `level_match_patch` | `patch, song=None, clip=None, start_s=None, seconds=None, stomp_effects=None, stomps=None, target_slot=None, show=True` | `PUT /patches/{patch}` (`show` is `current`) | `LmPatch` |
| `level_match_check` | `kind="calibrate", clip="", start_s=5.0, seconds=15.0, solve="", wait=True` | `POST /probe` or `/calibrate` | `LmProbe` or `LmCalibration` |
| `level_match_hiz` | `wait=True` | `POST /hiz` | `LmHiz`, or `LmJob` without `wait` |
| `level_match_tone` | `wait=True` | `POST /tone` | `LmTone`, or `LmJob` without `wait` |
| `level_match_record` | `clip, song="", patch="", replace=False, wait=False` | `POST /record` | `LmJob`, or `LmClip` with `wait` |
| `level_match_listen` | `patch, version=None, seconds=60.0, wait=True` | `POST /patches/{patch}/listen` | `LmListen` |
| `level_match_measure` | `patch, version=None, from_version=None, changes=None, volume=None, tone=None, why="", start_s=None, seconds=None, wait=True` | `POST /patches/{patch}/measure` | `LmVersion` |
| `level_match_note` | `patch, text, kind="note", version=None` | `POST /patches/{patch}/notes` | `LmNote` |
| `level_match_decisions` | `since=0.0, patch=""` | `GET /decisions` | `{now, decisions}` |
| `level_match_decide` | `patch, decision, version=None, text=""` | `POST /patches/{patch}/decision` | `LmPatch` |
| `level_match_save` | `patch, slot=None, replace=False` | `POST /patches/{patch}/save` | the save reply |
| `level_match_job` | `wait=False, stop=False, keep=True` | `GET /job`, or `POST /job/stop` | `{job, last}` |

Every call sends `X-G3xn-Source: claude`. The ClaudeStrip treats `level_match_status`, `level_match_decisions` and `level_match_job` as read-only.

Docstrings carry these lines. `level_match_setup`: "Ask Cameron to press Guitar in or Aux in. playback_gain_db is for the swap rig: the split rig sets its own, from the Hi-Z gain or a calibrate with solve "gain"." `level_match_record`: "Guitar volume at 9." `level_match_decide`: "Record only a decision Cameron made. Put his words in text." `level_match_save`: "Ask Cameron before you save." `level_match_hiz`: "Start it only after Cameron says the aux is in the Hi-Z channel." `level_match_status`: "rig.setup says which rig: swap (One cable) or split (Two channels)."

No tool sets the rig setup or the cable. `level_match_setup` has neither argument. On the split rig its `playback_gain_db` gets the daemon's 400 back as `{"error": ...}`.

### Python interfaces

```python
# g3xn/sound.py: pure numpy
RATE = 48000
SPECTRUM_HZ, THIRD_OCTAVES, OCTAVES
db(x), rms_db(x), k_weight(x), loudness(x), vu(x), levels(x, offset_db=0.0)
align(ref, rec, max_lag_s=0.3, min_lag_s=0.0) -> int
drift(ref, rec, window_s=3.0, search_s=None) -> float   # None: max(0.02, 0.00025 * seconds of ref)
stretch(x, extra) -> ndarray
squash(sent, take, baseline=None) -> dict | None
null_db(di, take) -> float
sine_db(x, hz) -> float                     # one steady sine's peak in dBFS: the test tone and the 60 Hz hum
response(di, take) -> list[dict]
eq_bands(di, take, centres=OCTAVES) -> list[dict]
spectrum(x) -> list[float]
envelope(x, columns) -> dict
write_png(path, rgb), wave_picture(path, tracks, marks=()), eq_picture(path, curves)

# g3xn/audio.py: lazy sounddevice
RATE, BLOCK = 48000, 2400
write_wav(path, x), read_wav(path)
devices() -> {"outputs", "inputs", "problem"}      # ImportError or OSError: the "pip install" problem
installed() -> bool                                # numpy imports and _sd() loads sounddevice
find_device(name, kind) -> int                     # one PortAudio reload when not found and no stream is open
class TakeGate: feed(block) -> "waiting" | "recording" | "done"; take() -> ndarray
class SoundCard(output, input): playrec(signal, lead, tail, stop) / record(on_block, stop) / position() / close()
  # position(): seconds of the padded signal sent so far, lead included; seconds since the stream
  # started during record; None when idle
class SimLoop(device, process=None, guitar=None, speed=1.0, delay_ms=79.0, noise_db=-82.0, hiz=None, aux="pedal"):
  # the same four methods. hiz None: the swap rig, record and playrec go through the pedal (process).
  # hiz set (x -> x): the split rig. record returns hiz(guitar). playrec goes through the pedal when
  # aux is "pedal", and through hiz alone when aux is "hiz". aux is a plain attribute.

# g3xn/levelmatch.py
class LevelMatch(folder, model, submit, emit, watch=None, unwatch=None, sound=None, heard=None, names=None)
  state(), devices(), patch(pid), decisions(since=0.0, pid=""), wave(pid, version=None, listen=None, columns=1000),
  spectrum(pid, versions=None), set_rig(source="app", **fields), build_queue(folder, gig=None, reference_from=94,
  first_own_slot=76, replace=False), set_patch(pid, **fields), add_note(pid, text, kind, version, source),
  decide(pid, decision, version, text, source), next_slot(), slot_for(pid, slot=None), save(pid, slot, replace=False),
  probe(), hiz(), tone(), calibrate(clip=None, start_s=5.0, seconds=15.0, solve=None), record(clip, song="", pid=None,
  replace=False, min_seconds=20, quiet_seconds=10, max_seconds=240), measure(pid, version=None, from_version=None,
  changes=None, volume=None, tone=None, why="", start_s=None, seconds=None, source="app"),
  listen(pid, version=None, seconds=60, quiet_seconds=5), clear_scratch(check=None), job(), stop(keep=True), busy(),
  close()

# g3xn/pedal.py
class ScratchTaken(PedalError)                       # slot, name; the CLI's text. Level match jobs say SCRATCH_TAKEN

# g3xn/daemon.py
PedalWorker.watch(fn), PedalWorker.unwatch(fn)       # fn(pedal, events) on every idle pass
create_app(..., levelmatch_folder=None, sound=None)  # sound: (output, input) -> loop; None = no sound
start_in_thread(..., levelmatch_folder=None, sound=None)

# g3xn/sim.py
VirtualPedal.press(position, echo=False)             # an effect footswitch: flips that effect's on/off
VirtualPedal.live_edits_work                         # exists: False drops knob and on/off live edits

# g3xn/service.py
effect_in(chain, which)                              # moved from daemon._effect_in
write_patch(pedal, patch, slot, replace=False)       # write_tone uses it
```

`app_builder.build` passes `levelmatch_folder=os.path.join(os.path.dirname(model.history_file), "levelmatch")` and `sound=audio.SoundCard` for the real pedal. Under `--sim` it passes `levelmatch_folder=None` and `sound=lambda output, input: audio.SimLoop(device)`, where `device` is the virtual pedal from `pedal_factory`. That loop has no Hi-Z channel, so under `--sim` the Hi-Z gain ends with its "nothing came back" error.

`desktop/release.js` freezes numpy and sounddevice into the release. It drops `--exclude-module numpy` and `--exclude-module sounddevice` (Fact 18) and adds `--hidden-import numpy --hidden-import sounddevice --collect-data _sounddevice_data`. Its prerequisite comment names the `levelmatch` extra next to the app and mcp extras.

## Edge cases

1. The pedal disconnects mid-job: the pedal job fails with `NotConnected`, the job ends with that error, and the stream closes.
2. Cameron switches patch during a measure: every later stomp is skipped, the take is kept, and `problems` says when the pedal left the scratch slot. Nothing is written to the patch he went to.
3. Nothing returns (aux unplugged, monitor dial at 0): the alignment finds no peak above the noise. The job ends with "nothing came back from the pedal: ...".
4. The recording side clips: the measure is kept with the problem named, `squash` null, and `eq_vs_di` and `spectrum` marked not valid.
5. A DI excerpt shorter than 1 s: no drift check, `drift_ms` 0. From 1 s up, the drift is measured.
6. A version adds or removes an effect that a stomp names: the measure refuses with the `effect_in` text before playing.
7. Two clients press Measure at once: the second gets 409 busy.
8. The app switches pedals mid-job: refused. Closing the app mid-job: the job stops and nothing half-written is kept.
9. The scratch slot holds a patch g3xn did not put there: the job fails with `"scratch slot %d holds %r: press Clear the scratch slot (a copy is kept) or pick another scratch slot"`. The CLI and the other tools keep the existing `_claim_scratch` text. Next to that error the rig bar shows a "Clear the scratch slot" button (`POST /scratch/clear`, Route rule 18). A patch g3xn put there stays g3xn's. The state file keeps the name g3xn last wrote, the name it last gave by live edit, and the name of a write that failed half way. With autosave off, a live rename leaves the slot on the written name, and that name still counts as g3xn's.
10. Cameron approves patches out of set order: save without a slot answers 409 until every earlier queue patch is saved or removed. He can send a slot to save out of order. The screen shows the slot before Save.
11. A gig locked for the show covers the target slot: save refuses with the lock text.
12. Under `--sim`, `SimLoop` reads the virtual pedal's edit buffer. Patch volume sets the gain, and patch volume 0 is silent. An enabled compressor squashes 2:1 above -30 dBFS. Recording plays a synthetic strum. It is for screens and tests, not for numbers.
13. The session folder holds the trial's files: `di/under-the-bridge.wav` shows up as a clip, and the old `takes/<slot>` folders are ignored.
14. Another client or the pedal changes the scratch slot during a DI recording: the take ends there and keeps the audio up to 0.5 s before it. During a measure, problem 7 names it.
15. Claude calls `/api/audition` or another pedal route during a job: 409 busy (Threads rule 9).
16. The monitor dial moves between two DIs without a calibrate: the next offset solve flags every clip recorded since the previous calibrate.
17. A Rocksmith or BenQ replugged while the app runs: the next job reloads the device list once and finds it.
18. Cameron presses Hi-Z gain with the aux still in the pedal. The pedal sits at patch volume 0, so nothing comes back. The job ends with "nothing came back through the Hi-Z channel: ...", and the rig does not change.
19. The edit-buffer poll misses a footswitch press on the split rig (Fact 6): the clip lacks that mark. Claude reads the logged stomps back before the first measure. Cameron or Claude types the missing stomp with `PUT /patches/{id}` `stomps`.
20. Cameron stomps a switch before he starts playing. The mark lands at `at_s` 0. Measure step 3 counts stomps at or before `start_s`, so the take starts with that effect in that state.
21. The monitor dial moves on the split rig. The next probe or calibrate fails its `dial` check and clears `calibrated_at` and `probed_at`. Measure then answers "calibrate the loop first", and Record answers "probe the loop first". Every split clip recorded since `rig.dial_at` gets "recorded at an unknown monitor dial: record it again".
22. A clip from the other rig: calibrate and measure answer 409 `"%s was recorded on the %s rig: ..."`. The trial's `under-the-bridge.wav` reads as a swap clip. On the split rig the reference reads null until `ref` is measured with a split clip.
23. The pedal's mixer channel carries hum, or a Windows sound plays, during a split DI. The clip's `noise_db` then passes -60 dBFS, and the noise problem names it.
24. Patch volume 0 does not silence a high-gain patch: the probe checks only the Empty patch (Open question 2). The DI then carries the pedal's noise, and its noise problem shows it.
25. The app talks to an older daemon without `/api/levelmatch`: `GET` answers 404, and the rail hides "Levels".
26. Cameron changes the setup during a job: `PUT /rig` answers 409 busy.
27. The guitar volume stays up during a split probe, calibrate or measure. Its hum and string noise go into the return. The probe's noise reads high, and every take carries the hum. The rig bar's third split line says to turn it to 0.
28. Cameron goes back to One cable after the split rig. `playback_gain_db` is still the split gain, and `calibrated_at` is null. Calibrate solves the gain first, and an offset solve answers 400 "calibrate with solve gain first: ...".
29. A second Hi-Z gain reads over 0.5 dB away from the first. Every older split clip gets "recorded at an unknown monitor dial: record it again". Cameron records those DIs again.
30. Cameron presses Calibrate before any DI exists on the rig's setup, for example right after the first probe or the Hi-Z gain. Calibrate answers 409 with the rig's setup: "record a DI on the split rig first: calibrate plays one". The screen keeps Calibrate disabled until then. An offset solve before the playback level is set answers 409 "set the playback level first: measure the Hi-Z gain, or calibrate with solve gain".
31. The monitor dial moves on the split rig after a calibrate with solve gain. The next offset calibrate fails its `dial` check. Cameron calibrates with Gain again: no dial check, a new playback gain and a new `loop_db`. Each older split clip gets "recorded at an unknown monitor dial: record it again" when the gain moved over 0.5 dB.
32. The Hi-Z channel boosts more or less than the pedal channel. A gain solve then feeds the pedal off guitar level by the difference. Nothing on the split rig can see it. The Hi-Z gain is the way to measure it.

## Left out

1. The do-it-all mode.
2. The automatic level solver across the set. The engine reports the gap and flags patch volume 120. Claude proposes the numbers.
3. Renumbering the HALOWEEN gig's slots after the patches move.
4. The B1X FOUR.
5. Playing takes back in the browser. The PC output feeds the pedal, so that sound goes into the pedal.
6. Merging `voice.py`'s microphone code into `audio.py`.
7. Lowering the whole set in one step. Claude makes a new version of each saved patch and saves it again.
8. Deleting DI clips and versions.
9. Removing `tools/levelmatch`.
10. Checking Do Not Disturb and the BenQ volume. The rig bar shows: Do Not Disturb on, BenQ volume 100 %, monitor dial untouched.
11. Clearing a slot after a saved patch is removed. Remove refuses while the patch is saved.
12. Listen on the split rig. Cameron switches to One cable for it.
13. A Hi-Z channel under `--sim`. There the Hi-Z gain ends with its "nothing came back" error.
14. Push to talk in the release zip. faster_whisper stays excluded, so `voice_installed()` stays false there.

## Success check

1. On the desk PC with the real G3Xn, Cameron builds the queue from the 2026-12-02 backup and the HALOWEEN gig.
2. Cameron picks Two channels. The Hi-Z gain passes with the aux in the Hi-Z channel. Probe passes with `mute_db` under -40 dB. He records a UTB strum and the first song's DI, stomping the song's real switches. Claude reads the logged stomps back. Calibrate passes. A second calibrate passes its `dial` check.
3. `ref` v1 sets the reference. The first song's v1 shows its loudness gap, waveform with the stomp line, spectrum and squash on the Levels screen.
4. Claude makes v2 from chat. Cameron presses Approve v2 on the screen. Claude reads the approval back and saves it to slot 2. The old Empty slot 2 holds the patch, and the pedal switches to slot 2 and plays it.
5. Cameron unplugs and replugs the Rocksmith during the session, then presses Probe. The probe finds the device (Fact 16).
6. Cameron picks One cable and presses Aux in. The aux is already in the pedal input on his rig. Probe passes with `marker_db` within 0.2 dB. Then he picks Two channels again. The setup change cleared the probe and the calibration, so he presses Probe and Calibrate again.
7. `npm run release` in `desktop/` builds the zip. Its `g3xn.exe` shows "Levels" in the rail.

## Open questions for Cameron

Only hardware can answer these. Check them with Cameron at the start of the first walk-through.

1. Does the edit-buffer poll catch a physical footswitch press within 0.15 s?
2. Does patch volume 0 mute a high-gain patch? The probe checks only the Empty patch.
3. Is the Hi-Z channel's response flat from 80 Hz to 4 kHz? The split calibrate's response check needs it.
4. Which mixer channel is the Hi-Z one? Cameron never moves its knobs after the Hi-Z gain.

## Rules decided while Cameron was away

Cameron asked Claude to build on its own while he studied. The amendment does not state these rules and texts. Claude picked them on 2026-12-02. The build uses them as written. Cameron can change any of them later.

1. On the split rig, `PUT /rig` refuses `playback_gain_db` with 400 "the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain". The gain is checked after `setup` applies.
2. A `PUT /rig` body with a refused field changes nothing.
3. A failed `dial` check clears `probed_at` as well as `calibrated_at`. Record then waits for a passed probe.
4. A failed `dial` check gives every split clip recorded since `rig.dial_at` the problem "recorded at an unknown monitor dial: record it again". `dial_at` is a new `LmRig` field for this.
5. A Hi-Z gain that moves `hiz_gain_db` by over 0.5 dB gives every older split clip that same problem.
6. Only a calibrate whose checks all pass stores `rig.loop_db`. The amendment says "the first calibrate".
7. On the swap rig, `solve` is `gain` while `calibrated_at` is null. An offset solve then answers 400 "calibrate with solve gain first: the playback gain is not solved on this rig". This has a side effect. A hand-set swap playback gain clears `calibrated_at`, and the next gain solve overwrites it. So no measure ever runs at a hand-set swap gain. A device rename also forces a gain solve.
8. Calibrate without `clip`, when the rig's setup has no clip, answers 409 "record a DI on the %s rig first: calibrate plays one". This holds on both rigs.
9. The Hi-Z gain hint ends "press Probe", not "press Calibrate". Calibrate cannot run until a split DI exists.
10. The rig bar's third split line: "Guitar volume at 0 while the pedal plays."
11. A split clip's marks are checked against the chain of the patch's newest version, for `ref` its approved version. Typed stomps still need v1's chain.
12. `deltas.vs_previous` is null when the two measures used clips of different setups. The metrics table dims columns from the other rig.
13. The split rig keeps the texts "calibrate the loop first (aux in, the DI patch)" and "%s has no DI yet: record one with the guitar in". Both stay true on the split rig: the aux is in the pedal, and the guitar is in its channel.
14. Three split error texts came from the editor, not the amendment: "the rig setup is swap or split", "probe the loop first: the mute is not checked yet" and "the Hi-Z gain is for the split rig: switch the rig to two channels".
15. The test tone's thresholds and the order of its verdicts came from Claude on 2026-12-03, not from Cameron. A loop over +6 dB is too loud. A return under 20 dB over the silence at 440 Hz is nothing. Noise over -60 dBFS is too much, the DI noise limit. The first thing wrong wins: nothing, then too loud, then noise.
16. The split calibrate by gain (Cameron, 2026-12-03) left these to Claude. A split Record needs only a passed probe, not the playback level, because a gain solve plays a take recorded first. Measure still waits for the playback level (`hiz_at` or `gain_at`) and a passed calibrate. The split default solve is gain until the level is set. A gain solve adds no `dial` check, stores `loop_db` and `dial_at` each time, and flags older split clips when it moves the gain over 0.5 dB. Its first pass steps down 12 dB while it clips, at most three times. The dial text now names both ways to set the level.
