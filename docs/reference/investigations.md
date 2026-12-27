# Open investigations

[Documentation home](../../README.md#documentation)

The open checks of [Known limits](../known-limits.md#open-checks), in full. Each record keeps its
observations, versions, controls and open questions. A result is true for the release and run that it names.

## Converted Knight

**One converted unit not put back into its army (0.8.0 release set).** In the Catch-up +100% suite an AI army
(Maya) had 4 packed `CHEVALER_2`, a unique cavalry of another civ, at the Modern load. The game converted them to
Knights, and the repack put 3 of them back (`ARMY FAIL`; runs 20261204-015742-w4 and 023427-w2, the same each time).
No unit was lost: the fourth Knight stood outside the army. The army code is the same as in 0.7.0; this game only
reaches the case. Probably the same cause as U-ARMY-GARRISON: a moved unit has no id, so the repack cannot tell
which Knight was packed (a loose Chevalier stood next to the army). Not fixed.

## Scouts outside their army

**U-RECON-ARMY (2026-12-27).** In the test games of rules 2s and 2t, the AI civ Maya became Mexico at the Modern load
with 2 to 4 packed Jaguar Slayers. This unit is a combat unit that replaces the Scout. The game removed the packed ones,
and the unit step made each again as a Scout, the new civ's type. A Scout is a civilian unit
(`FORMATION_CLASS_CIVILIAN`). The game packed one Scout into the army and refused the others ("pack failed":
20261227-125402-w3, 133412-w2). They stay on the map. That an army takes only one civilian unit is inferred from these
runs. `iterate.py` names this case as a known limit and not as an ARMY FAIL.

## Modern first-turn projects

**No project on the first turn of the Modern world (game 1.5.1.41).** In `project_achievements.js` the capital could
start no project on the Modern world's first turn, and the game gave no reason, in 2 of 3 runs (20261124-213628-w1,
20261125-004159-w1; it could in 20261124-215612-w1 and in all 7 runs on game 1.5.1.32). On the next turn it can.
Whether the base game does the same is not known (not run with `--control`). The scenario now asks on the next turn.

## One-time grants

**One-time grants of a tech or civic at each world load (found with rule 2n, 2026-11-11).** At a world load the game
attaches again the modifier unlocks of each node's current depth (that is how U-CAP-AGAIN adds settlement cap again).
Many unlocks are grants, on nodes with and without a mastery: free units (a Merchant from Code of Laws, an Army
Commander from Discipline), great works (a Codex or Relic from 16 masteries), victory points (15 unlocks, for example
the science points of Shipbuilding's mastery and of Social Class), one population (Urbanization). Not known: does a
civ get such a grant again at each transition? One indication against it for units: in the census run
20261111-134323-w1, slot 0 had Code of Laws at its first level and one Merchant at both loads (`RELOADUNITS`), so the
first load gave no second Merchant. The unit grants are "run once" modifiers. The victory point unlocks are not (as
the settlement cap unlock is not). Rule 2n leaves all grants as they are.

The victory points do repeat (2026-12-06, from saves): the Modern test saves of 0.3.0 to 0.7.0 hold Literacy's entry
three times per civ (its Antiquity turn, turn 1 of the Exploration world, turn 1 of the Modern world), and the
mastered Exploration techs twice (the victory point entries of each civ in the save). Rule 2p (0.9.0) gates these rows to the
node's own world age ([World systems](mechanics.md#world-systems)).

A repeatable node gives run-once grants again too (2026-12-27): without rule 2s the attribute points of Future Tech and
Future Civic, which are run-once modifiers, came again at the Modern load (20261227-131224-w3; for an AI civ in a whole
game of the 0.10.0 set, 20261217-010943-w5). The run-once Artifact of the Future Civic was logged only once in that run.
`iterate.py` now fails a run that gives a Future item's point again. Still open: whether a run-once grant of a node
that is not repeatable (a unit, a great work) is given again at a load.

## Settlement cap

**The settlement cap at a transition (U-CAP-AGAIN): a decision and a fix.** The limit is in every version, and whole
games show +2 to +5 and +5 to +10 per civ at the two transitions (see [Engine limits](../known-limits.md#engine-limits)). Open: does the
mod want it (it was not designed), which sources add to it (only tree unlocks were varied), and how to stop an unlock
from being attached again (not looked for yet).

## Mastery values

Some modifier values and civ-tree cases have partial coverage.

**Rule 2n: effects with no value test.** The scenarios read the value of specialist cap, tradition slots, deep-ocean
protection and "deep ocean does not end the move". For the other kept effects on the joined trees (pantheon, unit
flanking, archaeology, victory point trackers) the census shows only that the copy is active. For an on/off effect the original and the copy are both attached in the world of the mastery;
that this does no harm is tested for the deep-ocean protection only. The 5 to 7 rows per world on civ trees (among
them the Pirate Republic combat bonus) were not run in a game. Also not run: a game without the DLC of such a civ
tree (Assyria, Pirate Republic). The mod then still defines the copies, and a copy's requirement names a tech or
civic that the game does not load; the offline check loads every DLC set with no issue, and no unlock names such a
copy. The copies are made at build time from the game's data, as all content of other ages is. Since 0.9.0 the rows
for DLC nodes that rule 2o copies into other worlds load only with their DLC; the rows in the DLC's own world are as
before (0.8.0 saves name them).

## AI after debug grants

**A crash when the AI plays a civ with many granted nodes (2026-11-11).** In `mastery_census.js`, slot 0 had every
node of rule 2n's rows by debug grants (also Modern nodes, without their prerequisites). When the AI then played slot
0 in the Exploration world, the game crashed as the civ completed a node (20261111-125357-w1; the same without rule
2n, 20261111-125845-w1; dumps `2D65EF71DECAD46316` and `716F0AD5685EBDA716`: an access violation under "Progression
Tree Node Depth Unlocked", "Attaching Modifier", in a function that reads `UnlockConfigurationValues` and names
`EndAgeNextTurn` and `AgeOver`). A third run with `--set CAAuto=1` logged the research in progress (20261111-135548-w1,
dump `FCE73B4B68DD7C4B16`): at the crash slot 0 was about to complete the Modern **Future Civic** (its only
prerequisite is Hegemony, which the census grants). Future Civic unlocks `MOD_MO_FUTURE_CIVIC_AGE_PROGRESS`
(`EFFECT_PLAYER_ADJUST_AGE_PROGRESS`). Two direct tests did not crash: slot 0, played by the script and not by the
AI, researched Future Civic in the Exploration world with Hegemony granted. With the normal age length it completed,
the age progress rose by 10 points, and the game played 23 more turns (20261111-140040-w1); with a 12-point age it
completed and the age ended in its normal way (20261111-140352-w1). So far the crash needs the AI in the human slot
with the census grants, which is a test condition. The cause is not known. Since rule 2s (0.12.0) the Antiquity
and Exploration worlds have their own Future Civic without age progress; the census was not run again with it.

## Legacy civ building

**A later-age legacy civ's unique building before the civ's Breakthrough (regression 2026-11-07).** In the
Time-Tested run 20261107-221556-w6, Inca (played from the Antiquity world, kept its civ into the Modern world, civ
age Exploration) started Mexico's unique building Portal de Mercaderes in the Modern world on turn 18 (LEAK). Its
civic records name Mexico's nodes (`MEXICO_ORIGINS`, `MEXICO_RENAISSANCE`) from the Antiquity world on: most
likely its Antiquity Syncretism gave it Mexico, a Modern civ, as its legacy civ. The building is unlocked by a
civic of Mexico's own tree (`NODE_CIVIC_MO_MEXICO_PLANES_POLITICOS`). Cause not proven; the 0.5.0 rules do not
touch this path (the same suite passed in 0.4.0 with another game). Next: a scenario with a Time-Tested civ and
that legacy choice. The fix of 0.11.0 (below) does not explain this case: the choice came in the Antiquity world,
where the node keeps the base game's grant. Still open.

**A second case: a hole in rule 5j (2026-12-06, not fixed in 0.9.0).** In the default-setup run 20261206-231242-w3
(seed 1001), Hawaii (Jose Rizal, civ age Exploration, civic age Modern, kept its civ) started Siam's unique
improvement Bang in the Modern world on turn 86 at full cost (LEAK FAIL). Siam is one of Jose Rizal's Syncretism
civs, and the improvement's only unlock is a civic of Siam's tree; no other row grants it. Hawaii completed the
Antiquity Test of Time's Syncretism again on Modern turn 22 (its Antiquity tree came back in the Modern world) and
the Modern Syncretism on turn 68. Rule 5j should have blocked both: the first is not in its own world age, the
second needs the Modern tech Breakthrough. Which grant gave Siam, and why the gate let it through, is not known
(likely the first). Other cross-civ unique items in that run have the same route (Iceland's Thing for Rome, Chola's
Kalam for Maurya). The test report's LEAK FAIL is rule 5j's proof, and it is right.

**Cause found (2026-12-17, offline; not fixed in 0.10.0).** Rule 5j gated only the Exploration and Modern
Syncretism nodes (`syncretism_modifiers()` in `build_mod.py` looped over `GATES`). The Antiquity Test of Time tree
comes back in later worlds (rule 5i), and its Syncretism node still unlocks the base `MOD_SYNCRETISM`, which has no
requirement. Two forms: the civ completes the node again in a later world, or the game applies the completed node
again at a transition load (an AI choice on the world's turn 1). Third case, run 20261217-011954-w4 (seed 2002, the
same in 014810-w2): Spain (civ age Exploration) completed the Antiquity Syncretism again on Modern turn 20
(`Game_Gossip.csv`), the game chose infrastructure and then one of 2 civs (`RandCalls.csv`: "Syncretism infra civ
choice"), and Spain started the French Empire's Formal Garden (turns 37, 93) and Salon (turn 70) before its Modern
Breakthrough (turn 97). In a scan of the saved runs since rule 5j, 14 foreign unique starts came from the first form
and 12 from the second. The other foreign unique starts were legal legacy-civ items (Syncretism in its own world,
after the Breakthrough). Not explained: in the turn-36 save of that game, played as a human, the game refused both
buildings to Spain.

**Fix (2026-12-18, in 0.11.0).** Rule 5j gates the Antiquity node too: in the Exploration and Modern
worlds `NODE_CIVIC_AQ_SYNCRETISM_CHOICE` unlocks `CA_MOD_SYNCRETISM_AQ`, a copy that requires the Antiquity world age,
so it gives nothing there, at completion or at a load. The Antiquity world keeps the base game's row. A build check
stops when a re-targeted node still grants the base modifier. Negative control: `--disable-rule aqsync`. The leak
check's `KNOWN LIMIT (Legacy civ building, rule 5j)` of 0.10.0 is removed: a re-analysis of 20261217-014810-w2 (the
0.10.0 build) now shows Spain's three starts as LEAK FAIL. Proven 2026-12-18: `aq_syncretism.js` and
`aq_syncretism_load.js` passed, and both negative controls showed the 0.10.0 behavior
([scenarios](scenarios.md#aq_syncretismjs-and-aq_syncretism_loadjs)). The default seed-2002 game on the fixed build
passed with no leak (20261218-215014-w2), and it shows the fix in whole-game logs: Abbasid (Modern turn 4) and Spain
(Modern turn 30, civ age Exploration until turn 60) completed the Antiquity Syncretism again (`Game_Gossip.csv`), and
no Syncretism civ choice followed (`RandCalls.csv`: choices only on Modern turns 29, 95 and 103, after Modern
Syncretism completions; none on Exploration turn 1). In the 0.10.0 run 014810-w2 a choice followed each such
completion. In later worlds the Antiquity Syncretism civic now costs culture and gives nothing (a known limit; the user
chose not to lock it, 2026-12-18). Not covered: the Antiquity attribute civics done again in a later world may give
their traditions again (not checked).
Up to 0.10.0 the leak check reported the first form as that known limit, and the second form as a LEAK FAIL.

## Race triumph set

**The Race triumph set and rule 2l's tags.** In the default triumph set, a project whose triumph has one winner is
final (Break the Sound Barrier and Operation Ivy), so its race happens in its own world, as in the base game. The Race triumph set
(`LEGACY_SET_RACE`, a setup option) gives every triumph one winner, and its `_RACE` triumphs share their requirement
set with the default triumphs. In such a game, the Antiquity and Exploration science `_RACE` triumphs read the tags:
all civs that built the projects in an earlier world qualify on the same turn, at the world start, and the engine
picks the winner. Not tested (the tests use the default set). A full fix needs rules per setup option, as Catch-up
Research has; until players use the Race set, it stays an open check.

## AI triumphs

**The AI's triumphs from tags (rule 2l).** The engine evaluates the same requirement for every player, and the
scenarios prove it for slot 0. In the 3-world run 20261107-173221-w2 no AI built a project of a later age early, so no
AI triumph from a tag was observed. The game's legacy log (`Player_Legacies.csv`) lists only some triumphs, also in
0.4.0 runs, so it cannot show it.

## Military resource balance

**Balance of kept military resources in the Modern world (rule 2j).** Kept Iron gives its Exploration effect in
the Modern world: +1 Combat Strength for infantry for each Iron, up to +6, for every civ that holds Iron (an empire
resource: no assignment is needed). Kept Salt gives +20% Production towards units. The base game removes Iron
at the Modern transition and Salt at the Exploration transition. Not measured yet. If it is too strong, rule 2j can leave out or limit combat and unit
effects.

## Mirroring civ choice

**An AI civ of a later age took a civ of an earlier age at a transition.** In a game with
Time-Tested civs (iteration 20261031-121009), the AI civ Ming (an Exploration civ played in
Antiquity) took Mississippian, an Antiquity civ, in the Exploration world. The AI mode Mirroring
should switch to a civ of the new age or keep the civ. Not yet compared with the base game; the
mod does not change the civ choice. The test reports it as `CIV CHOICE FAIL`.
