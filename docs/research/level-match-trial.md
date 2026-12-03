# Level match trial (2026-12-02)

This is the hand-run flow from the first level match trial on the real G3Xn. Future agents repeat it step by step. The scripts live in `tools/levelmatch/`. They are prototypes. The level match engine from issue #9 (branch `feat/level-match`) replaces them. Every number below was measured on Cameron's desk PC on 2026-12-02.

The goal is simple. Every patch in the set plays as loud as UTB when Cameron plays its song. No patch clips. Each compressor suits its song.

## Decisions Cameron made

1. Loudness target: perceived loudness (BS.1770 K-weighted), with the VU-style level printed next to it.
2. A song is as loud as Cameron strumming UTB. PIANO MAN fingerpicked comes out as loud as a UTB strum.
3. Past patch volume 120: lower the whole set, and raise a level effect after the amp. Never add gain before the amp.
4. Compression suits the song. No heavy squash followed by lots of make-up gain.
5. Two modes. Auto does every patch. Walk-through does one patch at a time, and Cameron picks remove or enhance.
6. Approvals happen in the Claude chat. A small approve or deny screen comes later.
7. UTB goes to slot 1 as the reference. Kept patches follow in set order with no gaps.
8. Order of work: one patch until the process is right, then the screen (built by a helper agent), then all patches, then the full engine.
9. Dummy stomp: when Cameron records a DI, the Empty patch carries an effect that changes nothing. He stomps it where the song switches an effect, for example the chorus. The recorder logs the moment. Playback flips the real effect at the same moment. This is not built yet.
10. Guitar volume knob at 9 for every DI recording.

## Rig and cables

1. PC output: the BenQ GW2475H monitor's headphone jack. In WASAPI it is "BenQ GW2475H (Intel(R) Display Audio)". It is the Windows default output at 100 %.
2. The aux cable goes from that jack into the pedal's guitar INPUT. The plug type (TS or TRS) is unknown. So the test signal goes on the left channel only, and the right channel stays silent. A stereo plug in a mono jack shorts the right channel, and a silent right channel makes that harmless.
3. Pedal output goes to the mixer. The mixer EQ is flat with no high-pass filter.
4. The mixer's monitor output feeds the Rocksmith USB Guitar Adapter. That output sits before the channel gain, so Cameron's channel gain and fader do not change the test level. The monitor dial does. It is at 5 now.
5. The Rocksmith adapter is the PC input: WASAPI, 48 kHz, two identical channels. The scripts use channel 0.
6. Turn on Windows Do Not Disturb before tests. Windows sounds play out the BenQ into the pedal.
7. Do not touch the monitor dial or the BenQ volume during a session. If either moves, recalibrate (step 13).

## The flow

All commands run from the repo root with the repo's Python: `.venv\Scripts\python.exe`.

1. Before you start.
   Check the Agent Bus for another session on the pedal. Set `pedal_mode("g3xn")` (the mode file pointed at the B1X FOUR this time). Close ToneLib. Make sure `pedal_status` answers.

2. Back up the pedal and check the backup.
   Run the MCP tool `backup_pedal`. Then:
   ```
   .venv\Scripts\python.exe tools\levelmatch\check_backup.py %USERPROFILE%\g3xn-backups\<timestamp>
   ```
   It prints `files 150 slots 150 missing []`, then `bad []`, then the non-Empty count and the user slots. Pass: 150 files, nothing missing, nothing bad. Copy the folder into `data\pedal_dump\backup-<timestamp>` too (gitignored). This trial's backup is `2026-12-02_194655`. It held 141 non-Empty slots, and UTB was slot 94.

3. Wipe, only when Cameron asks for it.
   ```
   .venv\Scripts\python.exe tools\levelmatch\wipe.py %USERPROFILE%\g3xn-backups\<timestamp>
   ```
   It writes the pedal's own Empty patch over every non-Empty slot, factory demos included. Before each write it checks that the slot still holds what the backup says. It stops at the first difference. It never writes the slot the pedal is on. Pass: the last line says `not Empty: []`. On 2026-12-02 it cleared 141 slots.

4. Put the reference patch in place.
   ```
   .venv\Scripts\python.exe tools\levelmatch\restore_utb.py
   ```
   With no arguments it writes UTB from slot 94 of the 2026-12-02 backup into slot 1. With `<file.zptc> <slot>` it restores any patch into an Empty slot. Pass: `same bytes: True`. This also proves a restore from the backup works.

5. Probe the loop. The aux is in the pedal input, and the pedal sits on an Empty slot (105 here).
   ```
   .venv\Scripts\python.exe tools\levelmatch\probe.py BenQ
   ```
   It records 3 s of silence for hum, then plays 60 ms chirps from -46 to -16 dBFS. Each line gives the delay, the return level, the signal-to-noise ratio, the strongest echo and clipped samples. Results on 2026-12-02: delay 78.7 to 79.6 ms, return 1.0 dB under what went out at every level, noise -82 dBFS RMS, 60 Hz hum at -109 dB, a faint 1 kHz whine at -95 dB, no echo, no clipping. Pass: the same delay on every line, the same gain on every line, no echo above -30 dB.

6. Record the DI. Cameron plugs the guitar into the pedal input with its volume at 9. The pedal stays on the Empty slot.
   ```
   .venv\Scripts\python.exe -u tools\levelmatch\record_di.py
   ```
   Run it in the background. It waits for sound above -60 dBFS and keeps 1 s before it. It stops after 10 s of quiet once 30 s are in, or at 4 minutes. To end a take, Cameron turns the guitar volume to 0 for 10 s. Guitar hum can hold the quiet gate open otherwise. It saves `~\.g3xn\levelmatch\di\take-<time>.wav` (mono, 48 kHz, 24-bit). It prints each playing stretch. The Under the Bridge take ran 120.9 s. The song part was the 80.7 s stretch from 24.3 to 105.0 s, peaking at -8.5 dBFS with no clipping.

7. Cut the song part into its own clip.
   ```
   .venv\Scripts\python.exe tools\levelmatch\cut_clip.py %USERPROFILE%\.g3xn\levelmatch\di\take-20261202-200525.wav 23.8 105.5 under-the-bridge 10 23
   ```
   The last two numbers are a quiet stretch. The script reports its hum. Result: `under-the-bridge.wav`, 81.7 s, peak -8.5 dBFS, RMS -28.6 dBFS. With the guitar plugged in and silent, noise sat at -80.4 dBFS.

8. Swap back to the aux. Cameron unplugs the guitar and plugs the aux cable into the pedal input.

9. Calibrate the playback through the Empty patch.
   ```
   .venv\Scripts\python.exe tools\levelmatch\measure.py under-the-bridge 105 1.5 5 15
   ```
   The arguments are clip, slot, playback gain in dB, start second and length. The script selects the slot without editing it. It plays the clip, lines the return up with the DI and prints JSON. The JSON holds delay, clock drift, loudness, VU-style level, peak, crest, clipped samples, level against the DI, the null depth and the squash. Pass: `back_vs_di_db` near 0 and `clipped` 0.
   On 2026-12-02, +1.0 dB playback came back 0.5 dB under the DI. So +1.5 dB makes the Empty return equal the DI. That puts the guitar's own level into the pedal input. The delay was 79 to 80 ms. Loudness, VU level and peak matched the DI within 0.5 dB. Crest matched within 0.2 dB.

10. Check the loop's frequency response.
    ```
    .venv\Scripts\python.exe tools\levelmatch\response.py under-the-bridge 105 5 15
    ```
    Use the same start and length as the take. It prints the level per third-octave band, coherence, and the null before and after applying the measured response. Results: flat within 0.5 dB from 80 Hz to 4 kHz. Below 63 Hz the loop loses 1 to 2.6 dB. Above 5 kHz it loses 1 to 4 dB, where the take holds very little energy. The plain null was -14 dB. After applying the response it was -24 dB. Half a sample of timing offset remained (19 microseconds). Pass: flat within 1 dB from 80 Hz to 4 kHz. The loop then does not colour level readings.

11. Measure a patch.
    ```
    .venv\Scripts\python.exe tools\levelmatch\measure.py under-the-bridge 1 1.5
    ```
    Leave out start and length to play the whole clip. Watch `back.clipped`. If it is above 0, the recording side clipped and the squash and EQ numbers are wrong. Turn the monitor dial down and go to step 13. The BenQ and Rocksmith clocks drift apart by about 10 ms over 82 s. Alignment uses the start, so long takes smear a little at the end.

12. Look at the waveform and the EQ.
    ```
    .venv\Scripts\python.exe tools\levelmatch\plot.py under-the-bridge 1
    ```
    Give one or more slots. It writes `~\.g3xn\levelmatch\plots\<clip>-wave.png` and `<clip>-eq.png`. Read them with the Read tool. In the waveform, the DI is grey on top and each take follows in colour. A solid block at full height means clipping. The EQ picture shows each curve shifted to the DI's overall level, so only the shape differs. The script also prints the EQ difference per octave. Each take is compared with the stretch of the DI it came from (start from the take's `.json`).

13. When the monitor dial moves, find the recorder offset.
    Run step 9 again at the new setting. The playback gain stays at +1.5 dB, because the dial sits after the pedal and does not change what the pedal hears. Only the readings shift. At dial 5 the Empty patch returned -3.27 dB against the DI. So add 3.27 dB to every later reading to compare it with the DI. The delay stayed at 79 ms.

## Results so far: UTB through the Under the Bridge DI

1. First run, whole clip, first dial setting. UTB came back 17.8 dB above the DI in level and 19.8 LU above it in loudness. The capture went over full scale. The float stream reached +0.89 dBFS, and 1,535 samples passed 0.999. The saved WAV is flat at exactly 1.0 there, because `save24` clips at full scale. The waveform picture shows a solid block in the second half, where Cameron dug in. The squash number from this run (slope 1.035) is not valid.
2. After the dial went to 5: the loudest 20 s (from 50 s) peaked at -0.16 dBFS with nothing clipped. Measured: +11.27 dB level and +13.09 LU loudness. With the 3.27 dB offset, that is about +14.5 dB level and +16.4 LU loudness against the DI. The capture had overflowed on the recording side. At dial 5 the same material passes clean, so the pedal output did not clip in that stretch.
3. Squash at dial 5: slope 0.866. The Empty patch reads 1.03 with the same method, so read slopes against 1.03. UTB evens out Cameron's playing by about 1.2 to 1. That is light compression.
4. EQ against the DI at equal level, from the clipped first run: 5 to 6 dB less below 125 Hz, and 10 to 11 dB more at 2 to 4 kHz. The clipping adds false treble, so re-measure the top end from a clean take.

## UTB's knobs (slot 94 in the backup, now slot 1)

Patch volume 109. DSP 70.3 %.

1. Comp (on): Sense 2, ATTCK 1, Tone 3, VOL 63.
2. MS 1959 (on): Bass 7, MID 68, Treble 45, PRSNC 13, Input1 10, Input2 9, VOL 95, SOLO 0.
3. MS4x12 (on): MIC 1, D57:D421 34, Hi 41, Lo 48.
4. AnalogCho (off): Depth 55, Rate 56, Tone 15, Mix 49.
5. Room (on): PreD 32, Decay 16, Mix 35, Tail 1.
6. OutputBST (on): Range 1, Boost 49, Tone 51, VOL 100.

OutputBST Boost 49 and patch volume 109 make most of the +14.5 dB over the DI.

## Research: the Under the Bridge sound

The sources agree on a compressed clean Strat into a bright Marshall. They mention a Dyna Comp-style compressor on the intro, and the bridge pickup. They disagree on the exact guitar on the record. The producer says the intro was recorded later than the rest, with a different setup. UTB's Comp effect is the Zoom version of the MXR Dyna Comp.

1. [Potential Under the Bridge Amp Settings](https://www.guitarchalk.com/under-the-bridge-amp-settings/)
2. [Guitar Tones at GAK: John Frusciante](https://www.gak.co.uk/blog/guitar-tones-at-gak-john-frusciante/)
3. [Brendan O'Brien on recording the Under The Bridge intro](https://www.musicradar.com/news/brendan-obrien-red-hot-chili-peppers-john-frusciante)
4. [John Frusciante gear, Ground Guitar](https://www.groundguitar.com/john-frusciante-gear)

## Pitfalls we hit

1. Sending to "Speakers (High Definition Audio Device)" gave silence. The aux was in the BenQ monitor's jack. Find the output Cameron uses, and play a short test he can hear.
2. The quiet gate stayed open on guitar hum. Turning the guitar volume to 0 ends a take.
3. WASAPI device numbers changed after replugging. Find devices by name, never by number.
4. The recording side overflows before the pedal does. A hot patch reads +15 dB or more over the DI. Leave room on the recording side, and check `back.clipped` on every run.
5. Cameron called the monitor dial both "5" and "10" during the session. Trust the Empty patch reading, not the number on the dial.
6. The squash method reads 1.03 on a patch that does nothing. Compare slopes against the Empty patch reading.

## The enhance loop on UTB (done, approved)

Each version played the whole 81.7 s take at dial 5, +1.5 dB playback, through scratch slot 150. The chorus came on at 61.7 s by a live stomp (`measure.py ... 0 0 "61.7=AnalogCho:on"`), landing at 61.72 s. Cameron listened through his speakers and answered in chat. Readings are raw at dial 5 (add 3.27 dB to compare with the DI). Squash slopes read against 1.03 for the Empty patch.

1. v2: UTB with the chorus on for the last 20 s only. Cameron: "chorus only for last 20 secs". Level +10.30 dB, loudness +12.15 LU, peak -0.19 dBFS, slope 0.985.
2. v3: Comp Sense 2 to 3, MS 1959 Bass 7 to 15. Cameron asked for "the tiniest bit more compression" on the pick attack and "a bit more warmth/body" while keeping it bright. Level +10.87 dB, loudness +12.64 LU, peak -0.14 dBFS, slope 0.937.
3. v4: Comp ATTCK FAST to SLOW. Cameron asked to "bring the pick attack back". He also asked for a touch more reverb, then took it back ("dont touch the reverb"). Level +12.71 dB, loudness +14.40 LU, peak -0.11 dBFS, slope 0.902. Cameron: "chorus is incredible holy shit this is perfect".
4. Saved v4 to slot 1 as "utb" with the chorus stored off. The replaced patch is in ~/g3xn-backups/replaced/2026-12-02_202111_001_utb.zptc. The takes of each version are in ~/.g3xn/levelmatch/takes/150-v2, 150-v3 and 150-v4.

Approved UTB knobs: Comp Sense 3, ATTCK SLOW (0), Tone 3, VOL 63. MS 1959 Bass 15, MID 68, Treble 45, PRSNC 13, Input1 10, Input2 9, VOL 95. MS4x12 unchanged. AnalogCho off (stomp on for the ending). Room unchanged (Mix 35). OutputBST unchanged (Boost 49). Patch volume 109.

What the loop taught us. Change one or two knobs per round, and say each change in the pedal's own words. Keep the level the same between versions while Cameron judges tone, because louder sounds better. Note that v4 came out 1.8 dB louder than v3 from the slow attack alone. Play the whole take, with the stomps where they belong. Cameron judges the stomped section last ("ill wait for chorus part tho to judge").

## Open steps

1. Record a short strum through UTB. That strum sets the reference loudness for the set.
2. Gain staging for the whole set: decide the reference level so the hottest patch has room (the recording side peaks at -0.11 dBFS on UTB at dial 5 today).
3. Move to the next patch: record its song's DI with a dummy stomp marking where effects switch, then remove or enhance.
