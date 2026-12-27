# Live tests, scenarios and negative controls

[Documentation home](../../README.md#documentation)

[How live tests work](#how-live-tests-work) · [Running the scenarios](#running-the-scenarios) · [Negative controls](#negative-controls)

## How live tests work

The game serves a Chrome DevTools Protocol endpoint for its UI view on port 9444. This is on by default
(AppOptions.txt `UIDebugger`), so no option change is needed and achievements are not affected.
`live.py` uses it to run JavaScript in the game's UI context, the same context as the game's screens.
There is no channel into the gameplay script context; the script changes the game through the same
operations that the game's screens and its FireTuner panels send.

Note: the game opens this port on all network interfaces (0.0.0.0). That is the base game's behavior.

The game's inspector server never answers a WebSocket frame whose whole length (header, mask and message) is 1 to 8
bytes more than a multiple of 8192 (measured 2026-12-07 on game 1.5.1: messages of 8185 to 8192 and 16377 to 16384
bytes timed out; 8184, 8193, 16376 and 16385 did not). `live.py` adds spaces after the JSON text of such a message.
Before this, a scenario phase of that size timed out every time with no check in the log (`dlc_units_transition.js`,
runs 20261207-051346-w1 to 064929-w1).

Each scenario phase now writes `[LIVE] phase start <file> phase <n> <time>` to `UI.log` as its first statement. When
that line is not in `UI.log` 120 seconds after `live.py` sent the phase (`PHASE_START_SECONDS`), the game did not start
the phase: the phase stops with "the game did not start the code", not after the scenario's timeout of 20 to 30 minutes.
A slow phase that did start runs to its timeout as before.

A scenario passes when its own checks pass and `UI.log` has no `[CA-CHECK][FAIL]` or `[CA-CHECK][ERROR]` line. On a
control build (`--control`, the base game with the mod's checks) the `[FAIL]` lines do not count (since 2026-12-16):
they come from the mod's own checks (gates, leaks), which fail on a game without the mod's rules. The report lists
them with a note. `[ERROR]` lines (script errors) still count. Before, the control entries of `overbuild.js` and
`overbuild_transition.js` said FAIL in every set with all their checks ok (20261216-165040-w1, 165126-w3).

**The file channel** (`live.py --worker N --mailbox`, since 2026-12-16). Only one game can have port 9444, so on the
port only one live game runs at a time. With `--mailbox`, the worker's game runs without the UI debugger
(`UIDebugger 0`, as an autoplay worker), and `live.py` sends each call through files in the worker's own Mods folder:

- `live.py` writes the call as a module `rpc/cmd-<id>.js` (`export default async function`), then `rpc/cmd.json` with
  its id and file name.
- The automation test (`checks/ca-automation.js`, "File channel"; suite parameter `CAMailbox=1`, which `live.py` puts
  into each `CALive` test) reads `cmd.json` every 200 ms on each page, imports the module, runs it, and writes the
  result to `UI.log` as `[CA-RPC]` lines of at most 350 characters of the result text (the game cuts longer lines).
- The id of the started call is kept in the test's parameters (`CAMailboxStarted`), so a new page (a world transition,
  a load) does not run a call again. A new page's `[CA-RPC] {"page": ...}` record after a call's start, with no result,
  ends the call with an error, as a closed connection does on the port.

Facts from a probe on worker 1 (2026-12-16): the game reads a mod file that was written or changed after the game
started; an import of the same URL comes from the module cache, so each call has its own file; a `console.warn` line is
in `UI.log` about 5 ms after the call.

`live.py all --part K/N` runs part K of N of the list. An entry weighs 1 per phase; the entries of one build stay
together in pieces of at most half a part, so each part installs few builds. An entry with `"after": "<file>"` reads
what that entry made (a save): it stays in that entry's piece, and it runs only after that entry's PASS in the same
list, else it is NOT RUN. The Run column of the summary names this worker's own runs. The regression set runs the list as three
parts at once (`live1` to `live3`). A normal game (`--manual`) still uses the port.

Proof: the list in 3 parts at once on workers 1 to 3 (set 20261216-162509): 64 of 66 entries passed; the 2 others are
the control-build entries of `overbuild.js` and `overbuild_transition.js`, which report FAIL on the port too (see
their sections). The 4 entries of the load suite did not run there (the parameter went into the suite's first test,
`LoadGame`); after the fix they passed (20261216-171317-w1, 171345-w1, 171639-w1, 172142-w1). The scenarios took about
8% longer each than alone on the port (83 against 77 minutes for 65 entries), and the list took 43 minutes
without the 4 load entries (the set's record), instead of about 90.

**`caLive.advance` observes no player** (since 2026-12-16), as the autoplay suites do (`ObserveAs=NONE`). With the
camera on slot 0, the game draws and animates slot 0's view while the AI plays its turns. Measured in one live game on
worker 1 (2026-12-16, Antiquity turns 3 to 23, by turns): 5 turns took 10.6 and 12.6 s observing slot 0, and 5.4 and 5.7
s observing no player, at the same CPU use (about 8 cores). In the same game, a minimized window neither lowered the
game's CPU use (8.3 cores while the script waited, against 8.8) nor made the human's turn ends faster, so `live.py`
does not minimize it. `CALiveObserve=0` (a suite parameter) or `caLive.observeAs = 0` (in a
scenario) gives the earlier behavior. A worker's live game is held at Normal priority by a Windows job object, as an
autoplay game is (`gamepool.hold_priority_job`); before, a check every 2 s held it only part of the time, and in set
20261216-135323 the live game ran at BelowNormal.

Facts that a scenario must respect (live tests of 2026-11-07, worker 1; game 1.5.1 facts of 2026-11-10, worker 4;
modifier facts of 2026-11-11, worker 1):

- **A player's active modifiers can be listed.** `Players.get(id).Modifiers.getModifiers()` gives one object for each
  modifier id (`GameEffects.getModifierDefinitionFromTypeId(m.modifierType).ID`; a call of the game's debug panel
  "Player Modifiers"). The list has an id once, also when several nodes attach it, and only while its owner
  requirements are met (`CA_AQ_WATER_PROTECTION_BEFORE_GATE` leaves the list when the gate is granted). It includes
  modifiers on the player's units and cities. `GameEffects.getModifiers()` (every modifier with its owner) is not in the
  retail UI. Value readers: `Players.get(id).Stats.settlementCap`, `city.Workers.getCityWorkerCap()` (specialist cap),
  `Players.get(id).Culture.getNumCultureSlots(CultureSlotTypes.TRADITION_CULTURE_SLOT)`.
- **"The modifier is active" does not prove the value.** Compare the value between runs with and without the rule,
  and over two transitions. The settlement cap showed why: a mastered Feudalism kept the cap at a transition and an
  unmastered one gained +1, which read as "the mastery loses +1" until the census runs showed that the cap rose at each
  transition by the number of cap unlocks attached again (the engine carries the cap; see U-CAP-AGAIN in
  [Known limits](../known-limits.md#engine-limits)).
- **After many debug grants, do not let the AI play slot 0.** With every node of rule 2n's rows granted (also Modern
  nodes, without their prerequisites), `caLive.advance` crashed the game in the Exploration world when the AI completed
  a node, with and without rule 2n (20261111-125357-w1 and 20261111-125845-w1; an access violation in the game's
  "node depth unlocked, attach modifiers" code). `mastery_census.js` ends slot 0's turns itself (`caLive.endTurn`);
  `--set CAAuto=1` lets the AI play, to study the crash: at the crash the AI was about to complete the Modern Future
  Civic for slot 0 (20261111-135548-w1). The same civic researched by the script, without AI play, did not crash
  (20261111-140040-w1, 20261111-140352-w1). Not explained; see [Known limits](../known-limits.md#open-checks).

- **Game 1.5.1: ending a turn waits for some end-turn blockers.** `GameContext.sendTurnComplete()` does nothing while
  slot 0 has new population to place, a first meeting to answer or a narrative choice to make (on 1.5.0 it ended the
  turn). An open `UNITS` blocker does not stop it. `caLive.endTurn` answers these three after its first request
  (`caLive.resolveBlockers`: the first plot, the neutral greeting, the first narrative link) and logs each answer as a
  `SCENARIO` event `endTurnBlocker`. `revealAllPlots` meets civs and finds discoveries, so it brings the last two
  (`ocean_damage.js`, 20261110-150806-w4).
- **Game 1.5.1: a resource put on a plot with `setResource` is not in the player's resource pool**
  (`Players.get(id).Resources.getResources()`), so `ASSIGN_RESOURCE` does nothing (`canStart` says yes). Clearing a plot
  also takes its old resource out of the pool. The pool takes the resource when the plot's improvement is built again
  (`DESTROY_ELEMENT`, then `CREATE_ELEMENT` of the same improvement), and the game may then assign it by itself. The
  rebuilt improvement changes the yields too (+1 Production, −1 Culture for a Camp): measure an effect as the loss when
  the resource is unassigned, not as the gain since the change (`old_resources.js`).

- **Resource assignment is open only on turn 1** in these test games (`Players.get(id).Resources.isResourceAssignmentLocked()`):
  with the mod and with the base-game control build (`--control`), in a normal game too. The mod does not cause
  it. A resource effect that counts assigned resources is therefore tested on turn 1 (`old_resources.js`).
- **Each debug grant of a tech adds one depth** (`GRANT_TREE_NODE`; `FullyUnlock` does not give the mastery).
  Grant again for an item that needs the mastery, and check `Game.ProgressionTrees.getNode(...).depthUnlocked`.
- `WorldBuilder.MapPlots.setResource` does not replace a resource: clear the plot first. A resource counts only with
  its matching improvement.
- **A node granted by debug in an earlier world did not unlock its units after a transition** (the Swordsman after the
  Exploration Breakthrough granted in the Antiquity world; 20261107-204543-w1). Normal research does: a civ past its
  Breakthrough in Antiquity built a Courser in the Exploration world (20261101-191315-w2, player 3). Grant the nodes in
  the world where the test checks them.
- **The game refuses a missionary to a civ without a founded religion.** The game offers a religion
  (`Religion.canCreateReligion()`) only in the Exploration world; `PlayerOperationTypes.FOUND_RELIGION` founds one,
  also in the Antiquity world (test setup beyond normal play).
- **A purchase needs a free plot next to the city** ("No suitable location to spawn this Unit."); a small capital
  with units around it refuses every purchase. On the first turn of a new world a city also refused the control unit
  once: check on a later turn.
- **The engine reads `Unit_TransitionRetains` of the world that ends**, not of the world that loads: each age's base
  list names its own unique commanders, and a row deleted in the Modern data did not remove a missionary at the Modern
  load (20261107-204942-w1).

Two ways to get a live game:

- **Automation test `CALive`** (the default): the suite `autoplay/ContinuousAgesLive.json` sets up and hosts
  the game (civs, seeds, map; `HumanPlayers=1`) and leaves slot 0 to the script.
- **A normal game** (`live.py start --manual`, `live.py scenario ... --manual`): the game starts at its main
  menu without automation, and `live.py` hosts a game with the same setup calls as the automation.

The helpers in the game (`globalThis.caLive`, file `checks/ca-live.js`; `live.py` injects it into a normal
game after each page load):

| Helper | Does |
| --- | --- |
| `advance(n)` | The AI plays slot 0 for about n turns (Autoplay), then gives it back. The count is not exact; it returns the turn. |
| `endTurn()` | Ends slot 0's turn without the AI. Right after `advance` the game can ignore the request, so it is sent again; before each new request it answers a population, first-meeting or narrative blocker (`resolveBlockers`, game 1.5.1). It fails after 2 minutes and names the blocker. |
| `resolveBlockers()` | Answers slot 0's end-turn blocker if it is new population (the first plot), a first meeting (the neutral greeting) or a narrative choice (the first link); logs it. |
| `toAgeEnd()` | Takes slot 0 to the age's end (needs a build with short ages, `--age-points N`). |
| `canTrain(unit)` | The engine's answer for training a unit in slot 0's capital, and `getBuildUnit`. |
| `grantNode(node)`, `grantNodeAndWait(node)` | Grants a tech or civic with the debug operation `GRANT_TREE_NODE` (the game handles it a moment later). |
| `createUnit(type, x, y)` | Places a unit with the debug operation `CREATE_ELEMENT`. |
| `transition()` | Calls `transitionToNextAge`, as the legends screen does, after the age has ended. |
| `hasNode(node)`, `log(record)`, `finish(ok)` | Node state; a `[CA-CHECK][SCENARIO]` record; end of the automation test (the game quits). |

Found in live tests on game 1.5.0 (build 44):

- `GRANT_TREE_NODE` and `CREATE_ELEMENT` work in the retail game without FireTuner.
- `CREATE_ELEMENT` places a unit only on a plot that the player has revealed (`Visibility.revealAllPlots(id)`,
  as the tuner panels do), and moves it to the nearest valid plot. Check the unit's real position.
- The map reveal alone met a homeland civ, but not a civ of the Distant Lands (game 1.5.0, with the world's hemisphere
  block on). With rule 6d it meets a civ of the Distant Lands too (20261203-233216-w1).
- `EFFECT_PLAYER_DISABLE_BUILD_UNIT`: the dynamic form (no `permanent`, no `PermanentlyDisabled`) works
  with a turn or a node requirement, in the same turn. With `PermanentlyDisabled` and no `permanent`, it
  does nothing (`scenarios/probe_disable_gate.js`).
- `Game.AgeProgressManager.updateAgeProgressionPoints` (a tuner panel call) crashed the game in its age-end
  code when the UI called it. Use a build with short ages instead.
- **The human's civ at a world transition cannot be chosen by a script.** With an automation test, the game
  makes the transition itself and gives slot 0 a random civ (the slot's setting is "RANDOM"; setting a civ
  there before the age end did not change it). In a normal game started by `live.py`, the game also chose
  the civ itself (the same civs as with the automation test for the same seed), and the civ selection
  screen did not come. So the human's transition screens (civ selection, government, legacy cards) are
  still tested only by a person. Ending the automation test does not help: the game then goes back to the
  main menu.
- **The base game does the same** (comparison of 2026-10-31, 8-point ages, slot 0 founds its capital and
  only ends its turns, `scenarios/human_transition.js` steps): with the control build (`--control`, no rules
  of the mod) the human's last turn end led straight to the Exploration world, with no legends screen and no
  civ selection screen, and Egypt became Hawaii; with the mod, exactly the same. Also the same without the
  launch option `-bypassStartButton`. So the skipped screen comes from the scripted setup, not from the mod.
  A game started from the game's own menus was not tested this way.
- **The control build loads the mod's interface scripts** (`ui/ca-civ-age.js` among them) but none of its data.
  From 0.9.0 to 2026-12-15 that script wrote the unit inventory's stamp tag at the age end also without its data row,
  and the control build crashed there (an access violation in the engine; 20261215-123843-w1, 124339-w1, and
  125151-w1 with 30-point ages). It now writes nothing without the rows (record `INVREC`, why "no tag rows in the
  database"), and the control build passes the transition (125623-w1).

FireTuner (port 4318) reaches the same UI context, but it needs `EnableTuner 1` before the game starts,
which blocks achievements and marks saves. The tests do not need it.

## Running the scenarios

The [scenario manifest](../../generator/scenarios/scenarios.json) lists the entries that `live.py all` runs, with the build, suite, arguments and order of each. This page also has the scenarios that run separately, the probes, and the scripts that make test saves.

`python live.py all` runs every scenario in `scenarios/scenarios.json`, one new game each, and writes
`build/scenarios/<time>-all.md` (the October 31 set 20261031-142355 ran all seven entries then registered in about six minutes, all passing). An entry
can name build options (`"build": [...]`); `live.py all` installs that build first and the default test
build at the end. Each scenario has a control step that must fail without the rule (for example "behind the
gate: not met"), so a scenario cannot pass by accident.

For one scenario on another build, `python live.py [--worker N] install <build_mod.py options>` installs the
checks build with those options (for example `--disable-rule oldres` for a negative control). It stops with exit
code 2 and the build output when the install fails, so join it to the scenario with `&&`. Each scenario's
REPORT.md has a `- Build:` line with the build that the last install recorded, or a warning when the Mods folder
changed after it. Reason: on 2026-11-07 a failed install went unseen, and a negative control ran on the fix build.

- [rule_2i.js](#rule_2ijs)
- [fleet_commander.js](#fleet_commanderjs)
- [modern_commanders.js](#modern_commandersjs)
- [aircraft_transition.js](#aircraft_transitionjs)
- [future_replay.js](#future_replayjs)
- [aq_syncretism.js and aq_syncretism_load.js](#aq_syncretismjs-and-aq_syncretism_loadjs)
- [overbuild.js](#overbuildjs)
- [overbuild_transition.js](#overbuild_transitionjs)
- [meet_distant.js](#meet_distantjs)
- [ocean_damage.js](#ocean_damagejs)
- [ocean_cross_world.js](#ocean_cross_worldjs)
- [deep_ocean_turn.js](#deep_ocean_turnjs)
- [army_transition.js](#army_transitionjs)
- [inventory_store.js](#inventory_storejs)
- [inventory_restore.js](#inventory_restorejs)
- [commander_promos.js](#commander_promosjs)
- [inventory_convert.js](#inventory_convertjs)
- [dlc_wonder_world.js](#dlc_wonder_worldjs)
- [dlc_units_transition.js](#dlc_units_transitionjs)
- [dlc_node_depth.js](#dlc_node_depthjs)
- [ocean_land.js](#ocean_landjs)
- [distant_land.js](#distant_landjs)
- [distant_loaded.js](#distant_loadedjs)
- [distant_transition.js](#distant_transitionjs)
- [banner_position.js](#banner_positionjs)
- [gate_content.js](#gate_contentjs)
- [upgrade_across_ages.js](#upgrade_across_agesjs)
- [old_resources.js](#old_resourcesjs)
- [world_projects.js](#world_projectsjs)
- [project_achievements.js](#project_achievementsjs)
- [project_tags_load.js](#project_tags_loadjs)
- [update_040.js](#update_040js)
- [town_purchase.js](#town_purchasejs)
- [religious_units.js](#religious_unitsjs)
- [religion_modern.js](#religion_modernjs)
- [religion_lagging.js](#religion_laggingjs)
- [mastery_unlocks.js](#mastery_unlocksjs)
- [mastery_census.js](#mastery_censusjs)
- [world_system.js](#world_systemjs)
- [update_051.js](#update_051js)
- [update_090.js](#update_090js)
- [update_0100.js](#update_0100js)
- [update_0110.js](#update_0110js)
- [make_save_090.js](#make_save_090js)
- [make_save_0100.js](#make_save_0100js)
- [make_save_0110.js](#make_save_0110js)
- [make_save_051.js](#make_save_051js)
- [probe_disable.js and probe_disable_gate.js](#probe_disablejs-and-probe_disable_gatejs)
- [make_save_040.js](#make_save_040js)

## rule_2i.js

[rule_2i.js](../../generator/scenarios/rule_2i.js)

**Setup.** Ming; Mughal

Rule 2i: before its Breakthrough a civ trains the base unit that its unique unit replaces; after it, only the unique unit. A base unit of another civ's pair stays enabled.

## fleet_commander.js

[fleet_commander.js](../../generator/scenarios/fleet_commander.js)

**Setup.** Tonga (a coastal capital); Antiquity and Exploration worlds

Rule 2q (a player report of 2026-12-15). Behind the gate the Fleet Commander cannot be trained, and the civ's own Antiquity warship can (control: the capital is on the coast; Tonga's Kalia replaces the Galley). Then the Exploration Breakthrough and Astronomy are granted, and the Fleet Commander can be trained. Antiquity world: 20261215-121305-w1 (the unit has no trait); Exploration world, the reference: 121347-w1. On 0.9.0 the last step failed: the unit was not even listed (20261215-101623-w1). `CAExpect=blocked` expects the refusal (the negative control).

## modern_commanders.js

[modern_commanders.js](../../generator/scenarios/modern_commanders.js)

**Setup.** Tonga (a coastal capital); Exploration, Antiquity and Modern worlds

Rule 2r (a player report of 2026-12-18). The three commander types exist in the world. Behind the gate the Carrier Commander is refused, and not for a spawn location; the Squadron Commander is refused too, but only with "No suitable location to spawn this Unit." (it needs an Airfield, and Flight unlocks both), so its tech gate is not shown apart from the Airfield (a review finding of 2026-12-18; the check names it since then). Then the Breakthroughs, Flight and Mobilization are granted; the Battleship can be trained (control: the capital is on the coast). An Airfield is bought in the capital. Then the Squadron and Carrier Commanders can be trained, the Airfield gives an Aerodrome Commander at once (on its tile), and a Biplane can be trained. Exploration world: 20261218-190629-w1; Antiquity world: 190715-w1; Modern world, the reference: 190754-w1. `CAExpect=blocked` expects the 0.10.0 result: no type, neither commander after the grants, no Aerodrome Commander (the negative control). On that build the Biplane could still be trained (20261218-191105-w1): aircraft do not need the Aerodrome Commander to be trained.

## aircraft_transition.js

[aircraft_transition.js](../../generator/scenarios/aircraft_transition.js)

**Setup.** Tonga (a coastal capital), Antiquity and Exploration worlds; `--age-points 5 --fast-test 0.01`

Rule 2t (a player report of 2026-12-23). After debug grants (the Breakthroughs, Flight, Mobilization) slot 0 has an Aerodrome Commander from a bought Airfield, a Squadron Commander with its base on a plot of its own, and a Carrier Commander on the coast. Each takes two aircraft by the game's rebase order. After the transition each commander holds the same aircraft types (or the new civ's own type), no aircraft is outside a commander, and none is lost or extra. The Squadron Commander has its aircraft on slot 0's first turn, on a plot next to its old one. Passed: from the Exploration world 20261227-142742-w1, from the Antiquity world 142739-w4. `CAStack=1` (an empty Squadron Commander on the plot of a full Aerodrome Commander, which keeps its four aircraft): 142918-w4. `CASquadron` leaves no other commander with room: the Aerodrome Commander is full and there is no Carrier Commander. `CASquadron=2` with `--disable-rule squadronplot`: the plots next to the Squadron Commander count as not free; it sets its base two plots away, takes its two aircraft, and none is lost in three turns (142243-w4). `CASquadron=1` with `--disable-rule squadronbase` shows the known limit of an AI civ: no order comes, and the game removes the two aircraft at the end of the turn (142243-w1). The age is short because on turn 7 of the Exploration game the Airfield is damaged, and the base game moves its aircraft to the Carrier Commander (125118-w1).

## future_replay.js

[future_replay.js](../../generator/scenarios/future_replay.js)

**Setup.** Antiquity world with `--age-points 40`, Exploration world with `--age-points 20`; `--fast-test 0.001`

Rule 2s (the same report: a new age started at 17%). Slot 0 gets the prerequisites by debug grants and completes Future Tech and Future Civic by research, once each. Each gives one attribute point and the victory points of that age's own Future item (Antiquity 2 and 5, Exploration 3 and 7), and no age progress. After the transition the age has its normal points, and nothing is given again. A story quest of the base game can give 1 attribute point on the first Modern turn (`Balance_Identity.csv` names the source of each point), so the check allows 1 point; two completions would give 2 or more. `CAExpect=none` is the baseline without a Future item. Passed: from the Antiquity world 20261227-132936-w3, from the Exploration world 132455-w3; the baseline from the Exploration world 132714-w3.

## aq_syncretism.js and aq_syncretism_load.js

[aq_syncretism.js](../../generator/scenarios/aq_syncretism.js) · [aq_syncretism_load.js](../../generator/scenarios/aq_syncretism_load.js)

**Setup.** A civ outside its own age (`TRAIT_ANACHRONISTIC_CIV`): Rome in the Exploration world, Spain in the Modern and Antiquity worlds; America with `CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE` and `--age-points 8 --fast-test 0.01` for the load

Rule 5j's Antiquity node (the open check [Legacy civ building](investigations.md#legacy-civ-building)). A Syncretism choice is open when the engine accepts `CHOOSE_SYNCRETISM_INFRASTRUCTURE` or `CHOOSE_SYNCRETISM_UNITS` for a candidate (`Game.PlayerOperations.canStart`, as the base game's Syncretism screen does). `aq_syncretism.js`: no choice is open at the start; Chiefdom and the Antiquity Syncretism are granted. In the Antiquity world a choice opens (the base game); in a later world none opens, also after a turn. Control in a later world: the world's own Syncretism after its Breakthroughs opens one. `aq_syncretism_load.js`: in the Antiquity world the choice opens and slot 0 takes a legacy civ; after the Exploration transition no choice opens at the load or after a turn. `CAExpect=blocked` expects the 0.10.0 result (a choice opens). Passed 2026-12-18 (chain 20261218-220828-w1-all): Rome in the Exploration world (20261218-220257-w1) and Spain in the Modern world (220357-w1), each with the control; Spain in the Antiquity world (220502-w1); `aq_syncretism_load.js`, America with Persistence (220722-w1). The first chain stopped on a script error before any check (`GameInfo` tables have `find` and `filter`, not `some`). Negative controls: below.

## overbuild.js

[overbuild.js](../../generator/scenarios/overbuild.js)

**Setup.** Egypt; Antiquity and Exploration worlds

Known limit U-OVERBUILD. The scenario buys a Library and an Academy on one tile (or places them with a debug call when the purchase is refused), grants the Exploration Breakthrough and Astronomy, and reads the engine's placement data for the Observatory on that tile. Antiquity world (`CAExpect=none`): the Observatory can be built on other tiles, but that tile is not offered, the purchase there is refused, and no building is named to replace (20261215-121421-w1; first on 0.9.0: 100959-w1). Exploration world: the engine names the Library or Academy, and the Observatory bought there replaces it (121459-w1). The control build (base-game rules) gives the same result in the Exploration world (20261215-101811-w1: all scenario checks ok; the run said FAIL only for the mod's gate checks, which fail on that build; since 2026-12-16 those lines do not count on a control build, see How live tests work).

## overbuild_transition.js

[overbuild_transition.js](../../generator/scenarios/overbuild_transition.js)

**Setup.** Egypt; build `--age-points 8 --fast-test 0.01`; one world transition

Known limit U-OVERBUILD across a transition: the limit lasts only until the next world. Phase 1, Antiquity world: a Library and an Academy on tile A (no overbuild offered there, as in `overbuild.js`), the Exploration Breakthrough and Astronomy, the Observatory on an empty tile B; the science of both tiles is recorded; slot 0 ends its turns to the age end. Phase 2, Exploration world: tile A's science drops (9 to 7: the Library and Academy lose their adjacency; the control step that shows the measurement sees an old building); the University's placement on tile A names the Library, and the University bought there replaces it; tile B's science stays at 6, and no building's placement there names the Observatory (the engine keeps no "age built" per building: an Exploration building built in the Antiquity world stays current). Passed in 20261215-123459-w1 and 130122-w1 (13 checks). `CAExpect=control` with the control build (`--control --age-points 8`): tile A gives the same result (9 to 7, the University replaces the Library), and the Observatory cannot be built in the Antiquity world: 20261215-125623-w1 (8 scenario checks ok; the run said FAIL only for the mod's gate checks, which do not count on a control build since 2026-12-16). The control build crashed at the age end before the inventory guard (see How live tests work).

## meet_distant.js

[meet_distant.js](../../generator/scenarios/meet_distant.js)

**Setup.** Egypt, continents map; `CABlock`

Meeting a civ of the Distant Lands in the Antiquity world; both builds first check "not met before any sight of them". Default build (rule 6d): the world has no hemisphere block, so sight meets them before the gate; the debug map reveal already counts as sight there, so the check reads "met by sight (the map reveal or the ship)" (passed 20261204-000812-w1). Build `--disable-rule 6d` with `CABlock=on` (the base game's block): behind the gate a civ in sight is not met, also after the reveal; past the gate it is (rule 5's meeting flag; one side's flag is enough; passed 20261204-001025-w1).

## ocean_damage.js

[ocean_damage.js](../../generator/scenarios/ocean_damage.js)

**Setup.** Tonga

Rule 6b: past the gate, a Cog on deep ocean takes damage (20 in one turn) until Shipbuilding; behind the gate, Tonga's Tehina takes none.

## ocean_cross_world.js

[ocean_cross_world.js](../../generator/scenarios/ocean_cross_world.js)

**Setup.** the cheap-tech build

Deep-ocean damage across the world transition (a player report of 2026-11-08: "the penalty is back in the Exploration world"), build `--age-points 8 --fast-test 0.01`. Antiquity world: past the gate, a Cog takes damage (control); Shipbuilding **researched** the normal way (prerequisites granted, then `SET_TECH_TREE_NODE`, 1 turn), not granted by debug; then a new Cog takes none. Exploration world: the kept Cog and 3 new ships take none in 2 turns (the test). Passed in 20261108-110207-w1 and 110815-w1. Negative control `--probe ocean_unprotected` (Shipbuilding's protection removed): both "no damage" checks failed, 14 and 31 damage (20261108-111047-w1).

## deep_ocean_turn.js

[deep_ocean_turn.js](../../generator/scenarios/deep_ocean_turn.js)

**Setup.** Egypt

Rule 6: past the gate, a ship ordered across deep ocean stops on the first deep-ocean plot until Shipbuilding; with Shipbuilding it goes on. Behind the gate a ship does not enter deep ocean, although the engine's `canStart(MOVE_TO)` says yes.

## army_transition.js

[army_transition.js](../../generator/scenarios/army_transition.js)

**Setup.** Egypt; `StartAge=AGE_EXPLORATION CAFleet=1`; `CAFleet=1` (the Antiquity world)

Units packed in a commander (a player report of 2026-11-13), build `--age-points 8 --fast-test 0.01`. An Army Commander packs a Warrior and two Slingers in the Antiquity world (two Warriors in the Exploration world); a Warrior stays on the map, 3 or more plots away ("pack army" takes the units next to the commander); slot 0 then only ends its turns to the age end (with `caLive.advance` the AI unpacked the army). In the next world the army holds as many units as before, of the same classes, with no plot of their own (a packed unit's location is -9999, -9999); slot 0 has as many land military units as at the age end (no extra unit, none lost); the loose Warrior kept its plot (control). `StartAge=AGE_EXPLORATION CAFleet=1`: a Fleet Commander packs two Cogs as well, through the Modern transition. Before the fix: the army came back empty and the Warriors stood in the capital (20261124-221155-w1, an earlier form of the scenario whose setup checks wanted a count of 3 for an army of 2). Passed: 20261124-233907-w1 (Antiquity) and 234027-w1 (fleet; the `ARMIES` records: 20 packed units of 6 civs, all back); with the fleet's second ship a Carrack (several class tags) and the final repack (9e00cf3): 20261125-034049-w1 and 034221-w1 in the set 20261125-032604. `CAFar=1` (not in the list): the commander 6 plots from the capital (20261125-010838-w7). `StartAge=AGE_EXPLORATION CAPack=SWORDSMAN+SWORDSMAN CAGarrison=1 CAGarrisonType=WARRIOR`: an older Warrior garrison stands on the capital's plot, where the game puts the packed units; the army must hold the same unit types as before, and the garrison must stay (unit ids are matched by their low 16 bits: the load can renumber the high part, 20261125-105727-w1). With the earlier ranking the garrison went into the army in place of a Swordsman (20261125-110820-w1); with the stronger unit first: passed (111349-w1). With two Warriors of the same cost (`CAGarrison=1` only, not in the list) the garrison still goes into the army (110237-w1; known limit U-ARMY-GARRISON). The three entries on the final code: 20261125-111057-w1, 111216-w1, 111349-w1. The three entries with the unit inventory (0.9.0): 20261206-231613-w1, 231739-w1, 231922-w1.

Entries for the unit step of 0.9.0 (in the list since 0.9.0). The army's types are checked against what the game's conversion gives: at a civ change a unique unit of the previous civ becomes its base type, or the new civ's unique version of it; a civ's own unique unit stays as it was.

- `CAPack=MEDJAY+SLINGER` (Egypt to Hawaii): the game removes the packed Medjay (on 0.8.0 it was lost: 20261124-232601-w1). With the unit inventory the army holds a Warrior and the Slinger, and slot 0 has as many land military units as at the age end (passed 20261206-231217-w1).
- `CAPack=MEDJAY+SLINGER CANoInventory=1`: the age-end record is off, so the shadow plan alone decides, as in multiplayer. Passed (20261206-231344-w1); negative control below.
- `Player0Civ=CIVILIZATION_ROME CAPack=LEGION+LEGION CACommander=LEGATUS CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE`: Rome keeps its civ, and the game removes its two packed Legions. The army holds two Legions again, and the commander is a Legatus (passed 20261206-234012-w1, with Bronze Working granted so that the civ may have Legions). The shadow plan alone also passes this entry (`--disable-rule inventory`, 20261206-234145-w1), so it does not tell the two apart. In these runs the game kept the Legatus: no scenario makes the game remove a commander. The restore of a lost commander is seen in whole games (`INVENTORY` deficit `LAND/COMMANDER`, see the [0.9.0 record](../releases/0.9.0.md)).

Entries for the Fleet Commander (0.10.0). In both fleet forms the Fleet Commander also gets XP and two promotions
(Charts, Reinforced Hull), and the next world checks that it kept its level and both promotions. The game keeps a base
commander by itself; the unit inventory records promotions only of unique commanders.

- `CAFleet=1` in the Antiquity world (rule 2q): slot 0 gets its Exploration Breakthrough, Astronomy and Sailing; the
  Fleet Commander must be listed in the capital (unlocked). It packs two Galleys, across the Exploration transition.
  Passed: 20261215-174127-w1 (level 8 to 9, both promotions, both Galleys still packed). The first run,
  20261215-172949-w1, passed every transition check but failed its setup check: that check asked that the capital can
  train the Fleet Commander, and Egypt's capital is not on the coast ("No suitable location to spawn this Unit.").
- `StartAge=AGE_EXPLORATION CAFleet=1`, with the promotions: passed 20261215-173118-w1.

## inventory_store.js

[inventory_store.js](../../generator/scenarios/inventory_store.js)

**Setup.** Egypt, `--age-points 8 --fast-test 0.01`

The unit inventory's record (rule 2c, 0.9.0). Antiquity world: the build has the inventory's narrative tag rows; the UI has both `Identity` tag calls; the writer writes, and slot 0's tags read back (stamp 1, one count per unit type). Then every player's record is cleared again, so that only the age-end write can pass the next phase. Exploration world: for every major player the stamp reads 1 (its age-end write survived the load), every count reads 0 (the transition script read the record and cleared it), and slot 0's military units by class are the counts of the age end. Passed: 20261206-231108-w1. `CANoWrite=1` (the writer off) passes by construction; the real control is `--disable-rule inventory` (below). `--manual` runs it in a normal game, with a person at the age-end screens: not run.

## inventory_restore.js

[inventory_restore.js](../../generator/scenarios/inventory_restore.js)

**Setup.** Egypt, `--age-points 8 --fast-test 0.01`; `CAExtra`

A unit that the load loses with no shadow (the Mamluk case of 20261107-222452-w2). No script call can remove a kept unit at the load, so a test hook adds one unit (`CAExtra`, default Warrior) to slot 0's age-end record: for the transition script this is a recorded unit that the load did not keep and that left no shadow. Exploration world: slot 0 has one unit more of that class than at the age end, made at a city, and every other class is the same. It proves the restore path in a real game, not the engine's removal of a unit. Passed: 20261206-220751-w1, 231507-w1.

## commander_promos.js

[commander_promos.js](../../generator/scenarios/commander_promos.js)

**Setup.** Rome with `CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE`, `--age-points 8 --fast-test 0.01`

Commander promotions (rule 2c, 0.9.0). Antiquity world: slot 0 gets the Legatus's unlock node and a Legatus, XP from the UI, and two promotions (Mobility, then Harassment); slot 0 ends its turns to the age end, and the UI records the commander. The game kept this Legatus in every run (20261207-010701-w1, 011116-w1, 021218-w1), so the real commander is only a continuity check. The proof is a second case that always applies: a test hook of the checks build (`caCommanderTestExtra`, not in the player's build) records one more Legatus for slot 0, at level 2 with 20 XP and the same two promotions, on a free plot near the capital, with an id that no unit has. The load "loses" it. Exploration world: a commander stands on the recorded plot, with the recorded level, at least the recorded XP, and both promotions, which the UI applied on the local player's turn. Records: `CMDRESTORE` (level and XP before and after `Units.changeExperience` in the transition script) and `CMDPROMO` (promotions applied and refused). Passed: 20261207-022947-w1. The runs before it (20261207-013548-w1, 013841-w1, 015543-w1, 015901-w1, 021218-w1, 021719-w1) failed on a slot-matching error by unit id, fixed (see [Units](mechanics.md#units)). `CAExpect=none` is the form for the negative control (below).

`CAPromoRetry=1` (0.10.0): a test hook in the UI script makes the first promotion call of the session act as refused with no reason, as before the game interface's startup. That call was the local turn's; its slot stayed, and the scenario's next call applied both promotions: 20261216-153912-w1. `CAExpect=cleared` is the form for the negative control `promoretry` (below). The first form of this test set the hook only in phase 2, after the turn had already applied the promotions (20261216-152224-w1). The plain form passed again with the ready fix (20261216-152348-w1); in regression 20261216-135323 it failed (150406-w1): its call came 1 s before the interface's startup, and the game refused both promotions.

## inventory_convert.js

[inventory_convert.js](../../generator/scenarios/inventory_convert.js)

**Setup.** Mongolia, `StartAge=AGE_EXPLORATION`, `--age-points 8 --fast-test 0.01`

The unit inventory's type choice after a civ change (rule 2c, 0.10.0; found in regression 20261216-135323, Time-Tested item, 20261216-141459-w5: Mongolia changed to Qing, the game removed a Keshig and a tier-2 Keshig, and both came back as Heavy Archers). Exploration world: slot 0 has a Keshig and a tier-2 Keshig (both ranged), and the test hook adds one more of each to the record. Modern world (a new civ: Mongolia has no Modern civ): one unit more of each base type than at the age end, a Heavy Archer and a Crossbowman. Passed: 20261216-152056-w1. `CAExpect=first` is the form for the negative control `invconvert` (below).

## dlc_wonder_world.js

[dlc_wonder_world.js](../../generator/scenarios/dlc_wonder_world.js)

**Setup.** Egypt, Exploration start

A player report of 2026-11-14 (the Battersea Power Station "disappeared", with another mod), not reproduced, build `--age-points 8 --fast-test 0.01`, `StartAge=AGE_EXPLORATION`, needs the Great Britain DLC. The DLC loads the wonder and its unlock only from the Modern world on. Electricity researched to its mastery in the Exploration world; in the Modern world the wonder can be started (no lock). Controls: the base game's Laboratory of the same node in both worlds; a Modern wonder whose node slot 0 lacks (Hermitage) shows `Locked`. The lock signal is the query's `Locked` field or a node in `NeededUnlock` (a probe on 2026-11-24; an earlier form read only `NeededUnlock` and could not show a lock: 20261124-221312-w1). Passed: 20261124-222059-w1.

Rule 2o (0.9.0, also needs the asia-wonders DLC), in the Exploration world: the Battersea Power Station has a row and an unlock row (the DLC copies); before the Modern Breakthrough it cannot be started; after the Breakthrough and Electricity's mastery it needs no unlock (content follows the civ). The Mausoleum at Halicarnassus, an earlier-age DLC wonder, needs no unlock after Iron Working (up to 0.8.0 it had no unlock row there). Passed: 20261206-224949-w1. Negative control below.

## dlc_units_transition.js

[dlc_units_transition.js](../../generator/scenarios/dlc_units_transition.js)

**Setup.** Bulgaria with `StartAge=AGE_EXPLORATION`; Assyria with `StartAge=AGE_ANTIQUITY`; `--age-points 8 --fast-test 0.01`; needs the civ's DLC. The keep-civ rows add `CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE` and `CAExpectCase=kept`: the case is then a check, so the row fails when the game changed the civ (the result names the mode and the case)

Rule 2o (U-DLC-EARLIER up to 0.8.0): a DLC civ's unique units of an earlier age through a world transition. Phase 1: slot 0 gets the next Breakthrough, one unit of each of its unique land military types stands next to the capital, and slot 0 ends its turns to the age end. The automation game makes the transition and chooses slot 0's next civ. Phase 2 names the case that happened (a civ change, or the civ kept) and tests: as many land military units as at the age end, of the same classes (no extra unit from a shadow, none lost); the unique types are in the new world's data; a kept civ keeps the units with their own types. Passed, both with a civ change: Bulgaria to Meiji, 3 Boyars (one of each type) became a Courser, a Knight and a Lancer (20261206-233356-w1); Assyria to Sengoku (20261206-233535-w1). The keep-civ case has no passing run yet. A first form in a normal game (`--manual`) lost its page at the age end (20261206-225401-w1, 225524-w1, 225633-w1). Negative control below.

## dlc_node_depth.js

[dlc_node_depth.js](../../generator/scenarios/dlc_node_depth.js)

**Setup.** Egypt, `--age-points 8 --fast-test 0.01`; `CAExpect`; needs the Gauls DLC

Rule 2o and `check_node_depths`: the Gauls DLC adds Iron Working's only depth-2 row (the Vix wonder) to the Antiquity world. Antiquity world: Iron Working has the depth-2 row and max depth 2; Iron Working and Engineering (the control: max depth 2 in every world) are researched the normal way to their mastery. Exploration world: Iron Working is still at depth 2 and its max depth reads 2; Engineering is at depth 2. Passed: 20261206-233238-w1. `CAExpect=lost` is the form for the negative control (below).

## ocean_land.js

[ocean_land.js](../../generator/scenarios/ocean_land.js)

**Setup.** Egypt; `CAPath`; `StartAge=AGE_EXPLORATION`

Rule 6c (a player report of 2026-11-21): in the Antiquity world a Scout on the coast enters deep ocean with deep-water embarkation, from the Modern Breakthrough (`CAPath=modern`) or Shipbuilding's mastery (`CAPath=shipbuilding`). Control: with the Exploration Breakthrough only (shallow embarkation) it stays on the coast. After the grant, the control's Scout (made before the grant) and a Settler enter deep ocean too. A third entry runs the same steps in the Exploration world (no ocean block for land units) as the reference. Passed: 20261124-231619-w1, 231716-w1, 231812-w1 (game 1.5.1.41; an earlier form without the older Scout and the Settler: 220343-w1, 220434-w1, 220525-w1).

## distant_land.js

[distant_land.js](../../generator/scenarios/distant_land.js)

**Setup.** Egypt or Tonga; `StartAge=AGE_EXPLORATION`; `CAExpect`, `CAGrant`, `CAUnits`

Rule 6d (a player report of 2026-12-03): in the Antiquity world, with both Breakthroughs, an embarked Scout, Settler and Merchant next to free Distant Lands land go ashore. Control: a Scout goes ashore in the homeland. Reference: the same in the Exploration world. Passed: 20261203-233049-w1 (rule), 233134-w1 (reference), game 1.5.1.41. Negative control below. Tonga entry (`Player0Civ=CIVILIZATION_TONGA`, `CAGrant=0`, `CAUnits=TEHINA`): with no Breakthrough, the Tehina goes ashore in the Distant Lands with the rule (20261204-001242-w1) and stays on the water without it, as in the base game (`--disable-rule 6d`, 001354-w1).

## distant_loaded.js

[distant_loaded.js](../../generator/scenarios/distant_loaded.js)

**Setup.** the 0.7.0 save

Rule 6d in a game saved with 0.7.0 (suite `ContinuousAgesLiveLoad.json --set SaveName=CA_V070_00_0100`, a save that `regression.py`'s `saves` item keeps; not in `scenarios.json`, because the live item runs before that item makes the save): the loaded Antiquity game has the block off, the AI operation and the settlement score (passed 20261204-025704-w1); with `--disable-rule 6d` the block is on and the rows are missing (failed as it must, 025839-w1).

## distant_transition.js

[distant_transition.js](../../generator/scenarios/distant_transition.js)

**Setup.** Egypt, `--age-points 8`

Rule 6d across the world transition, build `--age-points 8 --fast-test 0.01`. Antiquity: a town founded in the Distant Lands buys a Granary; a Scout stands there. Exploration: the town is still slot 0's, on its plot, with the Granary; the Scout keeps its plot. Records: a treasure resource near the town; the Exploration legacy scores 0 at the load and 3 turns later (the call also reads 0 for a town founded in an Exploration game, 20261204-001526-w1, so it does not show these points; see Not tested in [Known limits](../known-limits.md#not-tested)). Passed: 20261203-234103-w1.

## banner_position.js

[banner_position.js](../../generator/scenarios/banner_position.js)

**Setup.** Egypt; `CABannerStep`

The age banner's position option (a player report of 2026-11-19): the option is in the game's Options model (Interface, group Continuous Ages, one item per position); each of the 7 positions puts the banner on its side of the screen, and the 8th item, "hidden", hides it; the option's update and init calls (the dropdown's path) move the banner and read the stored choice; the choice is in the UI's local storage. `CABannerStep=check` (the next entry, a new game process): the stored position is applied at the start. Passed: 20261124-234531-w1 and 234609-w1 (with Cancel's `restoreListener`; before it: 220612-w1 and 220650-w1). Not run: the Options screen's Cancel button itself. The real Options screen showed the group "Continuous Ages" and the dropdown with its 8 items (a DOM check by hand with `live.py eval` in a worker game, 2026-11-24, not a scenario run; the game's DevTools server has no screenshots).

## gate_content.js

[gate_content.js](../../generator/scenarios/gate_content.js)

**Setup.** Egypt

Goals 3 and 5: an Exploration unit (Knight) and building (Wharf) are locked before the tech Breakthrough and usable after it.

## upgrade_across_ages.js

[upgrade_across_ages.js](../../generator/scenarios/upgrade_across_ages.js)

**Setup.** Egypt

Rule 2g: a Swordsman cannot upgrade to a Man-at-Arms before the gate; after the gate and Heraldry, the upgrade works.

## old_resources.js

[old_resources.js](../../generator/scenarios/old_resources.js)

**Setup.** Egypt, `StartAge=AGE_EXPLORATION`

Rule 2j: on turn 1 of an Exploration game, Hides (valid only in Antiquity) put on the Camp plot of the capital's Ivory and assigned gives its Antiquity effect (+3 Production). Controls: Ivory unassigned, then put back and assigned, changes the yields. Passed in 20261107-142234-w1. A resource counts only when assigned, and in these test games assignment is open only on turn 1, so the scenario does not end a turn. Game 1.5.1: the scenario builds the Camp again after `setResource` (so that Hides joins the player's resource pool), and measures the effect as the loss when Hides is unassigned again (the rebuilt Camp changes the yields too). Passed on 1.5.1 in 20261110-152726-w4 (−3 Production); the first 1.5.1 run, before the change, could not assign Hides (20261110-143337-w4). On game 1.5.1.41 with 6 games at once, the control's unassign did not happen twice (20261125-025320-w1, 035702-w1); the step now sends it up to 3 times and records the game's pre-check (20261125-045306-w7 PASS under load). Since all DLC loads (2026-12-06), the same seed gives another map, and the capital had only Cotton on a Plantation (20261207-010301-w1: the scenario stopped in its setup). The setup now makes the case when the map lacks it: a resource of this world that a Camp (the improvement that takes Hides) takes, Ivory first, of a class that a settlement takes in a slot (bonus or city in this world: Iron, an empire resource in the Exploration world, could not be assigned, 20261207-014313-w1), put with its improvement on a plot of the capital (a plot with that improvement, else the plot of an assigned resource, else an empty one) and assigned. The setup is a check: when it cannot be made, the scenario fails. The kept resource is Hides, whose effect shows in the yields: Salt on a Mine was assigned, but its Antiquity effect (unit production) changed no yield, with or without the rule (20261207-015017-w1, 015119-w1). The test counts only when the assigned list had the kept resource before the step and not after it. Passed with Hides on a Camp: 20261207-020234-w1; negative control below.

## world_projects.js

[world_projects.js](../../generator/scenarios/world_projects.js)

**Setup.** Egypt; and `StartAge=AGE_EXPLORATION`

Rules 2k and 2l: for each project that feeds a world system and needs no building, the civ gets its tech (to the depth the project needs; each debug grant adds one depth), and the capital is asked whether it can start it. An achievement of another world age can be started; one of the world age can (control); a final project of another age cannot (all finals need a building, so this scenario does not test them; `project_achievements.js` does, with placed buildings). Passed in the Antiquity world (20261107-154652-w1: Heliocentric Model and Invent Calculus) and the Exploration world (20261107-154729-w1: Chart the Stars and Spherical Earth).

## project_achievements.js

[project_achievements.js](../../generator/scenarios/project_achievements.js)

**Setup.** Egypt, `--age-points 8`

Rules 2l and 2k in one game of 4 phases on a short-age build (`--age-points 8`), 32 checks. **Antiquity:** no achievement before its tech (control); with the techs, the 2 Antiquity and 2 Exploration achievements can be started; Chart the Stars and Spherical Earth complete (debug `completeProduction`) and the rewritten Antiquity science triumph triggers in its own world (control); Heliocentric Model and Invent Calculus complete early; 4 tags read 1. A save (`Network.saveGame`) and a load in the same process (`Network.loadGame`). **After the load:** tags 1, the 4 blocked, the triumph still earned. **Exploration:** the Exploration science triumph triggers at world start (both projects built in Antiquity); tags 1; the 4 blocked; with the Modern Breakthrough and debug-placed buildings (a building that cannot be placed fails the run: no silent skip), Launch Satellite (Modern achievement) can be started, and the final projects Crewed Space Flight Prep (repeatable) and Break the Sound Barrier (one-winner triumph) cannot; Trans-Oceanic Flight (Modern achievement) completes and leaves its tag; a save for `project_tags_load.js`. **Modern:** after two transitions tags 1 and the 4 blocked; Trans-Oceanic Flight keeps its tag and stays blocked; controls: Break the Sound Barrier can be started in its own world, the Modern science triumph is not earned before it and is earned when it completes (the base game's rule), it leaves no tag; Prep and Launch Satellite can be started. Passed in 20261107-182529-w1 (Break the Sound Barrier final), and with the "done" sets (completed or tag) in 20261107-220723-w1 (32 checks; `project_tags_load.js` 20261107-221002-w1). Before that change: 20261107-173555-w1 and 20261107-174943-w1, with Break the Sound Barrier as an achievement. Phases end the age's last turn from a timer and return `transition: {auto: true}`, or start a load and return `reload: true` (`live.py` waits for the loaded game).

## project_tags_load.js

[project_tags_load.js](../../generator/scenarios/project_tags_load.js)

**Setup.** the save of the run before

Rule 2l's record in a **new game process**: the suite `ContinuousAgesLiveLoad.json` loads the save `CA_TAGTEST_EX` (base `LoadGame` test, then CALive). The Exploration world (control); the Exploration science triumph from the tags; the 4 tags and Trans-Oceanic Flight's tag are there, and none of these projects can be started; the final project Break the Sound Barrier stays blocked. Passed in 20261107-182823-w1 (6 checks; earlier forms 20261107-173849-w1, 175233-w1). Run it after `project_achievements.js` with the same build (the next entry in `scenarios.json`, with `"after"`: `live.py all` runs it only after that entry's PASS in the same list, so it cannot load an older save).

## update_040.js

[update_040.js](../../generator/scenarios/update_040.js)

**Setup.** `CA_UPD040_AQ`: `make_save_040.js` with the v0.4.0 test build and `--age-points 8` (20261107-215638-w1), copied to the test saves

Rule 2l in a game **updated from 0.4.0** during a world age (build `--age-points 8`; suite `ContinuousAgesLiveLoad.json`, save `CA_UPD040_AQ`). Phase 1, the loaded Antiquity world: the save and the rule's modifiers in the database (controls); Chart the Stars, completed under 0.4.0, blocked and without a tag; the known limit: with Mathematics and the Exploration techs granted, Spherical Earth and Heliocentric Model still cannot be started (the unlock does not attach in an old save). Phase 2, after the automatic transition: both can be started, a completion leaves its tag, and Chart the Stars can be built once more (known limit). Passed in 20261107-215829-w1 (8 checks). The first form, which expected the unlock in the loaded world, failed (20261107-214128-w1): that run found the engine fact. A `GameModifiers` probe (`--probe attach`) did not attach either (no positive control).

## town_purchase.js

[town_purchase.js](../../generator/scenarios/town_purchase.js)

**Setup.** Rome (Augustus), Egypt (Hatshepsut)

Known limit U-TOWN-PURCHASE, three entries. Augustus's new town buys the Amphitheater, Pavilion, Kiln and Opera House without their techs, and the capital is refused each one (control step): 20261110-131632-w1. A town with no tag source (Hatshepsut) cannot buy them: 20261110-131714-w1. With the control build (base-game rules) Augustus's town buys the Amphitheater without Engineering: 20261110-131854-w1. The scenario fails when the game's behavior changes.

## religious_units.js

[religious_units.js](../../generator/scenarios/religious_units.js)

**Setup.** Egypt

Rule 2m in the Antiquity world: a leading civ with Piety, a Temple, gold and a religion (founded by the direct operation; the game offers none there, and refuses missionaries without one) cannot train or buy the Missionary; the Swordsman (same Breakthrough) it can (control). Passed in 20261107-205111-w1.

## religion_modern.js

[religion_modern.js](../../generator/scenarios/religion_modern.js)

**Setup.** Egypt, `StartAge=AGE_EXPLORATION`, `--age-points 8`

Rule 2m at the Modern transition, in a game that starts in the Exploration world (all grants in that world). Exploration: with both Breakthroughs, Piety, a Temple and a religion (normal offer), the Missionary can be trained and bought, and a bought one appears (controls). Modern: the kept Missionary is gone and no civilian unit replaced it; with the religion and the Temple still there, the Missionary cannot be trained or bought; the Scout can (control). Passed in 20261107-205615-w1.

## religion_lagging.js

[religion_lagging.js](../../generator/scenarios/religion_lagging.js)

**Setup.** Egypt, `StartAge=AGE_EXPLORATION`

Rule 2m in the units' own world: a civ behind its tech Breakthrough (Exploration start), with the civic Breakthrough, Piety, a Temple and a religion, can train and buy the Missionary, as in the base game; the Swordsman (tech Breakthrough) it cannot (control). Passed in 20261107-204222-w1.

## mastery_unlocks.js

[mastery_unlocks.js](../../generator/scenarios/mastery_unlocks.js)

**Setup.** Egypt, Marathon, `--age-points 12 --fast-test 0.01`

Rule 2n with normal research (a player report of 2026-11-10: Shipbuilding mastered, deep-ocean damage in the next world), build `--age-points 12 --fast-test 0.01`, Marathon. Two entries. **Control** (`CAMaster=0`, the nodes at depth 1): a Cog takes deep-ocean damage without Shipbuilding; Currency gives +1 specialist cap in the capital and Feudalism +1 settlement cap; with Shipbuilding a new Cog takes no damage; after the transition the specialist cap changed by +1 (the world's own change; the check pins it, and it is the test entry's `CADelta`), two new ships take no damage, and a Cog ordered across two deep-ocean plots gets past the first one. Passed in 20261111-143139-w1 (13 checks). **Test** (`CAMaster=1 CADelta=1`, the three nodes mastered by research): no change of either cap at the mastery (no double); after the transition the specialist cap changed as in the control (the mastered Currency keeps its +1), no ship takes damage, and the Cog gets past the first deep-ocean plot ("deep ocean does not end the move"). Passed in 20261111-142758-w1 (15 checks). Both entries also check the known limit U-CAP-AGAIN: the settlement cap rises by 1 at the transition with Feudalism at depth 1, and by 0 with it mastered. Slot 0 ends its own turns to the age's end, so the two runs differ only in the mastery.

## mastery_census.js

[mastery_census.js](../../generator/scenarios/mastery_census.js)

**Setup.** Egypt, `--age-points 8 --fast-test 0.01`

Rule 2n, every kept row, both transitions, build `--age-points 8 --fast-test 0.01`. The build writes the rows into the check script (`caMasterySplit`); slot 0 gets every node of a kept row on the joined trees by debug grants (16 of the 21 to 23 rows of a world; the others are on civ trees that Egypt does not have), and its active modifiers are listed in each world. `CAMaster=1`: every node mastered; after each transition the hidden depth-2 copy of each row is active and no additive effect has two copies (20261111-144129-w1, 12 checks). `CAMaster=0`: the nodes at the row's depth; the row's own modifier is active and the copy is not (20261111-144323-w1, 12 checks). Values in the world of the grants: Capitalism gives +1 specialist cap and Code of Laws +1 tradition slot at depth 1, and no more at the mastery. Each copy that a row names has the icon of the original. After each transition both entries check the capital's specialist cap and the tradition slots against `CAValues=6x4x8x5` (6 and 4 in the Exploration world, 8 and 5 in the Modern world: the same with the nodes mastered or not). A kept row of a joined-tree node that slot 0 does not have fails the run.

## world_system.js

[world_system.js](../../generator/scenarios/world_system.js)

**Setup.** Egypt, `--age-points 8 --fast-test 0.01`

Rule 2p, one transition. Antiquity world: Literacy researched the normal way gives one science victory point entry of +2 with the age Antiquity (read with `Players.get(id).Victories.getScoringForVictoryType`, the victory screen's call: one entry per grant, the same entries that a save holds). Exploration world: no Literacy entry with the age Exploration (up to 0.8.0 the load gave a second one), and the Antiquity entry carried. Negative control: `--disable-rule worldsys` with `CAExpect=again` (a second Literacy entry of +2 with the age Exploration). The victory point steps passed in 20261207-011543-w1 and 012612-w1, and the control showed the +2 again (011941-w1, 012901-w1). All four reports say FAIL because of the treasure-fleet steps of that form, which were removed; the current form (the victory point steps only) has no report yet. The treasure-fleet part of rule 2p has no step: the debug-granted Inca civic Qhapaq Nan did not reach depth 1, and a placed Havana Harbor was kept but its treasure-fleet modifier was never in the active modifier list, also in the Exploration world on both builds (011543-w1 to 012901-w1). The build is that part's proof.

## update_051.js

[update_051.js](../../generator/scenarios/update_051.js)

**Setup.** `CA_UPD051_AQ`: `make_save_051.js` with `--disable-rule mastery` (the rules of 0.5.1; 20261111-132345-w1), copied to the test saves

Rule 2n in a game **updated from 0.5.1** during a world age (suite `ContinuousAgesLiveLoad.json`, save `CA_UPD051_AQ`, build `--age-points 12 --fast-test 0.01`). Loaded Antiquity world: the save and the rule's rows (controls); Currency's original modifier, attached under the old rules, is still active; Shipbuilding researched after the update protects a new Cog at once, and so does its mastery; known limit: Currency mastered after the update adds +1 specialist cap once more until the next world (the old instance and the copy). Exploration world: the depth-2 copies are active, the old instance and the double are gone, and two new ships take no damage. Slot 0 ends its own turns. Passed in 20261111-143506-w1 (14 checks; a first form in 20261111-133641-w1).

## update_090.js

[update_090.js](../../generator/scenarios/update_090.js)

**Setup.** `CA_UPD090_AQ`: `make_save_090.js` with `--disable-rule traitlock` (the rules of 0.9.0; 20261215-172344-w1), copied to the test saves

Rule 2q in a game **updated from 0.9.0** (suite `ContinuousAgesLiveLoad.json`, save `CA_UPD090_AQ`, the default checks build). In the save, Tonga got its Exploration Breakthrough and Astronomy in the Antiquity world before the update, and the Fleet Commander was locked. Nothing is granted after the load. Controls: the save loaded, with the Breakthrough and Astronomy. Tests: the Fleet Commander has no trait, it can be trained, and its build order enters the capital's queue (control: the Kalia, the same way). Passed: 20261215-174443-w1. The same save on `--disable-rule traitlock` failed (20261215-172428-w1: the trait stayed, and the unit was not listed). A build with `--disable-rule traitlock --checks` has the same data files as the published 0.9.0 zip, byte for byte; only the modinfo and `ui/ca-civ-age.js` differ. A purchase does not work as the test: in this save the game refuses to buy any ship in the capital, also the Kalia, with "No suitable location to spawn this Unit." (20261215-172707-w1, 174052-w1). The base game does the same (see [ship_purchase.js](#ship_purchasejs)).

## update_0100.js

[update_0100.js](../../generator/scenarios/update_0100.js)

**Setup.** `CA_UPD0100_EX`: `make_save_0100.js` with `--disable-rule worlddelete` (the rules of 0.10.0), the entry before it in the list (`after`)

Rule 2r in a game **updated from 0.10.0** (suite `ContinuousAgesLiveLoad.json`, the default checks build). In the save, Tonga got its Modern Breakthrough, Flight and Mobilization in the Exploration world before the update and bought an Airfield, which gave no Aerodrome Commander. Nothing is granted after the load. Controls: the save loaded, with the nodes and the Airfield. Tests: the three types exist, and the Squadron and Carrier Commanders can be trained. Known case: the Airfield from before the update has no Aerodrome Commander, also after a turn. Passed: 20261218-191736-w1. The first form of the scenario wanted the commander and failed on the same save (191625-w1). No suite parameter: a `--set` key of the load suite goes into its `LoadGame` test.

## update_0110.js

[update_0110.js](../../generator/scenarios/update_0110.js)

**Setup.** `CA_UPD0110_AQ` and `CA_UPD0110_EX`: `make_save_0110.js` with `--disable-rule futurenode --disable-rule aircraft` (the rules of 0.11.0), the entry before each in the list (`after`)

Rules 2s and 2t in a game **updated from 0.11.0** (suite `ContinuousAgesLiveLoad.json`), in the Antiquity world and in the Exploration world. The second is the reported case: the next world is the Modern one, which has the Modern Future nodes. In the save, slot 0 completed the Modern Future Tech and the Modern Future Civic once each and has both in progress again, and an Aerodrome Commander holds two aircraft. The age is long (60 points; 34 in the Exploration world), because a 20-point age hides points that are given again. New tanks defend the capital: without them an AI conquered it (20261227-141201-w3). A pillage (144907-w3) or a random event (145739-w3) can damage the Airfield; the base game then puts its aircraft out and removes them when no other commander has room. So the scenario repairs the Airfield, and puts new aircraft in near the age end. Tests after the load: the world has its own two Future nodes, slot 0 can research both, and they give no age progress. Tests after the transition: no Future node of the new world has a count, the age has its normal points, no attribute point is given again (one from a story quest is allowed), and the aircraft are in their commander. Passed: from the Antiquity world 20261227-145739-w2, from the Exploration world 150436-w3 (an outbreak damaged the Airfield on turn 7, and the aircraft in the commander at the age end were new ones).

## ship_purchase.js

[ship_purchase.js](../../generator/scenarios/ship_purchase.js)

**Setup.** Tonga; the checks build, and `--control`

Not in the list. Slot 0 gets Sailing and buys its Kalia with gold, on turn 3 and turn 6. The capital can train the Kalia, but the purchase is refused with "No suitable location to spawn this Unit.", with both coast plots next to the city free and slot 0's. The same on the mod (20261215-175845-w1) and on the base game (`--control`, 180056-w1): the refusal is the base game's, not the mod's. AI civs bought ships in the 0.9.0 test games (for example 31 Galleys and 97 Fleet Commanders in the runs of 2026-12-06 and 07). `CAExpect=refused` expects the refusal (not run yet: both runs above are the default form, which reports FAIL on the refusal).

## make_save_090.js

[make_save_090.js](../../generator/scenarios/make_save_090.js)

**Setup.** Tonga; `--disable-rule traitlock`

Not a test (not in the list): makes `CA_UPD090_AQ` for `update_090.js` with the rules of 0.9.0 for the Fleet Commander. Its checks: the trait lock is in the data, an Antiquity warship can be trained (a coastal capital), and after the Exploration Breakthrough and Astronomy the Fleet Commander is still refused. Then it saves. Passed: 20261215-172344-w1.

## make_save_0100.js

[make_save_0100.js](../../generator/scenarios/make_save_0100.js)

**Setup.** Tonga, the Exploration world; `--disable-rule worlddelete`

Makes `CA_UPD0100_EX` for `update_0100.js` with the rules of 0.10.0 for the Modern commanders. In the list, as the entry before `update_0100.js`. Its checks: no commander type in the data, the Modern Breakthrough, Flight and Mobilization granted, an Airfield bought, and no Aerodrome Commander after a turn. Then it saves. Passed: 20261218-191534-w1.

## make_save_0110.js

[make_save_0110.js](../../generator/scenarios/make_save_0110.js)

**Setup.** Tonga, the Antiquity world or the Exploration world; `--disable-rule futurenode --disable-rule aircraft`

Makes `CA_UPD0110_AQ` or `CA_UPD0110_EX` for `update_0110.js` with the rules of 0.11.0 for Future nodes and aircraft. In the list, as the entry before each. Its checks: the Modern Future nodes and no air class in the data, the Modern Future Tech and Future Civic completed once each by research and in progress again, at least 8 points left in the age, and two aircraft in the Aerodrome Commander. Then it saves. Passed: 20261227-145452-w2 (Antiquity), 150325-w3 (Exploration).

## make_save_051.js

[make_save_051.js](../../generator/scenarios/make_save_051.js)

**Setup.** the old-rules build

Not a test (not in the list): makes `CA_UPD051_AQ` for `update_051.js` with a build that has the rules of 0.5.1 (`--age-points 12 --fast-test 0.01 --disable-rule mastery`, or the v0.5.1 test build), Marathon.

## probe_disable.js and probe_disable_gate.js

[probe_disable.js](../../generator/scenarios/probe_disable.js) · [probe_disable_gate.js](../../generator/scenarios/probe_disable_gate.js)

**Setup.** `--probe disable`, `--probe disable_gate`

Probes (not in the list): which form of the disable effect works.

## make_save_040.js

[make_save_040.js](../../generator/scenarios/make_save_040.js)

**Setup.** the v0.4.0 build

Not a test (not in the list): makes `CA_UPD040_AQ` for `update_040.js` with the v0.4.0 test build (`git worktree add <dir> v0.4.0`, then that tree's `build_mod.py --install --checks --age-points 8` with the worker's folders). `--probe attach` (a `GameModifiers` unlock of Spherical Earth) was read with `live.py eval` in the same save.

## Waiting for game state

In the release set 20261101-191259 (6 games at once), `meet_distant.js` failed one setup check (run
20261101-200105-w1): the game created the ship after the fixed 2-second wait, so the check found no ship.
The ship was in place for the control step, and the 4 checks of the rule passed. Three other scenarios had
the same fixed waits. Now `caLive.createUnitAndWait` (it waits up to 15 seconds for the new unit) and
`caLive.waitFor` (it polls a condition for up to 15 seconds), in `checks/ca-live.js`, replace the fixed waits
after a unit creation in `meet_distant.js`, `ocean_damage.js`, `deep_ocean_turn.js` and
`upgrade_across_ages.js`, after the move in `deep_ocean_turn.js`, and after the upgrade in
`upgrade_across_ages.js`. The 4 scenarios passed with these changes in one worker, with no other game
(`build/scenarios/20261102-094405-w1-all.md`: 4 of 4, all 23 checks). At the time of that November 2 run, those four updated scenarios had only been checked in isolation. Later parallel release-set results are recorded [by version](../releases.md).

## Negative controls

A control is good when the scenario fails without the rule for the expected reason, and its setup and the other checks still pass. Each entry says what happened on the named build.

### `build_mod.py --disable-rule 2i --disable-rule meet --disable-rule 6b`, then `live.py all`

All 4 scenarios of that time failed for the right reason: the base unit mapped to the unique unit and was not disabled after the gate (and the in-game `REPLACE` check failed), the distant civ was not met, and no damage after the gate (set 20261031-132430 to 132623).

### `iterate.py --disable-rule civic-gate` (the 0.2.1 dead end again), 130 turns

`BANK` failed for all 6 civs (culture banks of 22 to 47 turns of yield, growing), and `CIVICGATE` failed (20261031-132723).

### `GOV-AGE` on the records of earlier runs

Failed on every run before the government fix (for example 20261029-202958, 20261031-125020).

### Rule 2i's first form (`PermanentlyDisabled`, not permanent)

Failed in the game (20261031-121009: Merchants after the gate); the probe showed why.

### `build_mod.py --disable-rule oldres`, then `old_resources.js`

Failed for the right reason: the assigned Hides gave nothing, and both controls passed (20261107-142621-w1). Game 1.5.1, with the changed scenario: failed for the right reason (Hides unassigned lost nothing; both controls passed; 20261110-152516-w4). The first form of the change measured from before the Camp was built again and passed here too (+1 Production without the rule, +4 with it; 20261110-152409-w4), so it was changed. With the setup of 2026-12-07 (Hides on a Camp that the setup makes): the test check failed (20261207-020327-w1).

### `build_mod.py --disable-rule worldproj`, then `world_projects.js` in both worlds (branch with rule 2k only)

Failed for the right reason: in the Antiquity world a civ could start Heliocentric Model and Invent Calculus (20261107-145209-w1), and in the Exploration world Chart the Stars and Spherical Earth (20261107-145247-w1); the controls passed. Since rule 2l those projects are achievements; the final projects are tested by `project_achievements.js` (Crewed Space Flight Prep and Break the Sound Barrier in the Exploration world), and its negative control (20261107-182915-w1) fails on both.

### `build_mod.py --age-points 8 --disable-rule achieve --disable-rule worldproj`, then `project_achievements.js` (4 phases) and `project_tags_load.js`

With Break the Sound Barrier final: 11 test checks of `project_achievements.js` failed for the right reason (also: Break the Sound Barrier could be started in the Exploration world, Trans-Oceanic Flight left no tag) and all controls passed, including Break the Sound Barrier and its triumph in the Modern world (20261107-182915-w1); 5 checks of `project_tags_load.js` failed (no tags, projects open, no triumph from tags, Break the Sound Barrier open; 20261107-183204-w1). Before that change, 11 of 28 checks failed (10 test checks and the Break the Sound Barrier tag check) and all controls passed (20261107-174511-w1): tags 0 everywhere; the projects could be started again in each later world; no triumph at world start; Prep could be started in the Exploration world. An earlier run of this control (20261107-173958-w1) also failed the two Modern controls: at Modern turn 1 no Modern project could be started in that game. It did not happen again (3 later runs), and the diagnostics added since (capital, buildings, tech depth, failure reasons) would show the cause.

### `build_mod.py --disable-rule religion` (with `--age-points 8` for `religion_modern.js`), then the three rule 2m scenarios

Each failed for the right reason, and its controls passed: the Missionary could be trained and bought in the Antiquity world (20261107-205343-w1); it stayed at the Modern load and could be trained and bought in the Modern world (20261107-205801-w1); a civ behind its tech Breakthrough could not train it in the Exploration world (20261107-204325-w1).

### PROJECT REPEAT (`iterate.py`, CityBuildQueue: a once-per-player project completed twice by one civ)

Failed on three 0.4.0 runs, re-analyzed with the check on 2026-11-07 (`REANALYSIS.md` of 20261101-150859-w2, 20261101-155738-w1 and 20261101-002719: 6 to 11 repeats each, up to 3 completions of Chart the Stars by one civ); passed on rule 2l's 3-world run (20261107-173221-w2: 21 completions, none twice; civs 1 to 3 changed civ at both transitions).

### `build_mod.py --disable-rule mastery` (with the build options of each scenario), then the rule 2n scenarios

`mastery_unlocks.js`, test entry: the three tests failed for the right reason and the 12 other checks passed: the mastered Currency's specialist cap did not come back (change +0, control +1), the ships took deep-ocean damage (Cog 30), and the Cog stopped on the first deep-ocean plot (20261111-144620-w1). `mastery_census.js`, `CAMaster=1`: after each transition all 16 covered rows were not active, and the value checks failed (specialist cap 1 and 3 instead of 6 and 8; tradition slots 2 and 3 instead of 4 and 5) (20261111-145439-w1). Controls on the same build: `mastery_unlocks.js` at depth 1 passed (20261111-145002-w1), and `mastery_census.js` with `CAMaster=0` passed with the same values (20261111-145631-w1): a node at the row's depth keeps its modifiers, also one granted by debug. Earlier forms of these scenarios gave the same results (20261111-132443-w1, 134558-w1, 132017-w1, 134750-w1). The first reproduction, on the unchanged 0.5.1 rules: 20261111-114432-w1 and 20261111-120817-w1.

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule army`, then `army_transition.js` (both entries)

Failed for the right reason: the army and the fleet came back empty, and the controls passed (20261124-224407-w1, an earlier form of the code; 20261124-233142-w1 and 233300-w1; on the final code 20261124-234308-w1, where the unit count check passed: the 0.6.0 behavior made no extra unit and lost none). The `iterate.py` army report on the logs (2026-11-24): `ARMY FAIL` for all 9 commanders of 6 civs in 224407-w1 (20 packed units, 0 back) and for 234308-w1 (0 of 4); no FAIL for the passing runs 224126-w1 (20 of 20) and 233907-w1 (4 of 4).

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule inventory`, then the unit inventory scenarios

The transition script does not use the age-end record (the shadow plan alone). Each failed for the right reason: `inventory_store.js` found the counts not cleared and slot 0's classes not the record's (20261206-232501-w1; also 221802-w1); `inventory_restore.js` made no unit for the recorded extra (232609-w1; also 222050-w1); `army_transition.js` with Rome's packed Legions, without Bronze Working, gave Warriors in place of the Legions (232325-w1). With Bronze Working the shadow plan also gives Legions (234145-w1 passed), so that entry is not a control of the inventory.

A whole game on this build (`iterate.py --disable-rule inventory`, the transition suite, 20261207-021005-w2) shows the shadow plan alone, as in multiplayer: no unit lost or extra by class; a lost Legatus stayed lost (`KNOWN LIMIT (U-UNIQUE-COMMANDER)`). Its INVENTORY FAIL lines were a check error (the check did not know a rule-off build; fixed, the report now says "rule off in this build").

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule invconvert`, then `inventory_convert.js` (`CAExpect=first`)

After a civ change, only a kept unit of the same type counts against the record, as in 0.9.0. Both lost units came back as Heavy Archers, the first recorded type's conversion: the control form `CAExpect=first` expects that and passed (20261216-153007-w1). The regression run that found it: 20261216-141459-w5.

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule promoretry`, then `commander_promos.js` (`CAPromoRetry=1 CAExpect=cleared`)

A promotion call that the game refuses with no reason clears the slot, as in 0.9.0. The test hook refused the local turn's first call; the scenario's next call then applied nothing: the control form expects that and passed (20261216-154217-w1). The run that found it: 20261216-150406-w1 (a call 1 s before the interface's startup).

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule cmdpromo`, then `commander_promos.js`

A restored commander gets no level, XP or promotions, and every slot is cleared. The test form failed on the hook's commander: level and promotions missing (20261207-023421-w1). The control form `CAExpect=none` expects exactly that and passed (023258-w1), so a broken rule (which also gives level 0) is told apart from the control build.

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule worldsys`, then `world_system.js` (`CAExpect=again`)

Every world's victory point rows count again at each load, as in 0.8.0. Literacy got a second entry of +2 with the age Exploration (20261207-011941-w1, 012901-w1). These reports say FAIL because of the treasure-fleet steps of that form, which were removed (see [world_system.js](#world_systemjs)); the victory point steps gave the expected result.

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule shadowplot`, then `army_transition.js` (`CAPack=MEDJAY+SLINGER CANoInventory=1`)

The 0.8.0 shadow count, with the inventory off: the packed Medjay is lost, 3 land military units instead of 4 (20261206-233000-w1; also 222442-w1).

### `build_mod.py --age-points 8 --fast-test 0.01 --disable-rule dlccopy`, then the rule 2o scenarios

No DLC content of other ages is copied (as 0.8.0). These controls ran on the branch of the DLC copies, before the unit inventory was merged. On the merged build the inventory can make the units that the copies would keep, so the count test of `dlc_units_transition.js` may pass there: build that control with `--disable-rule dlccopy --disable-rule shadowplot --disable-rule inventory`. `dlc_wonder_world.js` failed for the right reason: no Battersea row in the Exploration world, and the Mausoleum needed an unlock; phase 2 passed as before (20261206-230040-w1). `dlc_units_transition.js` (Bulgaria) failed: the Boyar types were not in the Modern data, and 6 land military units came back for 3 (20261206-233812-w1; also 230449-w1). `dlc_node_depth.js` with `CAExpect=lost` passed as its control form must: Iron Working's max depth was 1 in the Exploration world, and the mastered node was reset to depth 0 (20261206-233658-w1). A whole Time-Tested game on main with the Gauls DLC in use lost one tech for 4 civs at the Exploration load (`CONTINUITY FAIL`, 20261206-223345-w3); the same suite with the copies passed (225302-w3).

### `build_mod.py --disable-rule traitlock`, then `fleet_commander.js` (`CAExpect=blocked`)

The Fleet Commander keeps its Antiquity trait lock, as in 0.9.0: after the Exploration Breakthrough and Astronomy it is still refused (20261215-121718-w1, passed as `CAExpect=blocked`). The default form failed on the 0.9.0 build for the same reason (20261215-101623-w1). `update_090.js` on this build
failed too (20261215-172428-w1): a civ that got Astronomy before the update still cannot train the Fleet Commander.

### `build_mod.py --disable-rule worlddelete`, then `modern_commanders.js` (`CAExpect=blocked`)

The three commander types are not in the Exploration world, as in 0.10.0: after the Modern Breakthrough, Flight and Mobilization neither commander can be trained, and the bought Airfield gives no Aerodrome Commander (20261218-191105-w1, passed as `CAExpect=blocked`). The build's check `named_absent_types` names all three types in the Antiquity and Exploration worlds on this build (printed, not fatal); on the normal build it stops the build.

### `build_mod.py --disable-rule aqsync`, then `aq_syncretism.js` and `aq_syncretism_load.js` (`CAExpect=blocked`)

The Antiquity Syncretism is not gated, as in 0.10.0. In the Exploration world, Rome gets a legacy-civ choice from it (20261218-220539-w1, passed as `CAExpect=blocked`). After the Exploration transition, America (Persistence) gets a choice again from the Antiquity Syncretism that it completed and used in the Antiquity world (220614-w1, passed as `CAExpect=blocked`).

### `build_mod.py --age-points 5 --fast-test 0.01 --disable-rule aircraft`, then `aircraft_transition.js` (`CAExpect=capital`)

No air class in the transition tables, as in 0.11.0. After the Modern transition all six aircraft are on the capital's plot and the three commanders are empty (20261227-130513-w1, passed as `CAExpect=capital`). The default form failed on this build for the same reason (130656-w1).

### `build_mod.py --age-points 40 --fast-test 0.001 --disable-rule futurenode`, then `future_replay.js` (`CAExpect=replay`) and `update_0110.js`

The Modern Future nodes are in every world, as in 0.11.0. Each completion adds 10 points of age progress in the earlier world. The next world starts at 21 points in place of 1, and the attribute points are given again: from the Antiquity world 20261227-124503-w1, from the Exploration world 131224-w3, where the Modern load also gives the Modern victory points (3 and 10). Both passed as `CAExpect=replay`. `update_0110.js` with `CA_UPD0110_EX` failed as it must (145741-w5): both items completed before the update were applied again, and the Modern world started at 21 points, with 3 more attribute points and the Modern victory points (3 and 10).

### `build_mod.py --age-points 5 --fast-test 0.01 --disable-rule squadronbase` (or `squadronplot`), then `aircraft_transition.js` (`CASquadron=1`, or `2`)

Not controls of the rule but its two edge cases; see [aircraft_transition.js](#aircraft_transitionjs).

### `build_mod.py --disable-rule 6d`, then `distant_land.js` (`CAExpect=blocked`) and `distant_transition.js`

The base game's block returns, and it is the player's report: the Scout, Settler and Merchant stay on the water next to Distant Lands land, also with full moves on the next turn (`canStart(MOVE_TO)` says yes; passed as `CAExpect=blocked`, 20261203-233742-w1; first seen on the rules before 6d, 20261203-203600-w1). `distant_transition.js` failed for the right reason: a Settler on Distant Lands land could not found a town ("This Unit has no valid constructions for this location"; 20261203-234333-w1).

### `build_mod.py --disable-rule 6c`, then `ocean_land.js` (`CAPath=modern`)

Failed for the right reason, and it is the player's report: with the Modern Breakthrough, the Scout stayed on the coast in the Antiquity world (it was embarked, and `canStart(MOVE_TO)` said yes); the control passed (20261124-220833-w1). With the extended scenario all three crossing tests failed (the new Scout, the Scout made before the grant, the Settler), and the control passed (20261124-232009-w1).

### Mastery alternatives

Forms of rule 2n that were probed and not used (2026-11-11; the probe builds are gone from `build_mod.py`):

- A copy of the modifier on every major civ (`TraitModifiers`) with the owner requirement "has completed the node", and
  the unlock row removed: it kept Shipbuilding's protection across a transition in a new game (20261111-121338-w1), but
  it did not attach when a save of the old rules loaded (20261111-121754-w1: the ships still took damage). A tech
  researched after an update would then give nothing until the next world.
- The settlement cap as an additive effect (a copy that stops at the mastery, and a hidden copy at depth 2): the copies
  were active, but the cap then rose at each transition for mastered nodes too (20261111-130702-w1: +8 per transition
  with 8 cap unlocks attached again). The engine carries the cap (U-CAP-AGAIN), so rule 2n leaves these rows.
