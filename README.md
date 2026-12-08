# Continuous Ages (Civilization VII mod)

One continuous game. Each civilization has its own age, set by two Breakthrough techs in one joined
tech tree; the joined civic tree has its own two Breakthroughs. The world still goes through the
base game's age transitions, but nothing resets: units,
techs, civics, cities, buildings, policies and gold are kept, so a strong civilization can keep its
lead and snowball.

> **Status: playable, in testing.** Full AI games pass through all three ages at all four game speeds
> in the automated tests. Human play through an age transition has had little testing so far. See
> [Known limits](docs/known-limits.md) and the [release records](docs/releases.md).

## Contents

- [What changes, in short](#what-changes-in-short)
- [Documentation](#documentation)
- [Install](#install)
- [Recommended settings](#recommended-settings)
- [Compatibility](#compatibility)
- [Development](#development)
- [License](#license)

## What changes, in short

- **Your own age.** Research the Exploration Breakthrough and the Modern Breakthrough to enter the
  next age, at your own pace. The world age still changes at the normal time.
- **Civics have their own Breakthroughs.** Research the civic Breakthrough of an age with culture to
  open that age's civics, even before your tech Breakthrough.
- **No reset at an age transition.** Cities stay cities, armies keep all their units, gold is
  not capped, old resources stay (with their effects), and earned policies stay. A unit that the game
  removes at the load comes back (see [Units](docs/mechanics.md#units)).
- **Content waits for your age.** Later-age techs, units, buildings, unique items and civ abilities
  need that age's Breakthrough tech, and later-age civics need the civic Breakthrough, even after the
  world has moved on.
- **World systems stay with the world age.** Crises, legacy paths, treasure fleets and victories start
  at the world transition, as in the base game. Religion too: missionaries are trained only in the
  Exploration world, with no Breakthrough needed. One exception: a civ that can cross the ocean can
  reach the Distant Lands (land, settle, meet their civs) before the world does.
- **Units upgrade across ages.** For example Phalanx to Swordsman, and Pikeman to Line Infantry.
- **A small banner** shows "Your age · World age". Move or hide it in Options, Interface, Continuous Ages.

## Documentation

| I want to | Start here |
| --- | --- |
| Play my first game | [Install](#install) and [choose settings](docs/settings.md#summary) |
| Understand a world transition | [What carries over](docs/mechanics.md#what-is-kept) and [examples of fast, slow and cultural civs](docs/civs-and-ages.md#examples) |
| Understand why the mod works this way | [Design goals and core concepts](docs/vision.md) |
| Check a behavior or continue a save | [Known limits and workarounds](docs/known-limits.md) and [updating a saved game](docs/saved-games.md) |
| Build the mod or investigate a report | [Developer quickstart](docs/development.md), [choose a test](docs/testing.md#test-layers) and [find a rule's proof](docs/reference/coverage.md) |
| Prepare or verify a release | [Release procedure](docs/releasing.md) and [game versions and results](docs/releases.md) |

## Install

### From Steam Workshop

[Subscribe to Continuous Ages](https://steamcommunity.com/sharedfiles/filedetails/?id=3827428455). Start the game, enable the mod in Additional Content, and begin in Antiquity. If you already play with the mod, check the [save notes](docs/saved-games.md) for your version.

### From a release zip

1. Download the zip from the [latest GitHub release](https://github.com/smithc/civ7-continuous-ages/releases/latest). Check that its game version matches your game (see the
   [compatibility table](docs/releases.md)).
2. Unzip the `continuous-ages` folder into
   `%LOCALAPPDATA%\Firaxis Games\Sid Meier's Civilization VII\Mods\`.
3. Start the game and enable **Continuous Ages** in the Additional Content (Mods) screen.
4. Start a new game in Antiquity.

### Build from your own game files

The generator builds the mod from your installed game files and DLC. After a game patch the build
can stop until the generator is updated. DLC content of the other ages is copied into each world
age, and each copy loads only with its DLC (see [DLC content](docs/reference/mechanics.md#content-locked-by-civ-age)).

1. Install Python 3.10 or later.
2. Build and install the mod:

   ```
   cd generator
   python build_mod.py --install
   ```

   If the game is not in the default Steam folder, add `--game-dir "<your game folder>"`.
3. Start the game and enable **Continuous Ages** in the Additional Content (Mods) screen.
4. Start a new game in Antiquity.

Build the mod again after each game patch or DLC (see
[Development](docs/development.md#after-a-game-patch-or-dlc)).

## Recommended settings

- **Age Transition Impact:** Continuity.
- **AI Civ selection, Age Transition:** Mirroring (default), or Current Civilization Persistence if
  you do not want AI civs to take a new civ before their Breakthrough.
- **Start age:** Antiquity.
- **Catch-up Research** (the mod's own option): Off for full snowballing, or +50% / +100% to make
  techs and civics of earlier ages faster to research after each world transition.

See [Settings](docs/settings.md) for details.

## Compatibility

- Tested with the base game and DLC civs, on Continents and Earth maps, in single player.
- The mod replaces the game's age transition script. Other mods that change that script will
  conflict.
- Multiplayer is not tested. In multiplayer the mod does not record the units at the age end, so
  some units that the game removes do not come back (see [Settings](docs/settings.md#other-settings)).

## Development

The mod is built by a generator and checked by automated AI games. See
[Development](docs/development.md) and [Releasing](docs/releasing.md).

## License

The code in this repository is under the [MIT License](LICENSE).

This is a fan-made mod. It is not made, endorsed or supported by Firaxis Games or 2K. Sid Meier's
Civilization VII is a trademark of Take-Two Interactive Software, Inc. The repository contains no
game files. The release zips contain data generated from the game's files, for use with the game.
