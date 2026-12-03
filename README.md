# g3xn

A desktop app, a Claude plugin, a command line and a Python library for Zoom pedals.

g3xn works with the Zoom G3Xn guitar pedal and the Zoom B1X FOUR bass pedal.

> *"Give me the Sultans of Swing tone."* … *"Less fizzy."* … *"Save it to 123."*
> You say what you want. You hear it on the pedal.

g3xn talks to the pedal over USB-MIDI. You do not need ToneLib or Guitar Lab. It knows every effect by name: 162 on the G3Xn and 80 on the B1X FOUR. You hear a change about a tenth of a second after you make it.

g3xn has four parts. All four share one pedal.

| Part | What you get |
|---|---|
| [Desktop app](#the-desktop-app) | A stompbox rack, your patches, gigs, a stage page, a tuner, level match and a phone remote |
| [Claude plugin](#use-it-with-claude) | An MCP server and a skill. You design tones by talking, and Claude auditions and tweaks them live |
| [Command line](#command-line) | `g3xn audition`, `g3xn set`, `g3xn save`, backups, gigs and the tuner |
| [Python library](#python) | `Pedal`, `Patch` and the effect catalog, for your own scripts |

```text
$ g3xn audition examples/texas_blues.json
TEXAS BLUE  (volume 90, DSP 55.5%)
  1. TS Drive   on  Gain=35  Boost=0  Tone=60  VOL=85
  2. FD TWNR    on  Bass=40  MID=50  Treble=55  BRGHT=0  Gain=40  VOL=70  DEPTH=40  SPEED=40
  3. Spring     on  PreD=0  Decay=19  Mix=25  Tail=0

$ g3xn set "FD TWNR" Treble 40     # too ice-picky? hear the fix instantly
$ g3xn save 123                    # keep it
```

> Tested on a G3Xn with firmware 2.20 and a B1X FOUR with firmware 2.00. The G3n uses the same protocol as the G3Xn. Nobody has tested it on a G3n yet. g3xn is not affiliated with Zoom.

---

## The desktop app

![The Tone page: the effect chain as a row of stompboxes](docs/img/app-tone.png)

The app shows your pedal in one window. It also runs in a browser tab and on a phone. The bar at the top always says what the pedal does now. **Guitar** and **Bass** in that bar switch between the G3Xn and the B1X FOUR. **Let go of the pedal** frees the pedal for ToneLib, and **Take it back** gets it again. The rail holds the pages.

### Tone

The tone playing now, as a rack of stompboxes. Each effect has the knobs the pedal has and the values its screen shows. Drag a knob up or down, scroll on it, or use the arrow keys. You hear the change at once. Click a footswitch to turn an effect on or off. Drag to add, swap and reorder effects.

The app never edits your own patches in place. Your first change to a stored patch copies it to the scratch slot. **Keep it in a slot** saves it. **Save over** replaces the patch you started from, and the old patch goes to a file. **A** and **B** keep two versions to flip between. Every change goes into the history, so undo goes back as far as you like.

Claude sits at the bottom of the rack. Type a change, and Claude makes it on the pedal. With the `voice` extra, press and hold **Hold to talk**, then say it. Claude in the app uses your own Claude Code login, so you need [Claude Code](https://claude.com/claude-code) for it.

### Patches

Every slot on the pedal, in its banks. Pick a patch and press **Tweak a copy** to open it on the Tone page. The app keeps a backup of the whole pedal each time you plug it in and something changed. Each backup lists the slots that changed, and you can put one slot back as it was.

### Gigs

A gig is a setlist. Each song gets a patch and notes. **Load to pedal** puts the songs on a run of slots in set order. The pedal's own footswitches then step through the set. The app backs up the whole pedal first. Ask Claude to change every song at once ("every reverb down 10%").

**Send my gigs** and **Get gigs** move your gigs between computers through a private repo in your own GitHub. Sign in once on the Gigs page. **Sign in with GitHub** runs the login of the [GitHub CLI](https://cli.github.com). The app shows a code, your browser opens github.com/login/device, and you type the code there. If you use `gh` already, the app is signed in already. Without the CLI, paste a GitHub token with the `repo` scope. The first **Send my gigs** makes a private repo, `<you>/g3xn-gigs`. On another computer, sign in and press **Get gigs**. Sending keeps the version of each gig on this computer. Getting keeps the version on GitHub, and the gig it replaces goes to the `deleted` folder. The slots a gig went into stay on each computer.

### Stage

The song you are on, in letters you can read standing up. The page follows the pedal: stomp to the next patch, and the next song comes up. Arrow keys, space and Page Up/Down step through the set, so a Bluetooth page-turner pedal works too. Between songs in different tunings, a **RETUNE** banner says which strings change.

Tap in to start the song clock. The lyrics follow it, and so do the song's cues, which switch effects at set points. The ghost band plays the song's recording when the band is not there, and the lyrics follow the recording. After the show, the recap lists the patches you changed on the pedal and puts them all back.

### Tuner

The pedal's tuner, big enough to read from where you stand. The tuner is on while the page is open and off when you leave it.

### Levels: level match

The Levels page makes every patch as loud as your reference patch. It also checks the tone of each patch against your dry guitar. The page shows only when the `levelmatch` extra is installed. See [Level match](#level-match) for how it works.

### Phone remote

**Phone** in the top bar shows a QR code, an address and a six-digit code. Open the address on your phone and type the code. The phone then has the whole app until you forget it there. The phone works on the same Wi-Fi, or on a hotspot from the computer or the phone. With [Tailscale](https://tailscale.com) on both devices, it works from anywhere over https. Over https, the phone also lends its mic for push to talk.

### Notifications

When a level match job ends, g3xn tells you in one line. An example is "Record all done: 12 songs, 1 too hot". The desktop app shows the line as a Windows notification. The daemon sends the same line to your phone through [ntfy](https://ntfy.sh).

The phone gets nothing until you set an ntfy topic. Put it in `~/.g3xn/notify.json`:

```json
{"ntfy": {"server": "https://ntfy.sh", "topic": "your-topic", "token": ""}}
```

Or set `G3XN_NTFY_TOPIC` (with `G3XN_NTFY_SERVER` and `G3XN_NTFY_TOKEN` if you need them). g3xn also reads the ntfy section of the `config.json` that `NOTIFY_CONFIG` names. Put `"phone": false` or `"desktop": false` in `notify.json` to turn one off. `G3XN_NOTIFY=off` turns both off. `G3XN_NOTIFY=phone` or `G3XN_NOTIFY=desktop` keeps only that one. Only the desktop app (`g3xn.exe`) shows the Windows notification. `g3xn-app` and a browser tab do not.

### Download

The [latest release](https://github.com/cwoodard1121/zoom-g3xn-agent-skill/releases/latest) is a zip for Windows. Unzip it anywhere and run `g3xn.exe`. It needs no Python and no copy of this repo.

```text
g3xn.exe           start on the pedal you used last (the app opens on Stage)
g3xn.exe --bass    start on the B1X FOUR
g3xn.exe --guitar  start on the G3Xn
g3xn.exe --sim     try it with no pedal plugged in
```

Level match, the notifications and the Console look are in 0.4.0 and later. The 0.3.1 zip has none of them. Push to talk is not in the zip. For push to talk, run the app from source with the `voice` extra.

### Run it from source

You need Python 3.10 or newer and Node.js.

```bash
git clone https://github.com/cwoodard1121/zoom-g3xn-agent-skill
cd zoom-g3xn-agent-skill
python -m venv .venv                              # the desktop app looks for the daemon here
source .venv/Scripts/activate                     # Windows Git Bash (macOS, Linux: .venv/bin/activate)
pip install -e ".[app,mcp,levelmatch]"            # add voice for push to talk
cd app && npm install && npm run build && cd ..   # once, and after you pull UI changes
g3xn-app                                          # the app in its own window
g3xn-app --sim                                    # try it with no pedal plugged in
```

The desktop app with Electron also turns the phone remote on, and shows the notifications:

```bash
cd desktop && npm install
npm start                # run it from here (npm run sim: no pedal)
npm run build            # desktop/out/g3xn-win32-x64/g3xn.exe, on this repo's daemon
npm run release          # the release zip, with the daemon frozen inside
```

The desktop app starts the daemon from this repo's `.venv`, so install g3xn there first. It uses a daemon that runs already, if there is one. It stops the daemon it started when you close the window. `npm run release` needs the repo's `.venv` with the `app`, `mcp` and `levelmatch` extras and PyInstaller in it. It writes `desktop/out/release/g3xn-<version>-windows-x64.zip`.

### The daemon

Behind the window is `g3xn-daemon`. This one process holds the pedal, so the app, Claude and the command line share it. While the daemon runs, the Claude plugin sends its tool calls through it. You see Claude's changes happen in the app. The daemon's API is at `http://127.0.0.1:8370/docs`.

## Level match

Level match makes every patch as loud as your reference patch, so the set stays even. The reference is the patch on pedal slot 1. The app records your dry guitar once per song. This recording is the DI. The app then plays the DI through each version of a patch and records what comes back. It measures loudness, peak, squash and EQ against the reference. Claude proposes one or two knob changes per version. You approve a version, and the app saves it to a slot.

### The loop

A cable takes the computer's audio output into the pedal input. The pedal output goes into a recorder input on the computer, such as a USB audio interface. Open the Aux in page on Levels. Pick both sound devices under **Output** and **Input**.

### The two rigs

The **One cable** and **Two channels** switch is on the Aux in page too. **One cable** uses one pedal input for both jobs. The guitar goes in to record a DI. The aux cable from the computer goes in to play it back. Each Levels page has one cable button under its heading. After you move the cable, press **Guitar in** on the Guitar in page, or **Aux in** on the Aux in page. **Two channels** puts the guitar in a Hi-Z mixer channel. The aux cable stays in the pedal input, so nothing moves. Set its playback level once: press **Hi-Z gain** with the aux in the Hi-Z channel, or calibrate with **Gain**.

### The steps

Levels has two pages. Guitar in records the DIs. Aux in plays them through the pedal and measures.

1. Build the queue. Pick a backup and a gig, then press **Build the queue**. The queue starts with the reference, then the songs of the gig in set order, then your other patches.
2. On the Aux in page, probe the loop. With the aux in, press **Probe**. **Test tone** plays a 440 Hz tone through the pedal and says which half of the loop is broken. On the Two channels rig, turn the guitar volume to 0 while the pedal plays.
3. On the Guitar in page, record a DI. With the guitar in, set the guitar volume to 9 and press **Record DI**.
4. On the Aux in page, calibrate. With the aux in, press **Calibrate**. It plays the DI through the loop and solves the playback gain. After that, calibrate with **Offset** when the monitor level changes.
5. On the Aux in page, measure. **Play through** plays the DI through a version and shows the numbers against the reference.
6. On the Aux in page, match. Claude proposes new versions in the chat. Press **Approve**, then **Save to slot**. A slot that holds a patch needs **Save over**, and the old patch goes to a file.

### Record all

Record all records a DI for every song in one go, with the guitar in. Press **Record all songs** on the Guitar in page of Levels. The Record all page lists the songs that have no DI yet. Tick the box below the list to also record the songs that have a DI already. Set the take length (30 s at first) and the lead-in (6 s at first), then press the **Start** button.

For each song, the lead-in counts down first. The take starts at your first note and runs for the take length. Then the next song comes up. **Skip this song** ends a song early and keeps nothing. **Start this song again** records the song again. During a lead-in, the same button records the song before. **Stop** keeps the songs already done and drops the take in progress. A take that peaks over −1 dBFS is too hot, and the page says so. After a run, **Record again** records one song again.

The session lives in `~/.g3xn/levelmatch`, and in `~/.g3xn/b1xfour/levelmatch` on the bass. It holds the DIs, the takes, every version and the plots. From source, install level match with the `levelmatch` extra:

```bash
pip install -e ".[app,levelmatch]"
```

## Use it with Claude

You need [uv](https://docs.astral.sh/uv/). It installs Python and the dependencies for you. Plug the pedal in and close ToneLib or Guitar Lab first.

### Claude Code

```text
/plugin marketplace add cwoodard1121/zoom-g3xn-agent-skill
/plugin install g3xn@g3xn
```

Restart Claude Code, then try these:

```text
What's on my pedal?
Audition a Texas blues tone, I'm on the neck pickup of a Strat into headphones.
Too fizzy.  /  More gain for the solo.  /  Turn the reverb down.
Save it to slot 123.
Back up the pedal.  /  Tune.  /  Load my Friday setlist starting at slot 100.
Turn every reverb in the Friday set down 10%.
Did I change anything on the pedal during the show? Put it back.
I'm on the bass now.
```

Claude asks before it replaces a slot that is not Empty. Everything you hear while you design happens on the scratch slot (150 on the G3Xn, 50 on the B1X FOUR). Your patches stay as they are until you say save. With web search or Claude in Chrome, Claude researches a rig before it builds the tone. Ask "what did Knopfler use on Sultans?" While the app runs, Claude also drives level match.

### Claude Desktop and other MCP clients

Clone the repo. Then add the server to `claude_desktop_config.json` (Settings, Developer, Edit config):

```json
{
  "mcpServers": {
    "g3xn": {
      "command": "uv",
      "args": ["run", "--quiet", "--directory", "C:/path/to/zoom-g3xn-agent-skill", "--extra", "mcp", "g3xn-mcp"]
    }
  }
}
```

The agent's playbook is [`skills/zoom-g3xn/SKILL.md`](skills/zoom-g3xn/SKILL.md). It says how to research a tone, how to turn "too muddy" into knob moves, and how to stay safe. Other agents can read it and drive the `g3xn --json` command line instead of MCP.

## What it can do

| | |
|---|---|
| Read and write patches | Every slot, byte-exact. Every factory and user patch round-trips unchanged |
| Build patches offline | By effect and knob name, with the pedal's own defaults, range checks, chain-length and DSP limits |
| Audition instantly | Loads any patch onto the scratch slot in about 0.1 s. Knob, on/off, volume and name changes go live in under 0.1 s |
| See what the pedal shows | Reads the screen text, so you get the numbers and names on the pedal. FD TWNR's knobs read 10 higher on screen than in the file. Rhythm shows pattern names like `GUIDE` |
| Tuner | Turns it on and streams the note and the meter |
| Effect catalog | Name, group, description, DSP cost, chain positions, and the range, default and meaning of every knob |
| Backups | Every slot to `.zptc` files in one command |
| Gigs | A setlist file goes onto consecutive slots. A plan shows what gets replaced, and a backup runs first |
| ToneLib import | Reads `.zg3xn` exports directly |
| Bass pedal | The B1X FOUR: 50 slots, 5 effects per patch, live edits and screen text. `g3xn mode b1xfour` or the app's **Bass** button switches to it |

## Install (library and command line)

```bash
git clone https://github.com/cwoodard1121/zoom-g3xn-agent-skill
cd zoom-g3xn-agent-skill
pip install -e .
```

Plug the pedal in over USB and close ToneLib or Guitar Lab. Windows lets only one program use a MIDI port at a time.

## Command line

```text
g3xn mode [g3xn|b1xfour]           show or switch the pedal
g3xn info                          pedal, firmware, current patch
g3xn list                          every slot's name
g3xn show 121                      a slot's chain and knobs
g3xn select 121                    switch the pedal to a slot
g3xn effects drive                 search the catalog (--group AMP|DRIVE|DELAY|...)
g3xn effect "MS 1959"              one effect's knobs, ranges, defaults

g3xn audition tone.json            hear a patch now (also .zptc files or a slot number)
g3xn set "FD TWNR" Gain 45         change a knob live
g3xn on|off "TS Drive"             toggle an effect live
g3xn volume 95                     patch level live
g3xn save 123                      store what you're hearing into slot 123

g3xn write tone.json 123           write a file straight into a slot
g3xn export 121 free_bird.json     save a slot as JSON or .zptc
g3xn build tone.json tone.zptc     validate / convert offline
g3xn backup                        copy every slot into backups/<timestamp>/
g3xn gig plan|load gig.json        show or load a setlist onto the pedal
g3xn gig export 100 112 gig.json   save a run of slots as a setlist
g3xn tuner 30                      live tuner for 30 s
```

Add `--json` to any command for output that a program can read.

## Python

```python
from g3xn import Pedal, Patch, catalog

catalog().get("FD TWNR").params          # [<Param Bass 0..90 default 38>, ...]

tone = Patch.blank("CRUNCH")
tone.add("TS Drive", Gain=30, Tone=55)
tone.add("MS 1959", Treble=55, Input1=70)
tone.add("HD Hall", Mix=20)
tone.volume = 95

with Pedal() as pedal:
    pedal.audition(tone)                 # hear it
    tone.effect("MS 1959")["PRSNC"] = 30
    pedal.push(tone)                     # sends only what changed
    pedal.save_scratch(123)              # keep it
```

| `Patch` | |
|---|---|
| `Patch.blank(name)` / `Patch.load(path)` / `Patch.from_dict(spec)` | create |
| `.add(effect, at=None, enabled=True, **knobs)` | insert an effect (knob names ignore case and punctuation) |
| `.remove(key)` `.move(key, to)` `.replace(key, effect)` | edit the chain (`key` = name or 1-based number) |
| `.effect(key)["Gain"] = 45` / `.effect(key).enabled = False` | knobs and on/off |
| `.volume` `.name` `.chain` `.dsp_percent` `.problems()` | settings and checks |
| `.encode()` / `.save(path)` / `.to_dict()` | serialise |

| `Pedal` | |
|---|---|
| `current()` `select(n)` `identity()` | where the pedal is |
| `read(n)` `write(n, patch)` `backup(folder)` | stored slots |
| `audition(patch)` `push(patch)` `save_scratch(n)` | hear and keep |
| `set_knob` `set_enabled` `set_effect` `set_volume` `set_name` `set_tempo` | live edits (scratch only) |
| `edit_buffer()` `display()` `screen(pos)` | what's loaded, and what the screens show |
| `tuner(on)` `tuner_readings(seconds)` | tuner |
| `list_files()` `read_file(name)` | the pedal's effect files |

## Tone files

A patch is a short JSON file. People and agents write it easily:

```json
{
 "name": "TEXAS BLUE",
 "volume": 90,
 "chain": [
  {"effect": "TS Drive", "on": true, "knobs": {"Gain": 35, "Tone": 60}},
  {"effect": "FD TWNR", "knobs": {"Treble": 55, "Gain": 40}},
  {"effect": "Spring", "knobs": {"Mix": 25}}
 ]
}
```

Effects run in signal order. Knobs you leave out get the pedal's defaults. A `.zptc` file (the pedal's raw format) works anywhere a `.json` file does.

## Safety

These pedals usually run with autosave on. Autosave writes any live edit into the selected slot. So g3xn does every live edit on a scratch slot, and refuses live edits anywhere else. The scratch slot is 150 on the G3Xn and 50 on the B1X FOUR. Change it with `--scratch N` or `Pedal(scratch=N)`. g3xn only claims a scratch slot that is Empty. It refuses to write the slot the pedal sits on, because the pedal's edit buffer overwrites that slot. It reads every write back and checks it byte for byte.

Run `g3xn backup` before big changes anyway.

## How it works

The G3n and G3Xn speak Zoom's SysEx dialect (`F0 52 00 6E ... F7`). [`g3xn/protocol.py`](g3xn/protocol.py) documents every message this project uses. Each one was tested on hardware, with the tuner, live edits, screen text and the patch-select quirks. [`g3xn/models.py`](g3xn/models.py) holds what differs on the B1X FOUR.

The effect catalog ([`g3xn/data/effects.json`](g3xn/data/effects.json)) comes from the pedal itself:

1. [`tools/pull_from_pedal.py`](tools/pull_from_pedal.py) downloads every `.ZD2` effect file from the pedal's storage. It backs up all slots, then loads each effect once on the scratch slot to record what the pedal stores.
2. [`tools/build_catalog.py`](tools/build_catalog.py) reads names and descriptions from each `.ZD2`. It reads knob ranges and defaults from the effect's DSP binary (a TI C6x ELF). It checks chain positions against real patches.

Notes on the patch format are at the top of [`g3xn/patch.py`](g3xn/patch.py).

## Roadmap

Done: the Claude plugin, the desktop app, the phone remote, the B1X FOUR, gigs on GitHub and level match.

Next: a page for MIDI footswitches. The daemon has the footswitch part already. The plan is in [`docs/APP_PLAN.md`](docs/APP_PLAN.md).

## Credits

Built on reverse-engineering work by [mungewell/zoom-zt2](https://github.com/mungewell/zoom-zt2) (PTCF and ZD2 formats, file transfer protocol) and [shooking](https://github.com/shooking/ZoomPedalFun) (looper and rhythm IDs). MIT licensed.
