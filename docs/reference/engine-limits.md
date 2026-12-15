# Engine behavior and limits

[Documentation home](../../README.md#documentation)

Find a symptom in the [player index](../known-limits.md#engine-limits). Each record gives the effect first, followed by the observed behavior, conditions and evidence.

## Half swap

**Half swap**

Mostly cosmetic. Avoid it by keeping your civ, or with the AI option Persistence ([Settings](../settings.md)).

A civ behind its Breakthrough can take a new civ at a world transition (the game's choice). It gets the new name, and the game converts some kept units to the new civ's unique versions. The new civ's unique civic tree, abilities and unique items without a base-game unlock wait for the civ's Breakthrough. A unique unit that replaces a base unit of an earlier age (Settler, Merchant, Scout) no longer blocks that base unit before the Breakthrough; up to version 0.3.0 it did, and the civ had neither unit. Unique army commanders still do (see U-COMMANDER-GAP).

## Cross-tree prerequisites

**Prereq in another tree**

The civic tree has its own Breakthroughs. Later-age civ trees have no prerequisite gate: unique trees show with the tech Breakthrough and Test of Time trees with the civic Breakthrough (gated reveal modifiers); branch trees keep their base-game conditions. Up to version 0.2.1, no civ could research an Exploration or Modern civic.

The game never opens a prerequisite in another tree: a civic that needs a tech, or a civic of one civic tree that needs a civic of another, stays locked for all time. The base game has no such prerequisite (a query of the base data with all DLC finds 0). A tree's reveal requirement (`RevealRequirementSetId`) only adds a tree; it does not hide one. Evidence: iterations 20261029-141650 (civic needing a tech), 20261029-142802 (civic needing a civic of the main tree), 20261029-142316 (reveal sets).

## U-CIVTREE

**U-CIVTREE** (lost own civics)

A small reset: 150 to 250 culture per civic to research them again.

A civ that keeps its civ can lose 2 to 4 completed civics of its own Antiquity civ tree at the load (for example Egypt, Greece, Han; not Persia or Rome). They become researchable again. No cause was found, and the game has no call to grant them back.

## U-UNIQUE-COMMANDER

**U-UNIQUE-COMMANDER**

A unique commander comes back with its level and XP, and its promotions are given again (single player).

At a world load the game removes some unique commanders, with their promotions, instead of converting them. A civ that keeps its civ loses its own unique commander at almost every load: in the commanders of the age-end and first-turn `UNITS` records of the 283 test runs with commanders up to 2026-12-06 (many repeat a seed), Rome's Legatus 63 of 64 times, Persia's Hazarapatis 17 of 17. At a civ change it happens sometimes (Persia to Abbasid: 41 lost, 120 converted). An Army Commander or a Fleet Commander was never removed. Since version 0.9.0 the unit inventory makes a lost commander again ([Units](mechanics.md#units)): the civ's own unique commander for a civ that kept its civ, else the commander that the game's conversion gives. It gets back the level and XP that the UI recorded at the age end. The human's recorded promotions are given again on the first turn of the new world, and an AI player spends the points itself ([Units](mechanics.md#units); `commander_promos.js`, 20261207-022947-w1). In multiplayer the inventory is off, and the commander stays lost (a whole game with the shadow plan alone, 20261207-021005-w2).

Two more engine facts at a load: a unit can get a new id, also in its low 16 bits, and a kept commander can gain a level (20261207-013548-w1, 021218-w1). So the mod matches its records to commanders by type, promotions, level, plot and XP, not by id.

## Commander conversion

**Commander conversion**

Cosmetic.

The game converts kept commanders to the new civ's unique commander (for example Army Commander to Soltan, or the previous civ's unique commander: Noyan to Soltan in iteration 20261031-214228), also for a civ behind its gate. A script cannot change a unit's type. A test run fails if a kept base unit becomes the unique unit of a rule 2i pair (Settler, Merchant, Scout): those rows are gone, so the game has nothing to convert.

## U-COMMANDER-GAP

**U-COMMANDER-GAP**

The civ's armies wait for its Breakthrough or the unique commander.

A civ whose unique commander replaces the Army Commander (Mongolia, Bulgaria, Buganda, Joseon, Qajar) cannot train an Army Commander before its Breakthrough, as in version 0.3.0. The data row that blocks it (`UnitReplaces`, which has no condition) also lets the game convert the unique commander to an Army Commander, with its promotions, when the civ takes a new civ. A test build without the row lost the commander at each such change (iterations 20261031-155019 and 161244: Noyan; before, it was converted in 23 of 26 transitions).

## U-POLICY-LOAD

**U-POLICY-LOAD**

Policies change, not lost.

At the Modern load the game gives every civ the Exploration main-tree policies, earned or not; Levies and Divine Right then replace Conscription and Oratory.

## U-GREAT-PERSON

<a id="u-crisis-unit"></a>

**U-GREAT-PERSON**, **U-CRISIS-UNIT**

As in the base game.

Every great person is removed at each load, also for a civ that keeps its civ: Egypt's Tjaty, Spain's conquistadors, Abbasid's Alim al-Shaybani (iterations 20261031-153836, 155019, 155901). The base game keeps only commanders (`Unit_TransitionRetains`). Plague Physicians end with their crisis.

## U-LEVY

Rare (seen once, in a test with cheap techs).

In one test with cheap techs, a levy gave a major civ a later-age unit before its Breakthrough. The first
explanation (0.1.0) was that independents research the joined tree at their own pace. That explanation is
wrong: in the mod and control runs of 2026-11-10, independents researched no node all game. They get the
units that enough major civs have unlocked; how many civs is not known. See
[U-INDEPENDENT-TIER](#u-independent-tier).

## U-TOWN-PURCHASE

**U-TOWN-PURCHASE**

Towns with such a source can buy some later-age buildings early, with gold. The run analysis lists such purchases as this known limit: a town (no production row in that world up to the turn after the purchase; never turn 1) buys a building with a tag that a town's tagged purchase names.

Base-game behavior: a town that may buy buildings of a tag (a town focus such as Factory Town or Fort Town, Augustus's ability, the civ abilities of Carthage, England, Gaul and Joseon, an Antiquity crisis story; `EFFECT_ADJUST_TOWN_CAN_PURCHASE_TAGGED_CONSTRUCTIBLES`) can buy a building of that tag without the building's own tech or civic. The engine names the missing unlock but allows the purchase. The base game has this within one age; the mod loads every age's content in every world, so a town can also buy buildings of a later age before its civ's Breakthrough. Evidence (game 1.5.1, scenario `town_purchase.js`): Augustus's new town bought the Amphitheater (Engineering), the Pavilion and the Kiln (Exploration techs) and the Opera House (Modern tech) at Antiquity turn 3, and the capital was refused each one (20261110-131632-w1); a town with no tag source (Hatshepsut) could not buy them (20261110-131714-w1); with the control build (base-game rules) Augustus's town bought the Amphitheater without Engineering (20261110-131854-w1). In run 20261110-114253-w1, Egypt (tech age Exploration) bought a Port (Steam Engine) in a Factory Town in the Modern world. The game has no effect that blocks one building for one player (the executable's strings have `EFFECT_PLAYER_DISABLE_BUILD_UNIT` only for units).

## U-INDEPENDENT-TIER

**U-INDEPENDENT-TIER**

Early in a later world, independents are weaker than in the base game, until enough civs pass the world's Breakthrough. Open: a fix that gives independents the world's starter units (not in 0.6.0 or 0.7.0).

The base game replaces every independent and city-state at each world transition (see [Mechanics](../mechanics.md#world-systems)). Independents never research (0 nodes all game, mod and control build), so their own techs do not choose their units: they get the units that enough major civs have unlocked. Evidence (2026-11-10): in the mod's Exploration world, independents made Phalanxes until a second civ of six passed its Exploration Breakthrough (about turn 10), and Swordsmen, Heavy Archers and Cogs from their next units on (turn 12; run 20261110-114253-w1, `Independents.csv`); in a live game, Bronze and Iron Working granted to slot 0 alone changed nothing in 40 turns (worker 4). The exact share is not known. A world's starter units need no tech in the base game, but the Breakthrough in the mod. First-turn `MINORS` records of game 1.5.1: Exploration world, mod `PHALANX, SCOUT`, control `SCOUT, SWORDSMAN`; Modern world, mod `MAN_AT_ARMS, SCOUT`, control `LINE_INFANTRY, SCOUT`; Rifleman at turn 80 in the mod, 60 in the control (runs 20261110-114253-w1 and -w2).

## U-CAP-AGAIN

**U-CAP-AGAIN**

Each civ gains settlement cap at each world transition: +1 for each cap unlock at its node's current depth, which is several per transition in a whole game. It favours every civ, and more so a civ with many cap techs and civics. In every version so far. Open: a decision and a fix (see [Open checks](../known-limits.md#open-checks)).

The game carries a civ's settlement cap across a world transition by itself (the base game gives each age a minimum, `TRAIT_INITIAL_SETTLEMENT_CAP`: 8 and 16; it does not reset the cap). In this mod the trees stay completed, and at each load the game attaches again the modifier unlocks of each node's current depth. So a settlement cap unlock (`EFFECT_PLAYER_ADJUST_SETTLEMENT_CAP`, +1) at its node's current depth is added again at each transition, on top of the carried number. A cap unlock of depth 1 on a mastered node is not attached again: that node counts once. The joined trees have 14 such +1 unlocks: 3 on nodes with no mastery (Irrigation, Entertainment, Organized Military), 7 at depth 1 of a node with a mastery, and 4 that the mastery itself gives (Colonialism, Society, Mass Production, Urbanization); civ trees and attribute trees have more. Evidence (2026-11-11): `mastery_unlocks.js`, Feudalism at depth 1: cap +1 at the transition (20261111-143139-w1, 145002-w1); mastered: +0 (20261111-142758-w1, 144620-w1). `mastery_census.js`: the cap rose by exactly 1 at each of the two transitions in four runs, with one cap unlock at its node's depth in each (Hegemony at depth 1, or the mastery unlock of Mass Production; 20261111-144129-w1, 144323-w1, 145439-w1, 145631-w1), and by 8 and 7 per transition in two earlier runs with 8 and 7 such unlocks (20261111-130702-w1 and 130900-w1; these ran a probed form of rule 2n with cap copies). Whole games (settlement cap at the age's end and on the next world's first turn, `AGEEND` and `STATE` records): in the 0.5.1 game 20261110-114253-w1 the six civs gained 2 to 5 at the Exploration transition and 5 to 10 at the Modern transition; in the base-game control 20261110-114253-w2 a civ got the age's minimum (8, 16) or +1. The whole games do not separate the sources of the gain. Not tested: are other sources of settlement cap (attribute nodes, traditions, civ abilities) also applied again? Found while rule 2n was tested; rule 2n leaves these unlocks as they are.

## U-ARMY-GARRISON

**U-ARMY-GARRISON**

An army can come back with a city's garrison of the same type in place of its own unit, and that unit then stands in the city. A weaker garrison (a Warrior) does not take the place of a stronger packed unit (a Swordsman).

At a world load the game takes the packed units out of their army and puts them in the civ's cities, often on the same plot as a garrison. It leaves a shadow on the commander's plot for each packed unit, with the unit's domain, class, tag, plot and activity, but no unit id; the units that it moved have the same values as the others (plot order, health, movement, activity; live probes 20261125-105512-w1, 110237-w1, 110433-w1). So the repack (version 0.7.0) cannot tell a packed unit from a garrison of the same class on the same plot. It takes the stronger unit (higher production cost) first. Evidence: with two Warriors of the same cost, the older garrison went into the army and the packed Warrior stayed in the capital (110237-w1; the army's count and classes were right).

## U-DISTANT-WORLD

Only civs past their Breakthrough can cross deep ocean in the Antiquity world, except Tonga's Tehina (a scout that does not settle). On no map type of the game setup are the hemispheres joined by land or shallow water (a search from every homeland plot or from the capital, game 1.5.1.41: the 15 script maps with one seed each, 20261203-220844-w1, 222046-w1 and 222141-w1 to 222758-w1; both Earth maps, two more seeds and the Huge size of three map types, 20261204-001626-w1 to 002310-w1). So the effect stays per civ. Land units need deep-water embarkation to land (rule 6c). In normal games the AI colonizes there from the Exploration world, as before, so a human player who gets there early keeps that lead.

The base game keeps every civ out of the Distant Lands in the Antiquity world with one world setting, `Ages.NoVictoriesSecondaryHemisphere` (true only for Antiquity): a unit's check whether it can enter a plot fails on land of the owner's Distant Lands, with no per-player exception (static disassembly of game 1.5.1.41; live tests 2026-12-03). Up to 0.7.0 a civ past its Breakthrough could cross the ocean but not land, settle or trade there (a player report). Rule 6d turns the setting off for the whole Antiquity world, so it acts for every civ: the meeting block is gone for all; Tonga's Tehina, which the base game lets enter deep ocean before any Breakthrough, can now go ashore there (20261204-001242-w1; it stays on the water without the rule, 001354-w1); and the same setting is read by a plot check for settling and building (a Settler could not found a town there without the rule: 20261203-234333-w1; with it a town there bought a Granary: 234103-w1), by a function next to the revolt code, and maybe by a victory rule (both not tested, see Not tested). The AI's Distant Lands rows (the Exploration operation with a Settler, and the settlement score of the other hemisphere) are on for every AI civ. Without that score no AI civ settled there (run 20261203-225057-w3: its `AI_CityStrategy.csv`); with rule 6d 2 of 6 did, after turn 105 of about 140, in each of two seeds (20261203-234518-w2 and -w3, techs at 20 % cost), and their colonies were kept through the transition (20261204-000702-w2). In the 13 whole games of the release set 20261204-011456 (normal tech costs) none did before the Exploration world.

## U-OVERBUILD

A civ ahead of the world cannot build over (overbuild) a building of the current world age. Example (a player report of 2026-12-15): a civ in Exploration, in the Antiquity world, cannot put an Observatory on a tile with a Library and an Academy. It can build the Observatory on another tile. In a later world, buildings of the earlier ages can be built over, as in the base game. So the limit lasts until the next world transition, and until then the old buildings keep their full value (adjacency included).

The base game lets a civ build over a building of an earlier age than the world age only (Civilopedia `Civilopedia_Ages_Text.xml:36`; advisor text `AdvisorText.xml:1981-1995`: "an Observatory over a Library, Academy, or other Building from the previous Age"). The engine decides it: the placement data names the building to replace (`overbuiltConstructibleID`, `base-standard/ui/building-placement/building-placement-manager.js:515-531`). The game offers only buildings of the world age, so the mod gives each later-age building the world's age (rule 2). In the Antiquity world the Library, Academy and Observatory all have the age Antiquity, and none is of an earlier age. `Constructibles.Age` is one value for all players. The executable's strings name no other overbuild control that a mod can use per player (only the requirement `PlayerOverbuilds`, the effect `CityAdjustOverbuildProductionMod` and the script call `getOverbuildableConstructibleTypes`).

Evidence (game 1.5.1.41, mod 0.9.0, scenario `overbuild.js`): Antiquity world, Library and Academy on one tile, the Exploration Breakthrough and Astronomy granted: the Observatory could be built on 7 other tiles, but not on that tile (not in the placement data, purchase refused; 20261215-100959-w1). Exploration world: the engine named the Library, and the Observatory bought there replaced it (20261215-101734-w1); the control build (base-game rules) gave the same result (20261215-101811-w1). Across a transition (scenario `overbuild_transition.js`): the Library and Academy bought in the Antiquity world lost their adjacency at the Exploration load (tile science 9 to 7), and a University replaced the Library there; an Observatory built in the Antiquity world kept its science (6 to 6) and was not offered as a building to replace, so the engine keeps no "age built" per building (20261215-123459-w1, 130122-w1; tile A the same on the control build, 125623-w1). Not tested: a Modern civ in the Exploration world (the same rule predicts no overbuild of Exploration buildings there).
