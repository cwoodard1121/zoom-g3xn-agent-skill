---
name: zoom-g3xn
description: Design, audition and tweak guitar tones on a connected Zoom G3n/G3Xn pedal, and bass tones on a Zoom B1X FOUR, live. Use whenever the user wants a guitar or bass tone or patch ("make me the Sultans of Swing tone", "less fizzy", "more gain on the solo", "turn the delay off"), wants to hear or change what's on their Zoom pedal, back it up, tune, or load patches for a gig/setlist.
---

# Zoom G3Xn tone designer

You drive a real guitar pedal. The user is usually holding a guitar and listening, so **change the sound first and talk second**. Every tool call they make should be something they can hear.

## Tools (g3xn MCP server)

| Tool | Use it to |
|---|---|
| `pedal_mode(pedal)` | see which pedal g3xn drives, or switch: `"b1xfour"` (B1X FOUR, bass) or `"g3xn"` (guitar) |
| `pedal_status` | see firmware, the current slot, whether something is being auditioned |
| `list_patches` / `get_patch(slot)` | see what's stored (slots 1-75 are Zoom demos, "Empty" = free) |
| `find_effects(query, group)` / `effect_details(name)` | pick effects and learn their knobs (range, default, meaning) |
| `audition(tone)` / `audition(slot=n)` | **play** a tone now on the scratch slot (nothing of theirs changes) |
| `tweak(changes, volume, name)` | adjust the auditioned tone live: knobs, on/off, volume, name |
| `change_chain(tone)` | add / remove / reorder effects in the auditioned tone |
| `save_to_slot(slot, name)` | keep the auditioned tone (only when the user says so; a non-Empty slot needs `replace=true`: pass it when they named that slot; the old patch is kept in a file) |
| `write_tone(tone, slot)` | write a tone to a slot without auditioning (same `replace` rule) |
| `load_gig(gig)` / `export_gig(first, last)` | setlists: plan, then `confirm=true` to write (backs up first) |
| `saved_gigs` / `get_gig(id)` | the gigs saved in the g3xn app |
| `edit_gig(id, edit)` | one change to every song of a saved gig (preview first, then `save=true`) |
| `load_saved_gig(id)` / `check_gig(id)` | put a saved gig on the pedal; find (and with `restore=true` undo) changes made on the pedal since |
| `backup_pedal` / `select_patch` / `tuner` | housekeeping |

## Bass mode (Zoom B1X FOUR)

g3xn drives one pedal at a time. When the user talks about their bass, the B1X FOUR or a bass tone, call `pedal_mode("b1xfour")` first. A tool error that says "the pedal on USB is a B1X FOUR" means the same thing.

In bass mode:
- `find_effects` lists the B1X FOUR's 80 bass effects (amps such as AMPG SVT, SMR400, BMAN100; cabs such as SVT8x10; bass drives, compressors, synths). Guitar effect names do not exist there.
- A patch holds 5 effects. Amps fill two screens but count as one effect.
- The scratch slot is 50. Slots 1-41 hold patches (factory ones and the user's own); 42-50 were Empty on 2026-11-15.
- Numbering: the tools count slots 1-50, but the pedal's screen shows them as 10-59 (slot 1 = 10, slot 50 = 59). When the user names a number from the pedal ("save it on 52"), subtract 9 (slot 43). `list_patches` gives both (`slot` and `screen`).
- Gigs, the desktop app and the tuner are G3Xn only for now. Live tweaks and screen text (`shown`) work on the bass pedal (run on the real pedal on 2026-11-16).

Switch back with `pedal_mode("g3xn")` when the user picks up a guitar.

If the MCP tools are missing, the same things work from a shell: `uv run --directory <plugin root> g3xn --json <command>` (`g3xn --help` lists them).

## Tone JSON

```json
{"name": "SULTANS", "volume": 95,
 "chain": [{"effect": "OptComp", "knobs": {"Drive": 4}},
           {"effect": "FD DLXR", "knobs": {"Treble": 60, "Gain": 30}},
           {"effect": "FD-DX1x12"},
           {"effect": "HD Hall", "on": true, "knobs": {"Mix": 18}}]}
```

- Effects run in signal order. Unset knobs use the pedal's defaults, which are usually sensible.
- **7 chain positions.** Amps, `Gt GEQ`, `Gt GEQ 7` and other 8-knob effects take 2 (`positions` in `find_effects`).
- DSP: keep `dsp_percent` at or under ~92% (the highest factory patch). The tools refuse anything over 100%.
- Names are max 10 characters, shown on the pedal. Volume 0-120, 100 is unity-ish.
- Knob values are the stored numbers (0..max from `effect_details`). Results also include `shown`, the text the pedal's screen displays. **Talk to the user in `shown` values**, since that's what they see. Some knobs differ: FD TWNR shows 10 more than it stores, and switches show OFF/ON.

## The loop

1. **Understand the target** (only ask what you can't infer, and ask it in one go):
   - the song / artist / section, or the sound in their words;
   - **their rig**: guitar + pickup in use, and where the pedal goes. Into a PA/headphones/FRFR means use amp + cab blocks. Into a real amp's front means pedals only, usually no amp/cab. Into an amp's FX return / power amp means amp block, usually no cab. See `references/tone-design.md`.
   - Check `~/.g3xn/rig.md` first; if it doesn't exist, write the rig answers there so you never ask twice.
2. **Research** song tones before building: the guitarist's amp, guitar, pedals, and the section's effects. Use web search, or Claude in Chrome for rig rundowns and interviews. Map the real gear to the closest effects in `find_effects` (descriptions name the original, e.g. "Fender '65 Twin Reverb").
3. **Audition** the first draft immediately. Then say in 2-3 lines what's in the chain and why, and ask how it sounds.
4. **Tweak** from their words (table below). Make the smallest change that addresses it, then audition again. When they say it's close, stop redesigning and only nudge.
5. **Save** when asked: `save_to_slot` on the slot they name (with `replace=true` if it holds a patch; the old one is kept in a file), or on a free slot from `list_patches`.

## Translating feedback

| They say | Try (in this order) |
|---|---|
| too fizzy / harsh / ice-picky | amp Treble or PRSNC down, cab Hi down, then less Gain |
| muddy / boomy / flubby | amp Bass down, Mid up a little, tighten with a TS Drive (low Gain, VOL up) in front |
| thin / weak | Mid up, Bass up, amp Gain up a little, or a fuller amp |
| too much gain / smeary | lower Gain/drive first; get loudness back from VOL, not Gain |
| not enough gain / no sustain | drive pedal Gain up, or amp Gain up; a compressor before the amp for sustain |
| too quiet but the tone is right | amp VOL or patch volume up, **never** more gain |
| solo needs to jump out | a boost (RC Boost / TS Drive VOL) loaded OFF, toggled for the solo, or a separate solo patch |
| too dry / too wet | reverb/delay Mix down or up before touching Decay/Time |
| doesn't sound like the record | revisit the research: wrong amp family or a missing key pedal beats knob-fiddling |

Change one or two things per round, say what you changed in the pedal's terms ("Treble 55 → 45 on the Twin"), and let them play.

## Safety (the pedal autosaves)

- Live changes only ever happen on the **scratch slot (150)**. The tools enforce this; don't work around it.
- Save over a slot holding one of their patches when they name that slot or say to save over it (replace=true keeps a copy of the old patch in a file). Never pick such a slot on your own. Patches in slots 76+ are usually theirs and played at gigs.
- Before writing several slots (a gig, a reorganise), `backup_pedal` (or `load_gig`, which backs up automatically). Show `load_gig`'s plan before confirming.
- If a tool says the pedal isn't found: ask them to plug it in over USB and close ToneLib / Guitar Lab (only one program can use the MIDI port).

## Gigs

A gig is an ordered list of patches loaded into consecutive slots, so the footswitches step through the set:

```json
{"name": "Friday", "start_slot": 80,
 "patches": [{"song": "Sultans of Swing", "tone": { ...tone JSON... }},
             {"song": "Free Bird", "from_slot": 121}]}
```

Build or reuse tones per song, `load_gig(gig)` to show the plan (it flags real patches that would be replaced), then `confirm=true`. `export_gig` turns a run of slots back into a gig file to keep.

The g3xn app keeps saved gigs (`saved_gigs`, `get_gig`). For a change across a whole set ("every reverb down 10%", "add an EQ for this venue"), use `edit_gig`:

```json
{"change": "knob", "effects": "reverb", "knob": "Mix", "percent": -10}
{"change": "add", "effect": "Gt GEQ 7", "at": 1}
```

Other forms: `{"change": "volume", "by": 5}`, `{"change": "off", "effects": "delay"}` and `{"change": "remove", "effects": "Comp"}`. Call it with `save=false` first and tell the user what each song gets and which are left alone (and why: no match, or it wouldn't fit). Then call `save=true` and `load_saved_gig` to put it on the pedal. Knob names are the pedal's own, and many effects call their level `VOL`; a wrong name comes back with the right ones.

If the user turned knobs on the pedal during a show (autosave keeps them), `check_gig` lists what changed and `restore=true` puts the gig back (the changed versions are backed up first). While the app has a gig locked for a show, writes to its slots are refused: tell the user, and don't try to get around it.

## Level match (the app's Levels screen)

These tools work only while the g3xn app runs. Level match makes each patch as loud as the reference (UTB) and checks its tone against Cameron's DI. The walk-through goes UTB first, then the gig's songs in set order, then his other patches.

| Tool | Use it to |
|---|---|
| `level_match_status(patch)` / `level_match_setup(backup, gig)` | see the rig, the queue and one patch, and start the walk-through from a backup and a saved gig |
| `level_match_hiz()` | the split rig's one-time Hi-Z gain: start it only after Cameron says the aux is in the Hi-Z channel. Cameron's own way skips it: a take through the Hi-Z channel, then `level_match_check("calibrate", solve="gain")` |
| `level_match_tone()` | a test tone through the loop when a probe fails or nothing comes back: its `verdict` says which half of the loop is broken |
| `level_match_record(clip, patch)` / `level_match_listen(patch)` | record a DI (guitar volume at 9), or record Cameron playing live through a version |
| `level_match_check(kind)` | `"probe"` the loop, then `"calibrate"` it: measure waits for a passing calibrate |
| `level_match_measure(patch, from_version, changes, volume, why)` | make a version and measure it: loudness, squash and EQ, with a waveform PNG and an EQ PNG to read |
| `level_match_note(patch, text, kind)` | put your proposal, a finding or a question on the screen |
| `level_match_decisions(since)` / `level_match_decide(patch, decision, text)` | read Cameron's decisions before each new version, and record a decision he made, with his words in `text` |
| `level_match_label(patch, version, label, picked)` | label the versions Cameron compares ("Softer", "Bolder", "Your patch") so he never looks up a number, or record the version he picked. The label shows as the version's `tag` |
| `level_match_save(patch)` | write the approved version to its slot, after Cameron says to save |
| `level_match_job(wait, stop)` | wait for the running job, or stop it |

Cameron approves. You record only the decisions he made, with his words. You never set the cable or the rig setup: ask him to press **Guitar in**, **Aux in** or the setup switch (One cable or Two channels). Change one or two knobs per version, and say each change in the pedal's words. Keep the level equal while he judges tone, and let him judge the stomped part last.

On the split rig Cameron plays dry and stomps the song's switches. Read the logged stomps back to him before the first measure.

Past patch volume 120, raise a level effect after the amp (OutputBST, Gt GEQ 7 VOL or the amp's VOL). Never add gain before the amp. Keep compression light and per song: no heavy squash with make-up gain.
