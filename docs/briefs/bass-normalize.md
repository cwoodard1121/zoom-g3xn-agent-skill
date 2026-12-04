# Brief: normalize my friend's bass patches

Cameron wrote this brief on 2026-12-04. Run it start to finish. Keep a checklist with the task tools and tick each step as it finishes.

## The job

My friend has a Zoom B1X FOUR bass pedal. Make every one of his own patches play at the same volume, with less clipping.

- His own patches only. Leave the Zoom factory patches alone.
- One shared volume for every patch, not a level per song.
- Less clipping and less fizz. Slap peaks must not crack.
- Keep each patch's character. This is a level and clipping pass, not a redesign.

## The recording

Cameron records one take of about 1 minute through the level match recorder. The friend plays a mix of styles in it: slap, fingerstyle (Sultans of Swing style), and picked or hard-hit parts. Every patch is measured with this same take. Do not ask for a take per patch.

Before you use the take, check it for clicks (sample jumps 10 to 20 times the usual step). Drive turns a click into a crack. If it has clicks, tell Cameron where they are and ask for a new take.

## Pedal facts

- Switch the plugin to bass first: `pedal_mode("b1xfour")`. Check the B1X FOUR answers with `pedal_status`.
- 50 slots. Scratch slot 50. The pedal's screen shows slot n as n+9, so subtract 9 from a number Cameron reads off the pedal.
- 5 effects per patch. The bass effects include LMT-76 (1176 limiter), 160 Comp, OptComp, MB Comp and DYN Comp.
- Back up the whole pedal with `backup_pedal` before you write anything.
- This pedal is the friend's, not Cameron's. data/b1xfour/ holds a dump of Cameron's own B1X FOUR, which is not this pedal.

## Steps, in this order

Tell Cameron in one short line when each step finishes.

1. Back up the pedal and list every slot.
2. Split his own patches from the factory patches. Compare against the B1X FOUR factory preset list (search Zoom's preset list if you need it) and Cameron's dump in data/b1xfour/. Show Cameron the list of his own patches and wait for an OK before you go on.
3. Set up the level match rig on this PC. Read memory note g3xn-test-loop and docs/research/level-match-trial.md. This is a different pedal, so run the probe and an Offset calibrate (Length 60 to 80 s). If this PC has no loop set up, stop and ask Cameron how the cables run.
4. Record the 1 minute take and check it for clicks.
5. Reamp the take through every one of his patches on scratch slot 50. Measure loudness (LUFS), true peak and squash for each.
6. Pick the target loudness. Use the level the cleaner patches already reach. Never pick a target that makes the set quiet.
7. Fix each patch:
   - Keep block volumes near unity. Clipping inside the chain does not show at the output peak.
   - Set the level with the patch volume.
   - When slap or hard hits crack, put an LMT-76 before the amp or drive. That fixed the same problem on the guitar.
   - Use less drive than you think. Cut a 2 to 4 kHz peak that sits well above the DI. Do not add lows to tame harshness.
   - If a patch already holds 5 effects, swap the weakest compressor for the LMT-76. Do not drop an effect that shapes the tone.
8. Save over each of his slots (`replace=true`, the old patch is kept in a file).
9. Measure every patch again. Every patch sits within 1 LU of the target, with no cracks on the slap part.
10. Report: one line per patch with its slot as the pedal shows it, the level before and after, and what changed. Send Cameron the before and after takes.

## Rules

- No clipped samples is not proof. Cameron hears crackle before the meters show it. Read memory note tone-taste-less-distortion.
- Never hand Cameron a quieter version to judge tone.
- One final version per patch, chosen by you. No A/B sets unless he asks.
- Do not touch the mixer, monitor volume or monitor dials mid-session, and do not ask Cameron to.
- Do not touch Zoom factory patches or Empty slots, except scratch slot 50.
