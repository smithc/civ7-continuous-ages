# Testing: strategy, live tests and coverage

[Documentation home](../README.md#documentation)

The tests must prove the design goals ([Vision](vision.md)), not only that nothing breaks. This page
says which kind of test proves what, how the live (scripted) tests work, what is covered today, and the
rules that keep the tests current. The commands and suites are in [Development](development.md#automated-tests).

## Contents

- [Test layers](#test-layers)
- [Live tests](#live-tests)
- [Scenario tests](#scenario-tests)
- [Negative controls](#negative-controls)
- [Coverage of the design goals](#coverage-of-the-design-goals)
- [Keeping the tests current](#keeping-the-tests-current)

## Test layers

| Layer | Tool | Proves | Use it | Time |
| --- | --- | --- | --- | --- |
| Offline build | `python build_mod.py --checks` (in `generator/`) | The database of each world loads: no load errors, no broken references, no unclassified table; the transition script edits still match the game; every rule names its proof (`RULE_PROOFS`). | After each change. | 20 s |
| AI autoplay | `iterate.py` with a suite in `autoplay/` | Whole games and world transitions: continuity (nothing reset, nothing lost or duplicated), leaks (content before its gate, from the production and purchase logs), civ choice, governments, hidden yield banks, catch-up costs. | After a rule change; all release suites before a release. | 3 to 30 min |
| Live scenario | `live.py` with a file in `scenarios/` | One exact situation that a script sets up and acts on: a rule that the AI rarely exercises, and the positive side of a gate (the civ can use what it opened). | For each rule that depends on an action the AI may not take, and for each player report. | 1 to 2 min |
| Negative control | `build_mod.py --disable-rule NAME` (or `iterate.py --disable-rule NAME`) | That a test fails without its rule (see [below](#negative-controls)). | Once for each new check or scenario. | 1 to 5 min |
| Probe | `build_mod.py --probe NAME`, then a live scenario | One engine question about a game effect, with test modifiers in a test build only. | Before a rule uses an engine feature that the base game uses differently. | 1 min |
| Base-game control | `iterate.py --control` | What the base game does in the same setup: the mod's logging and automation test, none of its data, rules or transition script. Most checks then fail; read the records you need. | When a finding might be base-game behavior. | 5 min an age |
| UI test | `ui_test.py` | The civic tree screen: lines and hover highlight. It fails when a view recorded no line pieces or no hover civics. | After a change to the tree layout. | 2 min |
| Save compatibility | `tools/savecompat.py` and the suite `ContinuousAgesFromSaveCompat.json` | Saves of the previous version load and keep their state. | Before a release ([Releasing](releasing.md#save-compatibility)). | 5 min a save |

Rules for choosing:

- If the proof needs the AI to do something specific (sail deep ocean, meet a civ, train a unit, take
  a civ), write a scenario. Autoplay can show it only by chance: in about 130 runs, no civ past its
  gate ever had more than one unit on deep ocean in the Antiquity world, and no run ever showed an
  upgrade across ages.
- If the proof is about a whole game (continuity through transitions, the AI's own use of the rules),
  use autoplay. A fixed-civ suite (for example `ContinuousAgesTimeTested.json`) makes it repeatable, and
  `ContinuousAgesDefault.json` with `--set MapSeed=N --set GameSeed=N` covers the default setup (random AI
  civs, which can come from any age).
- Engine queries from the UI context answer reliably only for the local player (slot 0 in a live game).
  In autoplay, read the logs (production, purchases, gossip, CSV files) for AI civs. The report marks
  the other queries "NOT RELIABLE".

## Live tests

Use a live scenario when a test needs the player to take a specific action. [How live tests
work](reference/scenarios.md#how-live-tests-work) has the helpers, the engine facts and how to test a
human slot.

## Scenario tests

[Scenarios](reference/scenarios.md#running-the-scenarios) has each scenario by file name. The
[manifest](../generator/scenarios/scenarios.json) lists the entries that `live.py all` runs. Each entry
can have its own settings, and one script can run several times with different controls.

## Negative controls

Run the test without the rule. It must fail for the expected reason, and its control steps must still
pass. [Negative controls](reference/scenarios.md#negative-controls) has the commands, the results and
the approaches that were not used.

When a control build gives the same result as a broken rule (for example no level for a restored commander), give the
scenario a control form that expects the control's result (`CAExpect=none`, `CAExpect=lost`, `CAExpect=again`): the
control build passes that form, and the test form must fail on it. A whole game on a control build reports that the
rule is off and skips the checks of that rule (for example "unit inventory: rule off in this build").

A test game for a player who owns only some DLC: `--dlc-off ID` with `--worker N` turns one DLC off in that worker's
own mod settings ([Tools](reference/tools.md)).

## Coverage of the design goals

[Coverage](reference/coverage.md) shows, for each goal and rule, which check proves it and how strong
the proof is (engine state, an observation, or no check). A build that passes means only that each SQL
rule names its proof. To see if the proof reaches the reported behavior, read the scenario and its
control.

## Keeping the tests current

1. **Each rule names its proof.** `RULE_PROOFS` in `build_mod.py` maps each rule id of the generated SQL (for
   example `2i`, `6b`) to the check or scenario that proves it; the build stops when a rule id has no entry.
   Update the [coverage matrix](reference/coverage.md) in the same commit.
2. **A new check must fail once.** Before a check counts as proof, show that it fails without the rule:
   a control step in the scenario, a negative-control build (`--disable-rule`), a probe, or a run of the
   previous release. Write the run stamp with the result in [Negative controls](reference/scenarios.md#negative-controls).
3. **Each player report becomes a test.** Write the scenario or check before the fix, see it fail, then
   fix. Add it to `scenarios/scenarios.json` so that `live.py all` keeps running it.
4. **Prefer a scenario to waiting for the AI.** If a rule can be shown only when the AI happens to do
   something, it is not covered. Set the situation up.
5. **Before a release**: the offline build, then the release set, `python regression.py run --workers 6`
   (in `generator/`): the live list in three parts at once (`live1` to `live3`), the release suites in [Development](development.md#automated-tests)
   (with `ContinuousAgesDefault.json` on several seeds), and the save compatibility test, on parallel game
   workers ([Parallel games](development.md#parallel-games)).

`python regression.py --list` shows the items of the release set. Write the set's results and the hand
test in the [release record](releases.md) of the version. [Run evidence](reference/tools.md#run-evidence)
says where the raw logs are and what a fresh checkout has. Earlier item counts and changes to the set are
in the [0.6.0 record](releases/0.6.0.md).
