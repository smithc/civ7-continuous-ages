# Tools and test commands

[Documentation home](../../README.md#documentation)

[Test commands](#test-commands) · [What a run checks](#what-a-run-checks) · [UI test](#ui-test) · [Hangs and crashes in test games](#hangs-and-crashes-in-test-games) · [Run evidence](#run-evidence) · [Files](#files)

## Test commands

`iterate.py` builds the mod with the checks, installs it, plays an AI-only game through the game's
automation, and writes `build/iterations/<time>/REPORT.md` with the logs and a copy of the source.

| Purpose | Command (in `generator/`) | Time |
| --- | --- | --- |
| Smoke test: load, Antiquity checks, civs ahead of the world in techs and civics | `python iterate.py --suite ContinuousAgesTransition.json --turns 80 --observe NONE --timeout 25` (fast test 0.1: techs and main civics cost a tenth) | about 3 min |
| All three ages, end to end | `python iterate.py --suite ContinuousAgesTransition.json --no-fast-test --turns 700 --observe NONE --timeout 150 --expect-transitions 3` | about 16 min |
| Civs ahead of the world (seed 777, DLC civs) | `python iterate.py --suite ContinuousAgesTransitionSeed777.json --fast-test 0.4 --turns 700 --observe NONE --timeout 150` | about 15 min |
| Antiquity to Exploration from a save | `python iterate.py --suite ContinuousAgesFromSaveAQ135.json --no-fast-test --turns 20 --observe NONE --timeout 25` | about 4 min |
| A save of an earlier version (copied to `CA_COMPAT.Civ7Save`; see [Save compatibility](../releasing.md#save-compatibility)) | `python iterate.py --suite ContinuousAgesFromSaveCompat.json --no-fast-test --turns 20 --observe NONE --timeout 25` | about 5 min |
| Exploration to Modern from a save | `python iterate.py --suite ContinuousAgesFromSaveEX135.json --no-fast-test --turns 20 --observe NONE --timeout 25` | about 5 min |
| Age Transition Impact: Regroup | `--suite ContinuousAgesTransitionOriginal.json` | about 16 min |
| AI civs keep their civs (Persistence): Test of Time trees and legacy civs for every civ | `--suite ContinuousAgesTransitionPersist.json` or `ContinuousAgesTransitionSeed777Persist.json` | about 16 min |
| Game speeds | `--suite ContinuousAgesTransitionQuick.json`, `...Epic.json`, `...Marathon.json` (marathon: `--turns 1500 --timeout 240`) | 11 / 20 / 32 min |
| Catch-up Research at +100% or +50% (to the Exploration transition) | `python iterate.py --suite ContinuousAgesTransitionCatchUp.json --no-fast-test --turns 200 --observe NONE --timeout 60` (or `...CatchUp50.json`) | about 8 min |
| One human slot (autoplay plays it) | `--suite ContinuousAgesTransitionHuman.json --observe 0` | about 15 min |
| A live game from a save, in a new game process (rule 2l's tags) | `python live.py --worker 1 scenario scenarios/project_tags_load.js --suite ContinuousAgesLiveLoad.json` (loads `CA_TAGTEST_EX`, which `project_achievements.js` saves); `--set SaveName=<save>` loads another, for example `CA_UPD040_AQ` (`update_040.js`, a game of 0.4.0) | about 1 min |
| Earth map | `--suite ContinuousAgesEarth.json` | varies |
| Time-Tested civs from the start (Mughal, Norman, Mongolia, Qing, Inca, Ming): unique units and their base units (rule 2i) | `python iterate.py --suite ContinuousAgesTimeTested.json --fast-test 0.4 --turns 700 --observe NONE --timeout 150` | about 15 min |
| The default setup: random AI civs, which can come from any age (Time-Tested) | `python iterate.py --suite ContinuousAgesDefault.json --no-fast-test --turns 700 --observe NONE --timeout 150 --expect-transitions 3 --set MapSeed=1001 --set GameSeed=1001` (run several seeds) | about 16 min |
| The base game in the same setup (control) | add `--control` (the mod's logging and automation test only; most checks then fail) | as the suite |
| A negative control: a run without a rule, which must fail | add `--disable-rule 2i` (or `6b`, `6c`, `6d`, `meet`, `civic-gate`, `oldres`, `worldproj`, `achieve`, `religion`, `mastery`, `army`, `shadowplot`, `inventory`, `cmdpromo`, `dlccopy`, `worldsys`, `traitlock`, `worlddelete`, `aqsync`, `invconvert`, `promoretry`, `aircraft`, `squadronbase`, `squadronplot`, `futurenode`; see `DISABLE_RULES` in `build_mod.py`) | as the suite |
| Civic tree screen (not an autoplay) | `python ui_test.py --save CA_AQ135` (see [UI test](#ui-test)) | about 2 min |
| All scenario tests (not an autoplay; needs `build_mod.py --install --checks`) | `python live.py all` (see [Scenarios](scenarios.md#running-the-scenarios)); in parallel workers: `python live.py --worker K --mailbox all --part K/3` for K = 1, 2, 3 (the file channel, [Scenarios](scenarios.md#how-live-tests-work)) | about 1 to 2 min each; the list about 90 min in one worker, about 45 min in 3 |
| One scenario, or a live game to drive by hand | `python live.py scenario scenarios/meet_distant.js`, or `live.py start`, `wait`, `eval`, `quit`; `--manual` for a normal game without automation | about 1 min |
| One scenario on another build (a negative control) | `python live.py --worker 1 install --disable-rule oldres && python live.py --worker 1 scenario scenarios/old_resources.js --set StartAge=AGE_EXPLORATION` (`install` stops with exit 2 when it fails; the report's `- Build:` line names the build) | about 2 min |
| A probe: test modifiers that answer one engine question | `python build_mod.py --install --checks --probe disable_gate`, then a scenario | about 1 min |
| Several of these at once | the same `iterate.py` or `live.py` commands, each with its own `--worker N` (see [Workers](workers.md)) | as the longest |
| The release set: every suite above, all live scenarios, the save load test | `python regression.py run --workers 6` (`--list` shows the items) | see [Workers](workers.md) |

See [Testing](../testing.md) for which kind of test proves what, and for the coverage of the design goals.

The from-save suites load the saves `CA_AQ135` and `CA_EX135` from the game's `Saves/Single` folder.
They are not in the repository; make them from your own game (a save at turn 135 of Antiquity and of
Exploration).

`--observe 0` shows the game as player 0. Some engine queries from the UI answer only for the
observed player.

Other `iterate.py` options: `--set KEY=VALUE` sets a test parameter of the suite's first test (seeds,
civs, `MapScript={base-standard}maps/fractal.js`); `--expect-transitions N` fails a run with fewer world transitions.
`--dlc-off ID` (with `--worker N`; `live.py --worker N --dlc-off ID <command>`) turns one DLC (its ModId, for example
`gaul`) off in that worker's own `Mods.sqlite` for the game: a player who owns only some DLC. The real user's settings
never change; the run turns the DLC on again at its end, and the worker's next start does it in any case
(`gamepool.py dlc-list`, `dlc-off`, `dlc-restore`). The report header names the DLC that was off.
`iterate.py` and `live.py` put a value with braces, commas or spaces in escaped quotes in the suite
(`gamepool.suite_value`), and the suite must still be valid JSON (or the run stops). A live scenario with
`MapScript` fails when the game's map is another one. Before 3 Dec 2026 an unquoted map was ignored without an error,
and a value in plain quotes broke the suite (the game started at its main menu). A crash before turn 5 of the first
age (a known crash in the game's audio engine at start) is retried once, and the report says so.

## What a run checks

A run fails on:

- crashes, database errors or script errors;
- leaks: a civ that starts, buys or holds content (including units from a transition) of an age it
  has not entered, or has techs or civics of such an age. Up to 0.10.0 one hole was listed as a known limit: a
  legacy civ's unique item after the Antiquity Syncretism done again in a later world
  ([Legacy civ building](investigations.md#legacy-civ-building)); rule 5j now gates that node, and such a start is a
  LEAK FAIL;
- lost or duplicate military units by class at a transition. With the unit inventory (0.9.0) no known limit absorbs
  a unit off by class;
- the unit inventory (`INVENTORY FAIL`): a player with no age-end record (`INVREC`), a load that did not use a written
  record, or a unit that the inventory could not make. An empty record (no unit to record) is listed, not failed. A
  build with `--disable-rule inventory` (every load says "rule off") skips these checks and says so;
- commander promotions (`COMMANDER FAIL`): a restored unique commander with less than its recorded level or XP
  (`CMDRESTORE`);
- lost techs, civics, traditions, policies or buildings at a transition;
- a reset at the reload, before any civ plays (age end against the transition script's records): fewer
  cities (a city made a town), gold or influence lower by more than 1 (a cap), or fewer plots of a
  resource type that was on the map. The base game's Exploration step replaces some island resources with
  treasure resources (1 to 18 plots in 95 runs); the check allows that many fewer island plots, as the
  step's log line counts them;
- with `--expect-transitions N`: fewer than N world transitions (each age end counts, the Modern one too);
- a run with a human slot (`HumanPlayers` in the suite, or `--observe 0`) whose human player has no age-end record at an
  age end that the world reached (eliminated): `HUMAN SLOT FAIL: TEST NOT VALID`, as it did not test a human game;
- a legacy (`Player_Legacies.csv`) of a later age than the world it came in. The log has no age column, so
  the world comes from the turn, which restarts in each world; a legacy fails only when its world is certain;
- an active civ ability of a later-age civ before the civ's Breakthrough;
- a later-age civic that the game refuses although its prereqs and its gate are complete, at two
  checks in a row (`CIVICGATE` record; the original 0.2.1 bug), a later-age civic that the game allows
  before its gate, or a later-age civic tree shown before its gate (unique tree: tech Breakthrough;
  Test of Time tree: civic Breakthrough). A node counts as done from depth 1; masteries are not needed;
- the same for techs (`TECHGATE`): a later-age tech that the game refuses although its prereqs and its
  gate (the tech Breakthrough of its age) are complete, at two checks in a row, or one that it allows
  or researches before its gate. An Antiquity tech is the control: when the game refuses it, the
  answers of that check do not count. The tech being researched is not asked;
- Catch-up Research (`CATCHUP`): a node group whose median research speed against the base cost is
  outside 0.85 to 1.20 of the expected value. Expected: 2x (+100%) or 1.5x (+50%) for the techs and
  civics of earlier ages and the Breakthroughs into the world age, else 1x. The game shows the bonus
  in the cost, so the speed is (cost - progress) / (turns - 0.5) / yield times base cost / cost. The
  base cost is the node's cost in this run where no bonus applies, so a run from a save is not
  judged. A group needs 5 samples;
- the civ age banner (`[CA-CHECK][UI]` lines) showing another civ age or world age than the player's
  check, at two comparisons in a row. In autoplay the observer hides the banner, so it is compared
  with the first check after each load;
- a civ choice against the AI mode (for example an AI civ that switches with Persistence), a new civ
  of another age, or a missing record;
- a base unit started after the civ's gate by a civ whose unique unit replaces it (rule 2i, from the
  production log), or the engine still mapping the base unit to a locked unique unit (`REPLACE`);
- hidden culture or science that grows at 3 checks in a row past 3 turns of yield, when at the last of them at
  least half of the open nodes need 0 turns (or none is open) or the bank is over 10 turns of yield (`BANK`: a
  tree with no next node for the civ, as the civic tree of 0.2.1). A bank that grows while most open nodes still
  need turns (a chain of cheap nodes, paid one per turn) is listed without failing.

A production start of a later-age building that the settlement already had (bought or built earlier, in this or an
earlier world) is a repair when its Production Needed is at most 0.3 of the building's base cost (times the game
speed's cost factor): the game repairs a damaged building at a quarter of its cost. It is listed as
`REPAIR (information)` with both numbers, not as a leak; a start at a higher cost stays a leak.

Known engine limits are listed by name in the report (see [Known limits](../known-limits.md)).

## UI test

```
cd generator
python ui_test.py --save CA_AQ135   # any save in Saves/Single whose local player is human
```

`ui_test.py` builds and installs the mod with the checks and starts the game with the suite
`autoplay/ContinuousAgesUITest.json`: load the save, run the automation test `CAUITest`
(`checks/ca-ui-test.js`), quit. The test opens the civic tree, scrolls to each age border, and
points at the first civic after it. At each view it logs a `[CA-CHECK][UISHOT]` marker; `ui_test.py`
then takes a screenshot of the whole screen, so keep the game window in front. The report
(`build/uitest/<time>/REPORT.md`, with the screenshots and logs) fails on:

- a break in a line over more than one column: at each dummy card, the line into it and the line out
  of it must meet (measured from the drawn pieces' screen boxes);
- a civic on the path to the pointed civic that the hover highlight does not mark;
- a view that recorded no line pieces, or a hover check that recorded no civics (before, a test that
  found no cards passed);
- a script error in the test.

A run takes about 2 minutes.

## Hangs and crashes in test games

These come from the base game, not from the mod. The runners handle them.

- **Turn-start autosave hang.** About 6 in 280 test games stopped inside the base game's autosave at the
  start of a turn, also games without the mod (2026-10-31 to 2026-11-01). `Serializer.log` ends with
  `writing Game State to buffer` and `waiting for request of type SAVE`. An exact repeat with the same build
  and seed played on, so the mod's rules do not cause it. The test build's watchdog
  (`checks/ca-automation.js`) writes `[CA-CHECK][HANG] {"event":"detected",...}` in `UI.log` when a save is
  open for 20 seconds with no turn event, and `run_autoplay.ps1` closes the game. The report says
  `HANG FAIL`, and `regression.py` runs the item once more from the start. Without the record, the runner
  closes a game whose logs have not changed for 10 minutes (5 in a worker). `--set CAHangSimulate=<turn>`
  writes the record in a healthy game, to test the close. No runtime call releases the save. Do not
  continue from the last autosave: after a load the game picks some plots from other candidate lists
  (`RandCalls.csv`), so it is no longer the game of its seed.
- **Crashes at game start.** About 3 of 60 test games crashed in the first minutes, in the game's audio
  engine. A retry ran clean each time. `iterate.py` runs a game again once when it crashes before turn 5,
  and the report says so.
- **Crash reporter left after a game.** A crash reporter can stay after a game, also when the game did
  not crash (2026-11-01: after at least 4 of 7 games). Steam counts it as the game and starts no other.
  `live.py` closes it before the next launch. It also keeps the id of each game process that it starts,
  and closes that game after a crash.
- **U-AGEEND-MISSED.** In one game (iteration 20261031-214228) the transition ran, but the test's
  `GameAgeEnded` handler did not run, at a time when the UI was slow. The other 188 transitions of 153
  stored runs reached the handler. The report names it `KNOWN LIMIT (U-AGEEND-MISSED)` and still counts
  the transition.

## Run evidence

A run stamp (for example `20261204-011612-w6`) names one run on one build. The docs keep the result, its
conditions and the stamp. The raw output is in the ignored `build/` folder on the PC that ran the test, so
a fresh clone has the scenarios, checks and release records, but not the logs.

| Question | Read | Raw output, on the PC that ran it |
| --- | --- | --- |
| Did a whole AI game satisfy the rule? | [Coverage](coverage.md), [test commands](#test-commands) | `build/iterations/<stamp>/REPORT.md`, the logs and a copy of the source |
| Does a scripted action show it? | [Scenarios](scenarios.md), [negative controls](scenarios.md#negative-controls) | `build/scenarios/<stamp>/REPORT.md` or `build/scenarios/<stamp>-all.md` |
| Which build and tests made a release? | [Release records](../releases.md) | `build/regression/<stamp>.txt` and `build/regression/<stamp>/source` |

For a new result, write the mod and game versions, the command or manifest entry, the run stamp, the
expected and the observed state, the control's result, and what is still open. A rerun gives a new
result: write it and its stamp next to the first one.

## Files

Paths are from the repository root.

| File | Use |
| --- | --- |
| `generator/build_mod.py` | Builds the mod for the three world ages from the installed game files (`build/continuous-ages`); `--install` copies it to the game's Mods folder. The build report goes to `build/continuous-ages-build-report.md`, outside the mod folder, so that it is not uploaded with the mod. A test build (`--checks`) is kept in `build/build-cache` under a key of its inputs (`generator/*.py`, `ui/`, `checks/`, the options and the game version); the same build again is a copy of seconds (`CIV7_BUILD_CACHE=0` builds again). Release builds (`--package`) never use the cache. |
| `generator/build_test1.py` | The edits to the game's age transition script (`TRANSITION_EDITS`) and shared build helpers. |
| `generator/civ7data.py` | Reads the game's modules and simulates the game database of each world age. |
| `generator/classification.py` | Which game tables are content (loaded in every world, locked per civ) and which are systems (stay with their world age). |
| `generator/ui/ca-civ-age.js` | The civ age banner and its position option (Options > Interface, kept in the UI's local storage); logs each civ's age and civ choice at each age end. |
| `generator/ui/ca-tree-layout.js` | Tree screen columns from the prereqs inside each tree (in the early tech-gated civic design, a cross-tree prerequisite caused empty columns; the [current civic gates](../mechanics.md#civics) use civic Breakthroughs). It also repairs lines over more than one column: the game's `tree-grid.js` links them wrongly when a node has two of them, and its `tree-line.js` draws the last piece at the wrong height when the line's last dummy is a little below the target card (stray lines). The hover highlight skips the tech nodes in the path to a later-age civic (the game's code stops at the first one). |
| `generator/checks/` | In-game check scripts and the autoplay test (built in only with `--checks`). |
| `generator/iterate.py` | Build, install, autoplay and analysis in one step. `--worker N` runs it as a parallel game worker (see [Workers](workers.md)). |
| `generator/gamepool.py` | Parallel game workers: one folder per worker (`build/workers/w<N>/`) with its own user folders, the worker's environment, the game started from its executable, the worker's game process, and the check and setup of the Documents setting that parallel games need (`check`, `setup-documents`, `restore-documents`), and one DLC off in one worker (`dlc-off`, `dlc-restore`). It knows the game, not the mod. |
| `generator/oldversion.py` | Builds the previous release on a newer game version: it applies the anchor changes of a game patch (`GAME_PATCHES`) to the release's git worktree, for `saves:play` and `tools/savecompat.py`. |
| `generator/regression.py` | The release regression set (every suite, the live scenarios, the save load test) on N workers at once: `--list`, `run`, `status`, `rerun`, `stop`. The live scenarios are three items, `live1` to `live3` (`live.py --mailbox all --part K/3`, at once; `--only live` names all three). Results in `build/regression/<stamp>.txt`. The items run from a copy of `generator/` made at the start (`build/regression/<stamp>/source`), so edits during a set do not change it. `--stop-on-fail` stops the set at the first item that does not pass (during a fix, not for the release proof). |
| `generator/live.py` | Live tests: starts a game for a script, runs JavaScript in the game through the UI debugger (port 9444), runs scenario files and writes `build/scenarios/<time>/REPORT.md` (see [Scenarios](scenarios.md)). Before a launch it closes a crash reporter left by an earlier game. `live.py --worker N <command>` runs in a parallel game worker; on the port only one live game at a time. `--mailbox` (with `--worker N`) uses the file channel instead of the port, so several live games run at once; `all --part K/N` runs part K of N of the list. |
| `generator/scenarios/` | Scenario tests for `live.py` (`scenarios.json` lists them) and probe scenarios. |
| `generator/ui_test.py` | UI test in the game: loads a save, runs `checks/ca-ui-test.js`, takes screenshots and checks the civic tree lines and hover highlight (see [UI test](#ui-test)). |
| `generator/run_autoplay.ps1` | Starts the game with an autoplay suite and waits for it to end. It closes the game when the hang watchdog writes its record or the logs stop (see [Hangs and crashes](#hangs-and-crashes-in-test-games)). It also closes the game at once when the game turned the mod off (after a game update, see [After a game patch or DLC](../development.md#after-a-game-patch-or-dlc)): `UI.log` has `Cannot determine local path - fs://game/continuous-ages/...` and no `[CA-CHECK]` record of this run. It then exits with code 5, and `iterate.py` writes a short report `MOD NOT LOADED` with the fix and exits with code 2 (not a hang: `regression.py` does not run the item again; `live.py` stops its wait for the game in the same way, and a scenario then closes its game and says `MOD NOT LOADED`). Before this check (added 2026-11-11), such runs waited for the stall check and said `HANG FAIL` (20261110-113403-w1 and 113404-w2). It compares times in UTC, so a run goes on when daylight saving time ends. In a worker (`CIV7_WORKER` set by `iterate.py --worker N`) it starts the game from its executable, follows only that process, closes only that game's crash reporter, reads only that game's dumps, and closes the game after the time limit (`-TimeoutMinutes`), so the worker is free for the next item. |
| `generator/autoplay/` | Autoplay suites. |
| `generator/tools/crashstack.py` | Names the game frames of a crash dump's stack. |
| `generator/tools/worldaccount.py` | Lists what each world's own data deletes or changes of another world's content in a mod build (the trait lock of rule 2q, the deleted types of rule 2r, world baselines); exit code 1 when a deleted content type is still named. Run it after a game patch or DLC ([After a game patch or DLC](../development.md#after-a-game-patch-or-dlc)). |
| `generator/tools/screenshot.py` | Screenshot of the primary screen as PNG (standard library only). |
| `docs/` | The documentation. |
| `workshop/preview.jpg` | The Steam Workshop preview image (not part of the mod). |
| `workshop/description.bbcode` | The Steam Workshop description, with Steam formatting (paste it on the Workshop page). |
| `LICENSE` | MIT License. |
