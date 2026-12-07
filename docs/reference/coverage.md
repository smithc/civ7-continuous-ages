# Coverage by design goal and rule

[Documentation home](../../README.md#documentation)

Evidence: **strong** = engine state, a log, or a scenario assertion that fails the test; **weak** =
reported only, or it depends on the AI; **none** = no check. The generator records checks for numbered SQL rules in [`RULE_PROOFS`](../../generator/build_mod.py). The table documents their strength and gaps.

| Goal or rule | Check | Evidence |
| --- | --- | --- |
| G1 continuity: techs, civics, policies, traditions, buildings, units kept | `STATE`/`AGEEND`/`CIVICS`/`POLICIES`, `RELOADUNITS`, `RELOADCONS` (CONTINUITY, LOST, DUPLICATE FAIL) | strong |
| G1: no city becomes a town, no gold or influence cap, old resources stay | `AGEEND` against `RELOAD` (cities, towns, gold, influence) and `RESOURCES` against `RELOADRES` (plots per resource type; the Exploration transition's treasure resources on islands are allowed), before any civ plays (CITY, GOLD CAP, INFLUENCE CAP, RESOURCE FAIL) | strong once a run has the new records |
| G2 own age, G3 snowball | civ age against world age table; production by native age; `gate_content.js` | strong for the gate itself; weak for the AI's use (fast test only) |
| G4 world systems wait for the world | `TRANSITION` count with `--expect-transitions N` (FAIL); legacies of a later age than their world, from `Player_Legacies.csv` (LEGACY FAIL) | strong for the count; weak for legacies (the world is read from the turn numbers); legacy path scores, crises, treasure fleets: none |
| G5 no content before its time (techs, civics, units, buildings, purchases, transition units, abilities, civic trees) | PLAYER, CIVICGATE, TECHGATE, production and purchase leaks (judged up to the age-end record), GATEMODS (FAIL); `gate_content.js`, `rule_2i.js`. Except a town's tagged purchase: known limit U-TOWN-PURCHASE, listed, not a failure (`town_purchase.js`) | strong |
| G6 both yields matter: no civic or tech dead end, no hidden bank growing | CIVICGATE and TECHGATE stuck (refused at two checks in a row with prereqs and gate done: FAIL); `BANK` (a bank growing at 3 checks in a row: FAIL) | strong |
| G7 robust to patches | build validation; DLC sets (`check_dlc_sets`: no DLC, all DLC, each DLC alone, linked DLC pairs, offline); transition anchors; `RULE_PROOFS` | strong; DLC content of earlier ages: an open check; no game without DLC played |
| Rule 2i (unique units do not block base units) | `rule_2i.js`; production log "base after gate" (FAIL); `REPLACE` getBuildUnit (FAIL); a kept base unit converted to a rule-2i unique unit at a transition (LEAK FAIL) | strong |
| Distant Lands meeting (rule 6d; rule 5's flag with the block on) | `meet_distant.js` (both builds) | strong |
| Rule 6 deep ocean ends the turn until Shipbuilding | `deep_ocean_turn.js` | strong |
| Rule 6b deep-ocean damage | `ocean_damage.js`; `ocean_cross_world.js` (Shipbuilding researched in the Antiquity world, both worlds) | strong |
| G1: units packed in a commander stay packed | `army_transition.js` (an army through the Exploration transition; an army and a fleet through the Modern transition); `ARMIES` records in whole games (ARMY FAIL when a commander holds fewer units after the unit step than the packed-unit shadows on its plot) | strong: in the 13 whole games of the set 20261125-032604, 58 packed AI units came back into their armies, none missed (the sets before found 11 misses and 2 wrong classes, fixed in 939207f and 9e00cf3). The 0.8.0 release set later found a [converted Knight outside its army](investigations.md#converted-knight). Which unit goes back: a stronger packed unit before a weaker garrison of the same class (`army_transition.js`, garrison entry); between units of the same cost the game gives no way to choose (U-ARMY-GARRISON) |
| Rule 6c land units on deep ocean in the Antiquity world | `ocean_land.js` (Modern Breakthrough, Shipbuilding mastered; the Exploration world as the reference) | strong |
| Rule 6d: the Distant Lands are reachable in the Antiquity world (landing, settling, meeting); the town is kept through the transition | `distant_land.js`, `distant_transition.js` (with `--disable-rule 6d` as the control) | strong |
| Rule 6d: the AI's Distant Lands rows load and the AI picks the operation up in the Antiquity world | Report section "Distant Lands (rule 6d)": the world setting as the game has it (SNAPSHOT `dlBlock`); DISTANT AI FAIL when, in a new game with the setting off and 10 or more Antiquity turns, no AI civ starts the operation (caught a build without its AllowedOperations row: 20261203-233048-w2, `REANALYSIS.md`); settlements in a civ's own Distant Lands per world age, and any of a civ behind its gate (informational) | strong that the rows load; weak for colonies (in the Antiquity world the AI settled there only in games with fast research; whether it gets its ships and Settler is not checked) |
| The age banner's position option | `banner_position.js` (each position, hidden, the option's calls, local storage, a new game process) | strong for the banner and the stored choice; the Options screen itself: a DOM check by hand |
| Rule 2g upgrades across ages | `upgrade_across_ages.js` | strong |
| Rule 2n a mastered node keeps its depth-1 modifiers across a transition | `mastery_unlocks.js` (normal research: specialist cap, deep-ocean protection); `mastery_census.js` (every row on the joined trees, both transitions, active copy by depth; values of specialist cap and tradition slots); `update_051.js` (a game saved with 0.5.1); the build stops on an effect it does not know or a row left at risk | strong for slot 0: the values of specialist cap, tradition slots, deep-ocean protection and the move across deep ocean; "the right copy is active" for 17 rows; the icons of the copies. Weak: the value of the other effects (pantheon, flanking, archaeology, victory point trackers): only "the copy is active"; and "an on/off effect attached twice does no harm" is tested for the deep-ocean protection only. None: the 5 to 7 rows per world on civ trees (the same form, not run in a game; among them the combat bonus of the Pirate Republic civic); AI civs in a scenario (whole games: the regression set) |
| Rule 2k final projects stay with their world age | `project_achievements.js`: Crewed Space Flight Prep and Break the Sound Barrier blocked in the Exploration world and open in the Modern world, Break the Sound Barrier's triumph by the base game's rule; `project_tags_load.js`: still blocked after a load in a new process; the build report lists the finals and their reason; the build stops if an effect unlocks one | strong for Prep and Break the Sound Barrier; Launch Rocket and Operation Ivy (a completed legacy path, a wonder): build report only |
| Rule 2m religious units only in the Exploration world | `religious_units.js`, `religion_modern.js`, `religion_lagging.js`; RELOADUNITS names rule 2m removals at the load into a world that does not define the unit (any other religious unit gone still fails) | strong for the Missionary; the unique religious units (Kahuna, Pedanda, Hoceepkileni) follow the same rows (build report), not tested in the game |
| Rule 2l achievement projects: any world, once per game, triumph reads the tag | `project_achievements.js` (two transitions, a load in the game); `project_tags_load.js` (a new game process); `world_projects.js` (both worlds); PROJECT REPEAT in whole games; `update_040.js` (a game updated from 0.4.0); the build stops if a check cannot be rewritten | strong for slot 0: the tag across a load, a new process and two transitions; the Antiquity and Exploration triumphs at world start and in their own world; Modern achievements (Launch Satellite in the Exploration world; Trans-Oceanic Flight's tag into the Modern world). Weak: the AI's triumphs from tags (no AI built a project early in 20261107-173221-w2); a tag kept through a civ change (no repeats by civs that changed civ). Build report only: the legacy card `CARD_AT_MO_SCIENTIFIC_4` reads "done" (no script can choose a legacy card; the same "done" sets are proven by the triumphs). None: the Race triumph set (an open check) |
| Rule 2j kept resources keep their effects | `old_resources.js` (one resource, Hides, in the Exploration world); the build report lists each kept resource with its effects and text source | strong for the effect in the Exploration world (games 1.5.0 and 1.5.1, each with its negative control); the Modern world and the tooltip text: build report only |
| Rule 3 governments of the world age | `GOV-AGE` (FAIL) | strong |
| Rule 5e abilities after the gate; 5f card grants arrive | reported at the reload | weak |
| Catch-up Research costs | `CATCHUP`: research speed against the base cost, median per node group (FAIL outside 0.85 to 1.20 of the expected 2x, 1.5x or 1x) | strong in a run through a transition; from a save: not judged (no base cost) |
| The civ age banner shows the civ's own age | banner text against the player's PLAYER records (two mismatches in a row: FAIL) | weak: autoplay hides the banner, so it is compared once after each load |
| Civic tree screen layout | `ui_test.py`: line joints, hover highlight, a view with nothing recorded (FAIL) | strong (run by hand) |
| The human's transition screens (civ selection, government, legacy cards) | none: a script cannot reach them (see [Live tests](../testing.md#live-tests)) | none: needs a person |

Gaps to close next, most important first:

1. **The human's transition screens** need a person (see above).
2. **G4**: the legacy path scores are in no log; a check record of each civ's legacy path scores would
   show a later age's path that scores early. Crises and treasure fleets have no check.
3. **Rules 5e and 5f, positive side**: a scenario that grants a gate and checks that a later civ's ability
   turns on, and that a legacy card's node arrives.
4. **Checks that have not failed in the game yet**: the G1 reset checks (a negative control would keep the
   base game's `capGold` or city-to-town step), `TECHGATE` and the banner comparison (each failed on test
   input only; none failed in the 9 games of 20261031-144559 to 162612). The catch-up table failed in two
   games of that set, from a check bug: the tech and civic Breakthroughs have the same record name, and
   they shared one base cost (20261031-152452, 161244; fixed, both runs then pass on their logs).
5. Open checks in [Known limits](../known-limits.md#open-checks).

The gap list above names the checks and runs of the date it was written. Later results are in the
[release records](../releases.md).
