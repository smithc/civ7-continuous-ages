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
the settlement cap unlock is not): they are the likely repeaters. Rule 2n leaves all grants as they are. Next: a
scenario that reads the science points of the next age before and after a transition, with Social Class at its first
level.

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
copy. The copies are made at build time from the game's data, as all content of other ages is.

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
with the census grants, which is a test condition. The cause is not known.

## Legacy civ building

**A later-age legacy civ's unique building before the civ's Breakthrough (regression 2026-11-07).** In the
Time-Tested run 20261107-221556-w6, Inca (played from the Antiquity world, kept its civ into the Modern world, civ
age Exploration) started Mexico's unique building Portal de Mercaderes in the Modern world on turn 18 (LEAK). Its
civic records name Mexico's nodes (`MEXICO_ORIGINS`, `MEXICO_RENAISSANCE`) from the Antiquity world on: most
likely its Antiquity Syncretism gave it Mexico, a Modern civ, as its legacy civ. The building is unlocked by a
civic of Mexico's own tree (`NODE_CIVIC_MO_MEXICO_PLANES_POLITICOS`). Cause not proven; the 0.5.0 rules do not
touch this path (the same suite passed in 0.4.0 with another game). Next: a scenario with a Time-Tested civ and
that legacy choice.

## Packed unique unit

**A unique unit of the previous civ lost at a civ change (regression 2026-11-07).** In the Marathon run
20261107-222452-w2, Abbasid changed to Qajar at the Modern load (civ age Exploration). Its one Mamluk was removed,
and the game left no shadow for it, so the mod's shadow step made no replacement (`LOST UNITS FAIL`, one
cavalry). In earlier runs Mamluks were converted to Coursers one for one. Cause not known (perhaps a unit in an
army); up to 0.6.0 the transition script did not change since 0.4.0.

**Reproduced on 2026-11-24 (game 1.5.1.41), cause narrowed:** the trigger is a unique unit of the previous civ that
is packed in an army when the civ changes. `army_transition.js --set CAPack=MEDJAY+SLINGER` (Egypt to Hawaii): the
game removed the packed Medjay instead of converting it to a Warrior, and slot 0 had 4 land military units instead
of 5 (run 20261124-232601-w1; the same with the 0.6.0 behavior, `--disable-rule army`: 20261124-231354-w1). With the
Medjays outside the army, both became Warriors and nothing was lost (232351-w1). The removed unit leaves a shadow in
the army, but the shadow step's double count of the base type (Warrior) takes it, so no replacement is made. A fix
needs the shadow step to match shadows to units by plot: a converted unit leaves two map shadows on its own plot,
and a packed unit only its shadow in the army (`ARMIES` records of 20261124-232919-w1 and 224126-w1). Not fixed in
0.7.0.

A second case on game 1.5.1 (0.5.1 regression, run 20261110-141728-w6, seed 2002): Mongolia changed to Qajar at
the Modern load (civ age Modern). Its one Keshig was removed with no replacement (`LOST UNITS FAIL`, one cavalry).
At the same load the game converted its 4 Cuirassiers to Qajar's Ghilman. Both cases are a change to Qajar, and
both `SHADOWS` records have `made` 0, no `unmatched` shadow and `otherTag` 1. So the game did leave a shadow, and
a kept unit took it. A likely cause (not proven): `caDoubleShadowTypes` counts two shadows for each unit of a
unique type of the new civ, but a Ghilman that was a Cuirassier before the load left only one shadow. The 4
Ghilman then take 8 cavalry shadows (`keptBy` cavalry 10 = 4 x 2 + Knight + Lancer), the Keshig's shadow among
them. Next: a scenario with a civ that changes to Qajar while it holds Cuirassiers and a unique unit of its old civ.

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

## U-TOT-SHADOW

**Extra units from legacy-civ unique units (U-TOT-SHADOW).** A civ that keeps its civ can adopt a
"legacy" civ of the new age with the Test of Time civic Syncretism (`MOD_SYNCRETISM`,
`EFFECT_PLAYER_GRANT_SYNCRETIC_CHOICE`), with that civ's traits (`LegacyCivilizationTraits`), and
can build that civ's unique units (rule 5j: after the civ's Breakthrough tech). New in version
0.3.0: up to 0.2.1 the Test of Time tree was locked, so no civ got a legacy civ. At the
next load the game converts those units to their base types and leaves two shadows for each. The
mod's shadow step counts two shadows only for the unique units of the civ's own civs, so the extra
shadows make new units. Iteration 20261029-150344: Rome (legacy Norman), 17 Chevaliers, then 15
converted and 17 Swordsmen made (retagged to Rome's infantry class). Iteration 20261029-152811:
Egypt (legacy Majapahit), 7 Cetbang converted to Cogs, and 6 Cogs made. A civ of a later age played
from the start (Time-Tested) has the Antiquity Test of Time tree, so it can also take an Antiquity
legacy civ: iteration 20261031-125020, Inca (legacy Mississippian), 4 Burning Arrows converted to
Archers and 4 Warakaq made. Such a Time-Tested civ can then change civ at the transition and has
the same extra shadows: iteration 20261107-221556-w6, Norman (legacy Rome) to Ming, 2 Legions
converted to Spearmen and 2 Coursers made. A fix must know the
legacy civ, or which units the game converted, at the load. The test report names it as
`KNOWN LIMIT (U-TOT-SHADOW)`, only up to the number of legacy unique units gone (for a civ that
changed civ, not counting its previous civ's own unique units), so any other duplicate still fails.

## U-DLC-EARLIER

**DLC content of an earlier age is not in the later worlds.** The mod copies the content of the
other ages from the base game only (`other_age_groups(base_mods, ...)` in `build_mod.py`, the same
since 0.1.0). A DLC civ's own content of an earlier age, for example Assyria's unique unit Magarru
(`DLC/assyria`, `units.xml`, loaded in Antiquity only), is therefore not in the Exploration world.
At the transition the game replaces such a unit, and an extra unit can come back. Iteration
20261029-204508: Assyria (to Inca) had one Magarru and got a Courser and a Horseman. Iteration
20261031-121009: Bulgaria (to Prussia) had one Boyar; the Modern world has no Boyar data, so the
shadow step did not see it as a unique unit and made an extra Mortar. Iteration 20261031-152452:
Bulgaria (to Prussia) had 7 Boyars and got 5 extra units. The test report names this case as
`KNOWN LIMIT (U-DLC-EARLIER)`, only for a civ that changed civ and only up to the number of such
unique units gone, so any other duplicate still fails. Other DLC content of an earlier age (unique
buildings, civic trees) was not checked. To be fixed in a later version: copy the DLC content of the
other ages too.
The same holds for DLC wonders, in both directions (an offline query of the game data with and without DLC,
2026-11-24). A DLC wonder's unlock rows load only in its own world age. A later-age DLC wonder does not exist in an
earlier world at all: for example the Battersea Power Station (Great Britain DLC, Electricity's mastery) loads only
from the Modern world on, so a Modern civ cannot build it in the Exploration world. An earlier-age DLC wonder
exists in the later worlds but has no unlock row there (for example the Mausoleum at Halicarnassus, Iron Working,
and the Globe Theatre, Sovereignty), so most likely no civ can start it there (not tested). When the world reaches
a later-age DLC wonder's age, a civ that completed the node in an
earlier world can build it at once (`dlc_wonder_world.js`, 20261124-222059-w1). A player report of 2026-11-14 (the
Battersea Power Station "disappeared") was not reproduced with this test.
