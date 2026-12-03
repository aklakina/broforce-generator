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
  have to be reachable that way, or the layout is thrown away.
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
tools/                           ildump.py (read-only .NET metadata reader), dump_enums.py
```
