# Development: build, test, architecture

[Documentation home](../README.md#documentation)

## Contents

- [Where to start](#where-to-start)
- [Requirements](#requirements)
- [Repository layout](#repository-layout)
- [How the mod is built](#how-the-mod-is-built)
- [Build and install](#build-and-install)
- [Automated tests](#automated-tests)
- [Parallel games](#parallel-games)
- [After a game patch or DLC](#after-a-game-patch-or-dlc)

## Where to start

The generator reads the installed game and writes the mod under `build/`. To change the mod, change
the generator, not the files in `build/`.

| Task | Read first | Then |
| --- | --- | --- |
| Change a gameplay rule | [Mechanics](mechanics.md) and [implementation details](reference/mechanics.md) | `RULE_PROOFS` in `build_mod.py` names the proof of each numbered SQL rule. [Keeping the tests current](testing.md#keeping-the-tests-current) says how to show that a new check fails without its rule. Update the [coverage](reference/coverage.md) row in the same commit. |
| Investigate a report | [Known limits](known-limits.md) and [open investigations](reference/investigations.md) | Find the scenario in [Scenarios](reference/scenarios.md). The settings that `live.py all` uses are in `generator/scenarios/scenarios.json`. |
| Run test games | [Tools and test commands](reference/tools.md) and [Workers](reference/workers.md) | Read the run's `REPORT.md`; [Run evidence](reference/tools.md#run-evidence) says what a fresh checkout has. |
| Change save behavior or make a release | [Save compatibility](releasing.md#save-compatibility) and [Updating a saved game](saved-games.md) | Write what passed, failed, was run again or is still open in the [release record](releases.md) of the version. |

A test result is true for its game build, mod version and test settings. When a later run changes an
explanation, write the new one and say which explanation it replaces.

## Requirements

- Civilization VII installed (the generator reads the game's own data files).
- Python 3.10 or later. The build uses only the standard library.
- Windows for the automated tests, and the Steam client running and logged in (`run_autoplay.ps1`
  starts the game through Steam; a parallel game starts the game from its executable, and the game still
  needs the Steam client).
- For parallel games (the release set): a Windows setting for the Documents folder. It is outside the
  repo, so check it on each PC: `python gamepool.py check` (see [Parallel games](#parallel-games)).
- Optional, for crash dump analysis: `pip install -r generator/requirements-tools.txt`.

The default game folder is the Steam folder
`C:\Program Files (x86)\Steam\steamapps\common\Sid Meier's Civilization VII`. Use `--game-dir` if
your game is somewhere else.

## Repository layout

| Where | Use it for |
| --- | --- |
| [build_mod.py](../generator/build_mod.py) | Generate and validate each world's rules and package the mod. |
| [civ7data.py](../generator/civ7data.py) and [classification.py](../generator/classification.py) | Read the game database and decide which tables follow the civ or the world. |
| [build_test1.py](../generator/build_test1.py) | Match edits against the game's transition script. |
| [Checks](../generator/checks) and [scenarios](../generator/scenarios) | Observe state in the game and reproduce individual behaviors. |
| [Tools and test commands](reference/tools.md#files) | Every runner, UI script, build output and release asset. |

## How the mod is built

The mod is generated, not hand-written. For each world age (Antiquity, Exploration, Modern) the
generator:

1. Simulates the game database of that world age from the installed game files and DLC.
2. Copies the **content** of the other two ages into it (tables on the content list in
   `classification.py`), from the base game and from each DLC. **Systems** of other ages are not copied. A table on
   neither list is left out and reported as "unclassified", so a new game mechanic is never active in the wrong age.
   Each DLC group goes into its own action group, which loads only when the DLC is in use (`ModInUse`), with each
   other DLC that the group's own condition names (`dlc_gate`). A DLC condition of another form stops the build.
   Left out of the DLC copies: narrative-story game effects (`DLC_EXCLUDE_PATTERNS`) and files with no row left.
3. Writes the rules as SQL (`data/<AQ|EX|MO>/continuous-ages-rules.sql`): the joined trees, the
   Breakthrough techs, the gates on content, units kept, policies, civ abilities, legacy cards, and so
   on. Each rule has a comment in the generated file.
4. Writes game effects (`continuous-ages-effects.xml`): copies of game modifiers with a Breakthrough
   requirement added.
5. Validates each world's database: it loads the base game, the DLC and the mod in load order and
   reports load errors and new foreign-key violations.
6. Checks the DLC sets of players who own only some DLC (`check_dlc_sets`): no DLC, all DLC, each
   DLC alone with the DLC it depends on, and each pair of DLC that a DLC's `ModInUse` condition links
   (content that loads only when both are present, such as a leader's unlocks for a civ or a narrative
   story; 97 sets on game 1.5.1.41). For each set it loads the world's
   database with and without the mod and reports the load errors and foreign-key violations that the
   mod adds. The game loads only the DLC that the account owns, and a broken mod row stops the game at
   a load. Not every combination is checked: an error that needs one exact mix of DLC is not seen.
   Requirement rows are not in the offline database; `check_xrefs` covers them. Three more checks use
   the same sets: `check_dlc_scope` (each set loads exactly the DLC copy groups whose DLC are all in it, and
   only when the DLC's own groups load in their own age), `check_dlc_own_rows` (a DLC alone keeps every row that
   the mod copies for it; `check_dlc_sets` cannot see a missing row) and `check_node_depths` (no tree node has a
   lower max depth in a later world: the game resets such a node at the load). `--package` refuses a build with a
   problem in any of them. The test builds for games (`live.py install`, `iterate.py`) leave these four checks out
   (`--no-dlc-checks`, since 2026-12-16): they ran up to 16 processes at each new test build, next to the games of the
   other workers. The release build and the offline check (`verify.py`: `build_mod.py --checks`) still run them (97
   sets; 123 s for the offline check, against 69 s without them).

The mod's transition script (`scripts/age-transition-post-load.js`) is the game's own script with the
reset steps removed. Each edit must match the installed script exactly, so a game patch that changes
the script stops the build instead of producing a wrong copy.

## Build and install

```
cd generator
python build_mod.py --install          # the mod only
python build_mod.py --checks --install # with the test scripts
python build_mod.py --package          # a release zip in build/dist (see releasing.md)
```

Then enable "Continuous Ages" in the game's Additional Content (Mods) screen.

## Automated tests

From `generator/`, run the smoke test after building. It covers loading and Antiquity checks in about three minutes.

```powershell
python iterate.py --suite ContinuousAgesTransition.json --turns 80 --observe NONE --timeout 25
```

Choose a [test layer](testing.md#test-layers) for the behavior you changed. [Tools and test
commands](reference/tools.md) has every suite with its time, what a run checks, the UI test, and where
each run writes its report.

## Parallel games

Several test games can run at once, each in its own worker. Run `python gamepool.py check` in
`generator/` first: it needs a Windows setting for the Documents folder, outside the repo. Only one
live game runs at a time. [Workers](reference/workers.md) explains the setup, the limits and the
six-worker default.

## After a game patch or DLC

1. Run `python build_mod.py` and read the "unclassified tables" line of each world. Classify each new
   table in `classification.py` as content or system.
2. If the build stops on a transition script edit, the game changed its transition script: update
   the edit in `build_test1.py`. Diff the game's old and new script to see what else changed: rebuild the old
   script from the last release's copy (`scripts/age-transition-post-load.js` in its zip) by undoing the last
   release's `TRANSITION_EDITS` (`git show v<version>:generator/build_test1.py`, not the current list) in reverse order. Then add the same anchor change to `GAME_PATCHES` in `oldversion.py`, so that
   the save tests can still build the previous release (`saves:play`, `tools/savecompat.py`).
3. A game update turns off every mod once per user profile (`AppOptions.txt`, `[Modding]
   DisableModsOnStartupVersion`), and a test game then waits at the main menu. Since 2026-11-11 the run closes
   such a game at once and says `MOD NOT LOADED` (see `run_autoplay.ps1` in the file table). `gamepool.prepare()`
   enables each worker's own mods again and copies the highest version to every worker; when no profile has started
   the new version yet, the first game of a worker can still turn its mods off, and the next run of that worker
   loads them. A run without `--worker` uses your own profile: start the game once and turn the mod on in Add-ons.
4. Check the two assumptions that make the DLC sets of `check_dlc_sets` (step 6 of
   [How the mod is built](#how-the-mod-is-built)) enough. If either fails, a mix of three or more DLC can matter,
   and the sets must grow.
   - **Each DLC condition names at most one other DLC.** In every `DLC/*/modules/*.modinfo`, no `<Criteria>` has
     two or more `ModInUse` or `ModIsEnabled` conditions, and none with such a condition has `any="true"`. On game
     1.5.1.41: 308 conditions, 119 with one other DLC, none with more.
   - **No mod row ties together two DLC that are not a linked pair.** Each statement of the built
     `continuous-ages-rules.sql` and each modifier of `continuous-ages-effects.xml` names content of at most one
     DLC (or of one linked pair). A statement that filters on a list of several DLC (rule 2f's list of civ trees)
     is fine when each row that it makes comes from one DLC. On game 1.5.1.41 (the 0.8.0 build): 570 name one DLC;
     only rule 2f names several. The DLC copies (rule 2o) keep this by design: each copy group loads with its DLC and
     the DLC that its own condition names, and `check_dlc_scope` checks it.
   If the build stops in `dlc_gate`, a DLC group has a condition form that the copies do not handle yet (only the
   age conditions, `ModInUse`, and `any="true"` without `ModInUse` are handled): add the form to `dlc_gate`.
5. Run `python tools/worldaccount.py` (about 3 minutes). It lists what each world's own data deletes or changes of
   another world's content (rules 2q and 2r handle the two known forms) and fails when a deleted content type is
   still named. Read its part 2 against the last release: a new row there can be a new lock. The build itself stops
   with "content types that this world lacks but still names" for the case of part 1.
6. Compare the new build with the last release (the files of its zip) and read the changes, then run the three-age
   test and the release set.
