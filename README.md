# brogen

A procedural campaign generator for [Broforce](https://store.steampowered.com/app/274190/Broforce/).
Run it before you start the game and it drops a fresh campaign into the game's `Levels` folder,
where it shows up in the Custom Campaigns menu like any other custom campaign. The game itself is
not modified.

Pure Python 3.9+, standard library only.

## Use

```
python -m brogen
```

That writes one five-level campaign with a random seed and prints its name:

```
Operation Sleepless Sunrise  (seed 2026, difficulty 3)
  1. Hell           54x125  80 enemies, 10 traps, 3 cages, 4 flags  Last Circle
  2. Forest         77x100  95 enemies, 15 traps, 2 cages, 4 flags  Wolf Ridge
  3. Jungle         47x128  69 enemies,  9 traps, 2 cages, 3 flags  Hidden Bunker: Heavy Weapons
  ...
  -> C:\Program Files (x86)\Steam\steamapps\common\Broforce\Levels\Operation Sleepless Sunrise.bfg
```

In the game: **Custom Campaigns**, then pick it from the local list (under PUBLISHED).

On Windows you can also double-click `generate.bat`.

### Options

| Option | Meaning |
|---|---|
| `-n`, `--levels N` | levels per campaign (default 5) |
| `-d`, `--difficulty D` | 1 gentle .. 5 brutal; it rises by 1.5 through the campaign (default 3) |
| `-t`, `--theme NAME` | one theme for every level: Jungle, Forest, City, Desert, BurningJungle, Hell, America |
| `--shape NAME` | one level shape for every level: `ascent`, `descent`, `sprawl` or `overland` (default: a mix of the first three) |
| `-l`, `--length` | `short`, `medium` (default) or `long` levels |
| `-s`, `--seed S` | the same seed and options always give the same campaign, so you can share seeds |
| `-c`, `--count K` | generate K campaigns in one go |
| `--name TEXT` | campaign name (default: generated from the seed) |
| `--preview DIR` | also write a PNG map of every level; trap trigger zones are outlined in yellow |
| `--format bfc` | write the unpublished form instead (see below) |
| `-o`, `--out DIR` | output folder, if the game is not found automatically |

Other commands:

```
python -m brogen list              # campaigns this tool generated
python -m brogen clean             # delete them (nothing else in Levels is touched)
python -m brogen inspect FILE      # summarize any .bfg/.bfc campaign; --preview DIR renders its levels
```

The game folder is found through the Steam library list. Set `BROFORCE_DIR` to the game folder (or
`BROFORCE_LEVELS` to the Levels folder) to override.

## What it generates

### Level shapes

A campaign mixes three shapes and never uses the same one twice running:

* **ascent** - an enclosed climb, much taller than it is wide (about 45-75 wide and 110-145 tall
  at medium length, up to 185 tall at `--length long`). You start in a chamber at the foot and work
  up through caves, halls and shafts to a summit under open sky.
* **descent** - the same kind of mountain taken from the top: down through it to a valley floor.
* **sprawl** - a wide complex of buildings, from two storeys to tower blocks, joined by bridges,
  cellars and rooftops (about 210-250 wide and 85-115 tall at medium length). The route keeps
  changing height, with at least one crossing high above the street, and ends on a roof or in a
  plaza.

A fourth shape, **overland**, is the flat open country with bunkers, towers and chasms. It is the
gentlest and the least vertical, so it only comes up when asked for with `--shape overland`.

The route is planned first, on a coarse grid of rooms, caves, yards and solid ground, and the level
is built around it. Rooms off the route hold loot, prisoners and more garrison. How you get from one
room to the next varies: doors and arches, ladders on the walls, bare shafts to wall-climb, atriums
with alternating ledges, stepping platforms, ziplines between roofs.

### Traps

Part of the route is rigged, more of it as difficulty rises (on average about ten trap sites per
level at difficulty 3, around fifteen at 5). All of it is built from the game's own level-editor
triggers and hazards:

| Trap | What happens |
|---|---|
| spike pit | a stretch of floor gives way over a spiked pit; often it is planked over, which is the tell |
| deadfall | a shelf of explosive barrels under the ceiling drops as you pass under it |
| rockfall | boulders wedged under a cave roof come down |
| chase | charges go off one after another along a room, starting behind you |
| ambush / paradrop | paratroopers drop into the room or onto the yard you just walked into |
| propane rocket | a propane tank at the far wall is lit when you enter and comes down the floor a second later |
| rocket battery | a wall of guns covers the way in |
| saw blade | a blade across the walkway; shot loose it rolls away, or on hard levels back at you |
| fire jets | (Desert) oil fire for one second in every five |
| mines, tentacle spikes | marked minefields; spikes that lance out of cave floors |
| powder store | explosive crates, barrels and propane where the fighting will be |
| shelling | artillery walks along an open stretch |
| alarm post | scouts and an alarm tower that keeps calling paratroopers until it is brought down |
| falling bridge | a span unravels outwards from the middle once you reach it, or drops all at once |

Checkpoints, cages, the start and the boss are kept clear of anything rigged, and nothing a trap
leaves behind is indestructible, so a sprung trap never blocks the route for good.

### Variety and difficulty

Half of the levels get a mutator that changes how they play: Dog Pack, Kamikaze Rush, Shield Wall,
Heavy Weapons, Armoured Column, Powder Keg, Minefield, Horde, Elite Guard, Air Raid, Ninja Ambush,
Infestation.

Difficulty controls how many enemies there are, which kinds appear (tougher types unlock as it
rises), how much of the route is rigged, how fast the traps are and how many prisoners there are to
rescue. From 5.2 up a level also switches on the game's hard mode, where enemies react much faster;
with the default `-d 3` the last level of a campaign reaches 4.5, with `-d 4` it reaches 5.5.

## The director (experimental)

A language model running on your own machine can plan campaigns and invent new traps and room
layouts. It is optional: without it the generator works exactly as described above.

The model never writes blocks or code. It writes a small JSON description ("barrels on a shelf
over the span; the shelf collapses, nearest end first, 0.3 s after someone walks under it"), the
tool builds that into test rooms, plays the trap forward, and keeps the piece only if it holds up.

```
python -m brogen invent trap -n 5            # ask for five new traps; the ones that pass go into library/
python -m brogen invent layout --brief "something to climb"
python -m brogen library                     # what is in the library; --show NAME for one piece and its report
python -m brogen generate --library          # generate with the invented pieces mixed in
python -m brogen generate --director "a long way down into hell"   # the model also plans the campaign
python -m brogen rate NAME up                # after playing: up = more of it, down = less, three downs retire it
```

**The model.** Any server that speaks the OpenAI chat API on your machine will do. It was built for
`gpt-oss-20b` (MXFP4, about 12 GB, fits a 16 GB card) under llama.cpp:

```
llama-server -m gpt-oss-20b-MXFP4.gguf --alias gpt-oss-20b -c 16384
```

The tool looks for it at `http://127.0.0.1:9931`, llama-server's default port. Point it at another
address with `--url` or `BROGEN_LLM_URL`, and name a model with `--model`
or `BROGEN_LLM_MODEL` (default: whatever the server has loaded). The server must have a model
loaded; one started with no model lists none and every request fails.

**The language** (`brogen/director/language.py`). A description never uses coordinates. Columns
are named relative to the room or to a *span* the generator places (`span.start`, `room.far-1`,
`room.50%`), always in the direction the players walk; rows relative to the floor and ceiling
(`stand`, `floor-4`, `top-1`). It can build blocks (wall, slab, planks, ladder, crate, sandbag,
barrel, propane), spiked pits, saws and mines, and wire one trigger to timed actions: collapse,
explode, burn, make a block appear, bring in enemies. The server is given the language as
a JSON schema, so the model's answer is always well-formed. `brogen/director/pieces/` holds nine
examples; they are the generator's own traps and layouts written in the language.

**The gates** (`brogen/director/gates.py`). A piece is built in eight test rooms (room and cave,
several sizes, entered from either side, with and without a way out at the far end) and must be:

| Gate | Meaning |
|---|---|
| buildable | it fits several rooms and never contradicts itself |
| walkable | the room can be crossed before the trap goes off, and again afterwards |
| has teeth | a player who just runs in, or stops where it went off, is hurt, stopped or ambushed |
| fair | a player can live through it: on reflexes, or by knowing it is there if something visible gives it away |
| new | it is not a near copy of a piece already in the library |

A refused piece goes back to the model with the reasons, a text picture of the room and a timeline
of what happened, for up to four tries. When a piece is placed in a real level it is judged again
in that room, with its furniture and neighbours, and left out where it would be unfair there.

**How it does in practice.** With `gpt-oss-20b` at the default low effort a try takes a few seconds
on a 16 GB card. In the first sessions 21 of 27 requested pieces passed within five tries, most on
the first or second. At medium effort the model often spent its whole answer thinking and returned
nothing. Left to itself it reaches for barrels, propane and pits; a `--brief` ("no barrels this
time: saws, mines, crates") widens that. One piece appears at most twice (traps) or three times
(layouts) in a level.

**What the judging rests on.** `sim.py` plays a trigger's actions forward and `survive.py` searches,
one time step at a time, for a way a player could live. Both use numbers read from the game's code
(run speed, fall speed, blast radius) and assumptions where the code was not conclusive, each
marked in `sim.py`: which blocks a blast breaks, how long a fuse burns, that only barrels and tanks
fall. Players in the model do not shoot, so a trap that is only beaten by shooting it first is
refused. Enemies are counted, not played. None of it has been checked against the running game.

## How it stays compatible with the game

The file format, the placement rules and the way every trap works were read from the installed
game's own code and prefab data, and checked against community campaigns:

* **Container.** A campaign file is an XML header followed by the LZF-compressed XML of the
  campaign. The published form (`.bfg`) additionally DES-encrypts the body with a key taken from a
  checksum in the header. `tests/test_codec.py` verifies the codec against real published files when
  `BROFORCE_LEVELS` points at a folder of them.
* **XML.** The writer reproduces the game's serializer byte for byte (element order, number format,
  line endings), including the trigger and action elements the traps use
  (`tests/test_triggers.py` compares against triggers from real campaigns).
* **Names.** Terrain, doodad and setting names are generated from the game's assembly into
  `brogen/_enums.py`, and every level is validated against them before it is written. After a game
  update, regenerate with
  `python tools/dump_enums.py "<Broforce>/Broforce_beta_Data/Managed/Assembly-CSharp.dll"`.
* **Rules.** Every level is checked before it is written (`brogen/gen/rules.py`), and a layout that
  fails is rebuilt from the next sub-seed: the start the game will pick (it scans the first column
  for it), exactly one boss with the final flag beside it on solid ground under open sky (that pair
  is what calls the extraction helicopter), nothing indestructible on the map, every unit inside
  the map, each block type in the right layer.
* **Walkable.** The last check walks the level (`brogen/gen/reach.py`): a flood fill from the start
  with the game's movement numbers (three cells of jump, four across a gap, climbing any sheer face
  or ladder, stopped by overhangs, ducking through one-cell gaps, shooting a single block out of
  the way but never digging further). Every checkpoint, the final flag and at least one prisoner
  have to be reachable that way, or the layout is thrown away. A saw blade's reach is closed until
  somewhere level with it and in clear line of it can be reached (bros shoot sideways, and a blade
  shot loose rolls away), so a blade nobody can get level with blocks the way.
* **Traps.** `tests/test_triggers.py` holds the trap invariants: trigger zones on floor that can be
  walked, spikes only at the bottom of real drops, rigged bridges that are real spans, nothing
  blowing up or giving way next to the start, a checkpoint or the boss.

What none of this can tell is how a level *feels*. The generator cannot play the game, so pacing
and trap timing are set from the game's numbers, not from playtesting, and the walk check knows
nothing about enemies or about traps that have already gone off. If something is too mean or too
tame, the knobs are the `share` lines in `brogen/gen/traps.py` and the delays in each trap.

### `.bfg` or `.bfc`

Both forms appear in the Custom Campaigns list and play the same. The default is `.bfg` because of
what happens after the last level: for an unpublished `.bfc` the game plays the arcade ending and
resets the arcade "Continue" position in your save, while a `.bfg` ends on the custom campaign
victory screen and leaves the save alone. The scoreboard flags are off in both, so nothing is
submitted anywhere. Use `--format bfc` if you want to open a generated campaign in the in-game level
editor.

### Online co-op

The game sends other players a custom campaign by its Steam Workshop id, and a generated file has
none. Generated campaigns are for local play (couch co-op, or Steam Remote Play Together, which
streams the host's local game).

## Development

```
python -m unittest discover -s tests -t .
```

Layout:

```
brogen/
  lzf.py, des.py, container.py   file container: compression, encryption, header, checksum
  level.py, triggers.py          Level / Campaign model, triggers, the XML writer and reader
  files.py, paths.py             saving into the Levels folder, finding the game
  preview.py                     PNG map renderer
  cli.py                         command line
  gen/                           the generator
    builder.py                   grid toolkit
    lattice.py                   coarse grid of rooms, caves and yards; links between them
    vertical.py                  ascent and descent levels
    sprawl.py                    multi-storey complexes
    layout.py, structures.py     overland levels and their bunkers, towers, chasms, tunnels
    furnish.py, garrison.py      room interiors; flags, prisoners, enemies and loot along the route
    traps.py                     every trap, and where each may go
    rules.py, reach.py           the checks a level must pass before it is written; the walk check
    terrain.py, populate.py      surface, rock veins, caves; endings, cages, pickups, hazards
    decorate.py, themes.py       scenery and backdrops; per-theme blocks, enemies, mutators
    extras.py                    where pieces from outside the built-in set are offered to the passes
  director/                      the local-model director
    language.py                  the description language, its checks and its JSON schema
    interp.py                    description + room -> plan of blocks, doodads, trigger, actions
    sim.py, survive.py           what a trap does over time; whether a player can live through it
    gates.py                     test rooms and the gates a piece must pass
    library.py, pieces/          invented pieces on disk; the shipped examples
    llm.py, invent.py, plan.py   model client; the invention loop; campaign plans
    stage.py                     building library pieces into real levels
tools/                           ildump.py (read-only .NET metadata reader), dump_enums.py
```
