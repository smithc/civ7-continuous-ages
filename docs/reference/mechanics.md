# Mechanics implementation and evidence

[Documentation home](../../README.md#documentation)

How each rule works, how it worked in earlier versions, and the evidence of the date it was written.
For what a player sees, read [Mechanics](../mechanics.md).

## Units

- The transition keeps units, with the exception in [Converted Knight](investigations.md#converted-knight). Religious units are an exception by design: the game removes them at the load into the Modern world
  (rule 2m, see [World systems](../mechanics.md#world-systems)). Great people and Plague Physicians end as in the base
  game ([U-GREAT-PERSON](engine-limits.md#u-great-person)).
- **Units packed in a commander stay packed.** At the load of a new world, the game takes the packed units out of
  their army and puts them in the civ's cities: stacked in the capital when the civ has few cities, one per city
  otherwise. A packed unique unit that the game converts at the load (for example a Hoplite to a Swordsman) also
  ends alone in a city. The base game then fills the army again from its new units; the mod keeps the units
  themselves, so up to version 0.6.0 every army came back empty and its units stood in the capital (a player report).
  Now the transition script puts a unit of the same class back into each army slot, for an Army Commander's land
  units and a Fleet Commander's ships, for every civ. The class is the class tag that the game wrote for the packed
  unit; a unit with several class tags (a Carrack, for example) fits each of them. It takes a unit from a stack first (the capital first), then a
  unit that no shadow explains, then a unit alone in a city; in each of these groups the stronger unit (the higher
  production cost) first, then the nearest to the commander. It never takes a unit of another class, or a unit alone
  outside a city. The game gives no way to tell a unit that it took out of the army from a city's garrison of the
  same class on the same plot (its shadows carry no unit id, and the units' values are the same). So a garrison can
  go into the army in place of a packed unit of the same class and the same cost (for example one Warrior for
  another), and the packed unit stays in the city. A stronger packed unit goes back before a weaker garrison (a
  Swordsman before a Warrior: `army_transition.js`). In a test game through the Modern transition, all 20 packed units of 6 civs came
  back into their armies (run 20261124-224126-w1; without the fix, none: 20261124-224407-w1).
- **Aircraft stay with their commander (rule 2t).** The base game has aircraft only in its last age, so its tables for
  the transition (`Unit_TransitionShadows`, `Unit_ShadowReplacements`) have no class for them. With aircraft in an
  earlier world, up to version 0.11.0, the load took them out of their commanders, put them in the capital, and left no
  shadow for the repack (a player report of 2026-12-23). Now every world has the air classes, and the script puts the
  aircraft of an Aerodrome Commander and a Carrier Commander back, by class, as it does for an army. A Squadron
  Commander takes aircraft only after its order "establish base", and a world load ends that state. So the script puts
  its aircraft on its plot, and on the local player's first turn the UI gives the game's own orders: the commander sets
  its base on the nearest free plot (the game refuses the old plot, where its aircraft stand), and the aircraft go into it
  (`SQUADRON` record). A base that did not happen is tried again every 5 seconds of that turn. A Squadron Commander with
  no aircraft must get the order "establish base" again from the player. An AI player gets no such order, so its aircraft
  stay on the plot. At the end of the turn the game puts them into another commander with room (20261227-125437-w4), or
  removes them when none has room (135912-w1; the same for aircraft put in the capital, 140836-w1). Proof:
  `aircraft_transition.js`.
- **The game removes packed unique units.** At a civ change the game removes a unique unit of the previous civ that is
  packed in an army, instead of converting it (a Medjay: `army_transition.js`, 20261124-232601-w1; a Mamluk in a whole
  game, 20261107-222452-w2, and a Keshig, 20261110-141728-w6). It also removes the packed unique units of a civ that
  keeps its civ (Rome's two packed Legions, 20261206-220620-w1). Up to version 0.8.0 the Medjay, the Mamluk and the
  Keshig did not come back. The game also
  removes some unique commanders ([U-UNIQUE-COMMANDER](engine-limits.md#u-unique-commander)).
- **Shadows and the shadow plan.** At the load the game writes replacement records ("shadows") for units. A shadow has
  a domain, a core class, a class tag, an owner, a plot and an "in a commander" flag, but no unit type and no unit id.
  In the records, a unit on the map leaves one shadow on its plot, a unique unit of the previous civ (kept or
  converted) two on its plot, and a packed unit one shadow in its army and none on the map; a removed packed unique
  unit leaves only that one. The mod uses a shadow only to replace a unit that the game removed. Since version 0.9.0
  the shadow plan matches shadows to the kept units by plot and army; each shadow that no kept unit explains makes one
  unit of its class, the best unit of that class that the civ can build in its own age. Up to 0.8.0 the step counted
  two shadows for each unit of a unique type or its base type. A unit that left only one shadow then took the shadow
  of a removed unit (the Medjay, the Keshig), and the extra shadows of a legacy civ's unique units made extra units
  (U-TOT-SHADOW, for example 17 Swordsmen made for Rome's converted Chevaliers in iteration 20261029-150344). The
  Mamluk left no shadow at all.
- **The unit inventory (version 0.9.0).** At the age end the UI writes each player's units, a count per unit type, into
  hidden narrative tags (`NARRATIVE_TAG_CA_INV_<unit>`, and `NARRATIVE_TAG_CA_INVSTAMP` with the ending world). The
  game carries narrative tag points across the load. Left out: great people, Plague Physicians, and types that the
  ending world does not keep (rule 2m's religious units). A record with a count that did not read back gets stamp 0
  and is not used. At the load the transition script compares the record with the kept units by class (domain, core
  class and the first shadow tag of the type; a unique unit counts as the base unit that it replaces). It makes
  exactly the units missing in each class: first at a shadow that no kept unit explains (an army shadow first, so the
  repack packs the unit), else at the capital or another city. The type is the recorded type when the civ may still
  have it (a generic type, a unique unit of its own civ or of its legacy civ), else the type of the game's own
  conversion, else the best unit of the class. To find which recorded types are missing, each kept unit first takes
  its own recorded type, then a recorded type with the same base type, which the game converted to it at a civ change
  (version 0.10.0). Up to 0.9.0 only the same type counted: after Mongolia changed to Qing, the game removed a Keshig
  and a tier-2 Keshig, and both came back as Heavy Archers, the first recorded type's conversion, instead of a Heavy
  Archer and a Crossbowman (20261216-141459-w5). A lost commander comes back first, on its army's plot: the civ's own
  unique commander for a civ that kept its civ, else the commander that the game's conversion gives (the new civ's
  unique commander only when the civ may have it). A unit that left no shadow comes back too, and a shadow left over
  makes nothing. The record is used once, then cleared. Records: `INVREC` (UI.log), `INVENTORY` and `INVRESTORE`
  (Scripting.log).
- **Commander promotions (version 0.9.0).** With the inventory the UI also records up to 8 unique commanders per player
  in 8 slots of 5 narrative tags (`NARRATIVE_TAG_CA_CMD<k>_<A..E>`): the unit id, the promotions as bits (the promotion
  tables are the same in every world), the level, stored points and commendations, the XP and the plot. Base
  commanders are not recorded: the game never removed one. Two engine facts decide how the load matches slots to
  commanders: the load can give a unit a new id, also in the low 16 bits (20261207-013548-w1: the recorded Legatus had
  low id 3 before the load and 4 after it, and 3 then belonged to another Legatus), and a kept commander can gain a
  level at the load (20261207-021218-w1: a kept Legatus at level 8 with 60 XP came back at level 9 with 15 XP, with
  its promotions). So each kept commander takes the slot of its domain that fits best: the same type (or, after a civ
  change, the same base commander), the same promotions, the nearest level, plot and XP. The slots left are the lost
  commanders. The inventory makes each one on its army's plot, and the transition script gives back its level and XP
  with `Units.changeExperience` (`CMDRESTORE` records; in the whole game 20261207-005046-w3, an AI Legatus recorded at
  level 2 with 44 XP came back at level 0 and was set to level 2 with 44 XP). On the local player's turn the UI then
  applies the recorded promotions one at a time, prerequisites first and commendations last. It skips a promotion that
  the unit already has, logs one that the game refuses with the game's reasons (for example no point left because the
  player spent them first), and clears the slot (`CMDPROMO` records). It waits until the game's interface has started
  (version 0.10.0): before that the game refused every request with no reason, and up to 0.9.0 the slot was then
  cleared and the promotions lost (20261216-150406-w1: the scenario's own call, 1 s before the startup; no run shows
  the game's turn call that early, so this is a defensive change). A request refused with no reason also keeps the
  slot for the next local turn, at most 3 times in a session (`keptTimes`; `tries` gives the startup wait). An AI player spends the restored points itself.
  Proof: `commander_promos.js` (20261207-022947-w1).
- **Single player only.** The UI writes the inventory: a direct change of the game state that, in multiplayer, each
  client would make on its own. A gameplay script cannot write it instead: in a probe game the game did not run a
  mod's `ScenarioScripts` file (20261206-222846-w1). In multiplayer, in a game saved before 0.9.0 until its next age
  end, and for a record with stamp 0, the shadow plan decides alone.

## Resources

- Resources of an earlier age stay on the map. One exception, as in the base game: at the Exploration
  transition, the game replaces some resources on islands with treasure resources (1 to 18 plots in the
  test runs), because treasure fleets are a world system of the Exploration age. The test runs check that no
  other resource leaves the map (`RESOURCES` against `RELOADRES`).
- **A kept resource keeps its effects (rule 2j).** Some kept resources are not valid in the new world age
  (the base game removes them): Hides, Lapis Lazuli, Salt and Wool in the Exploration world, and 18 in the
  Modern world (build of 2026-11-07). A resource's effects belong to each age's data, so up to version 0.4.0 such a resource gave only
  its base yield, and its text described an effect it did not have (a player report). Now it has the effects
  of its last valid age: Salt in the Exploration world gives +20% Production towards units again, and Dates in the
  Modern world gives its Exploration +3 Food and +3 Happiness. Its text is the text of that age. The generator
  finds the resources and their effects in the game data (`kept_resources` in `build_mod.py`; the build report
  lists them). Camels needs no effect row: its extra resource slots are part of its own data. Each resource keeps
  the world's resource class. For example, Rubies is a Bonus resource in the Modern world, not a Treasure
  resource (that class does not exist there).
- As for any resource, an effect counts only for a resource that is assigned to a settlement and has its
  matching improvement (or for an empire resource such as Iron). In the Modern world, kept Iron gives its
  Exploration effect: +1 Combat Strength for infantry for each Iron, up to +6.
- New-age resources do not replace a tile that has a district or an improvement. Without this rule,
  the transition removed improvements and districts.
- On the Earth map, the generic resource step is used. The Earth map's own step removed rural
  districts.

## Masteries

A tech or civic with a mastery has two levels (depth 1 and depth 2). Each level unlocks things; some of
them are bonuses that the game attaches to the civ (modifiers). When a new world loads, the game attaches
again only the bonuses of the level that the civ has now. The base game never has this case, because its
trees do not live across ages. In this mod they do.

- **Up to version 0.5.1**, a civ that mastered a tech or civic before a world transition lost the bonuses
  of the first level in the next world. Examples: Shipbuilding's deep-ocean protection and "deep ocean
  does not end the move" (a player report: damage in the Exploration world "even with the tech"); the
  specialist cap of Currency, Education, Urban Planning, Capitalism and Electricity; the tradition slot of
  Code of Laws and Authority; the pantheon of Mysticism; unit flanking of Military Training. A civ with
  the first level only kept them.
- **Now (rule 2n)** a hidden unlock at the second level names a copy of each such bonus. The copy is
  attached at the mastery, and again at every world load. For a bonus that would count twice when
  attached twice (specialist cap, tradition slot, a combat strength bonus), the first level names a copy
  that stops at the mastery, so the bonus counts once at every level. The copy has the text and the icon
  of the original in the tree. For a bonus that is on or off (ocean protection, flanking, pantheon,
  archaeology, victory point trackers), the first level is as in the base game. The build report lists
  the rows: 21 to 23 per world, on about 20 techs and civics.
- **Not changed:**
  - Grants (a free Merchant, Army Commander or Settler; the science points of Social Class) are left as
    they are by this rule. The victory points were given again at each transition; rule 2p now counts them only
    in the node's own world age ([World systems](#world-systems)). Whether a unit grant at the first level comes
    again is an open check ([Known limits](../known-limits.md#open-checks)).
  - The **settlement cap** is the opposite case. The game carries the cap number across a transition by
    itself (the base game gives each age a minimum, not a reset). So a mastered tech keeps its +1 without
    any bonus attached. An unlock at the level the civ has now is attached again at each load, on top of
    the carried number: a tech with no mastery (Irrigation), a tech at its first level (Feudalism), or a
    +1 that the mastery gives (Mass Production). So each civ gains settlement cap at each transition: 2
    to 5 and 5 to 10 in one whole game. This is a known limit (U-CAP-AGAIN in
    [Known limits](../known-limits.md#engine-limits)), in every version so far.
- **A node may not have a lower max depth in a later world.** At a world load the game resets a node whose depth is
  above the new world's max depth to depth 0, with no progress. The Gauls DLC adds Iron Working's only depth-2 row
  (the Vix wonder) to the Antiquity world. Up to version 0.8.0 the later worlds had max depth 1, and every civ that
  had mastered Iron Working lost the node at the Exploration load (runs 20261206-220345-w3 and -w5, the first games
  with the Gauls DLC in use; `dlc_node_depth.js` on a build without the DLC copies: depth 0, max 1, 20261206-233658-w1).
  Since version 0.9.0 the DLC copies (rule 2o) bring the row into the later worlds, and the build check
  `check_node_depths` stops a build where a node has a lower max depth in a later world, in any DLC set. Rule 2n's
  rows for copied DLC nodes load only with their DLC.
- Proof: `scenarios/mastery_unlocks.js` (normal research), `scenarios/mastery_census.js` (every row on the
  joined trees, both transitions) and `scenarios/update_051.js` (a game saved with 0.5.1); see
  [Testing](../testing.md). A game
  saved with 0.5.1 gets the lost bonuses back at its next world transition
  ([Known limits](../known-limits.md#updating-a-game-in-progress)).

## Content locked by civ age

A civ can use content of its own age and of earlier ages. Content of a later age needs that age's
Breakthrough. This applies even after the world has moved on:

- techs of a later age, and units, buildings, improvements, wonders and projects that they unlock (the projects
  that feed a world system, and religious units, have their own rules: see [World systems](../mechanics.md#world-systems));
- civics of a later age, and what they unlock, need the civic Breakthrough of that age (see
  [Civics](../mechanics.md#civics));
- "starter" units and buildings that a later age gives at its start;
- civ-specific content (see [Civs and ages](../civs-and-ages.md)).

A lock never takes away what the base game gives. A unique unit of a later age that replaces a base
unit of an earlier age (for example Mughal's Zamindar, which replaces the Settler) does not block the
base unit before the civ's Breakthrough: the civ trains the Settler. After the Breakthrough the civ
trains the Zamindar and not the Settler, as in the base game. Up to version 0.3.0 such a civ could
train neither (a player report: Mughal had no Settlers in Antiquity). The rule covers 9 pairs: the
Settler (Norman, Dai Viet, Mughal), the Merchant (Ming, Songhai, England, Qing) and the Scout (Inca,
Nepal). The generator finds the pairs in the game data.

The unique army commanders (Mongolia, Bulgaria, Buganda, Joseon, Qajar) are left out, because the game
needs the same data row to convert the commander at a civ change (iterations 20261031-155019 and
161244). See [Civs and ages](../civs-and-ages.md#unique-content-civ-abilities-and-civic-trees) and
[U-COMMANDER-GAP](engine-limits.md#u-commander-gap).

When a civ takes a new civ, a unit of one of the 9 pairs is not converted: the game removes it. Its
shadow then makes the base unit (a Sokeman comes back as a Settler, a Mandarin as a Merchant), as the
base game does for a removed unit.

**Trait locks of an earlier world (rule 2q).** The base game keeps the Fleet Commander out of the Antiquity world
with a trait that only Yi Sun-sin has (`age-antiquity/data/units.xml`, `TRAIT_UNLOCK_FLEET_COMMANDER`); the
Exploration data unlocks it with Astronomy. The joined tree loads the Astronomy unlock in the Antiquity world, but up
to version 0.9.0 the trait lock stayed, so no civ could train a Fleet Commander there (a player report of 2026-12-15;
20261215-101623-w1). Rule 2q clears such a trait in the world whose data sets it, when a later age's data has the
same unit without it. The generator finds the units in the game data; with all DLC it finds only the Fleet Commander
in the Antiquity world. Yi Sun-sin keeps his own unlock at Discipline, which names his trait in its row.

**Types deleted by an earlier world (rule 2r).** The second way the base game keeps a later unit out of an earlier
world: `base-standard/data/units.xml` defines the Squadron, Carrier and Aerodrome Commanders for every world, and
`age-antiquity/data/units.xml` and `age-exploration/data/units.xml` delete their types (lines 4-6; the schema's
triggers then delete every row keyed by them). The joined tree still had their Modern unlocks (Flight, Mobilization)
and the Airfield, whose `MOD_AERODROME_SETUP_COMMANDER` grants an Aerodrome Commander. Up to version 0.10.0 a civ past
its Modern Breakthrough could not train a Squadron or Carrier Commander while the world was in Antiquity or
Exploration, and its Airfield gave no Aerodrome Commander (a player report of 2026-12-18; `modern_commanders.js` on
the build without the rule). Such an Airfield did not give its commander later either: in the 0.9.0 and 0.10.0
autoplay runs, 9 player-games built 12 Airfields in the Exploration world, and none gave a commander at the Modern
start. At the Modern end, in 8 of the 9, the commanders equal the Airfields built in the Modern world (for example
20261206-225302-w3, player 5: 4 Airfields, 2 of them from the Exploration world, 2 commanders); the 9th had lost its
Exploration Airfield (20261207-000921-w5, player 3). With the rule, an AI Airfield built in the Exploration world
gave its commander, and it crossed the Modern transition (20261218-215014-w2: Abbasid, civ age Modern, finished an
Airfield on Exploration turn 122 and had one Aerodrome Commander at the Exploration end, the Modern start and the
Modern end). The rule also makes the Modern Trans-Oceanic Flight project's reward (a Squadron Commander,
`MOD_TRANS_OCEANIC_FLIGHT_REWARD_FROM_PROJECT`) possible in the earlier worlds; not tested.
Rule 2r also deletes the Civilopedia page excludes of the restored types (`civilopedia-antiquity.xml`,
`civilopedia-exploration.xml` hide the Squadron and Aerodrome Commander pages), and writes a BOOLEAN value as 1 or 0
(the simulator keeps base-standard's `WMDCapable="TRUE"` as text; the game's XML loader stores 1).
Rule 2r finds each content type that a file of the world's own load inserts and the same load deletes, while another
world's base data has it, and inserts again the rows that the delete removed (from the nearest such world, without
DLC; 28 rows per world today). With all DLC it finds only these three, in the Antiquity and Exploration worlds. The
build checks that every restored row is in the built world and that no page exclude remains, stops when the delete
changes a row without removing it (a SET NULL trigger, which the restore would not undo), and stops when a world names a content type that it lacks
(an unlock row, any other column, a GameEffects argument). `tools/worldaccount.py` lists every row that a world's own
data deletes or changes against another world: on game 1.5.1.41 the other changes are world baselines of shared items
(Palace and City Hall yields, resource classes, Migrant moves, Ruins in the Modern world).

**DLC content of other ages (rule 2o, version 0.9.0).** The content of the other ages comes from the DLC too, not
only from the base game. Each DLC group of another age is copied into its own action group of the world, which loads
only when the DLC is in use (`ModInUse`), together with each DLC that the group's own condition names. So a game sees
a DLC's content in another world exactly when it sees that content in the DLC's own age. The same gates as for base
content then lock it per civ. Left out of the copies: the systems (as for base content), the DLC's narrative-story
game effects (definitions that nothing attaches), and files with no row left. Up to version 0.8.0 the mod copied only
the base game's content (U-DLC-EARLIER):

- A DLC civ's unique units of an earlier age had no data in the later worlds. At a civ change the game converted or
  removed them, the shadow step did not see them as unique units, and extra units came back (Bulgaria to Prussia, 7
  Boyars: 6 cavalry and 1 siege extra, 20261204-015847-w2; Assyria to Inca, 1 siege extra, 20261204-021008-w5).
- A later-age DLC wonder had no row in an earlier world (the Battersea Power Station in the Exploration world), and
  an earlier-age DLC wonder had no unlock row in a later world (the Mausoleum at Halicarnassus), so no civ could
  start it there.
- With the Gauls DLC, a mastered Iron Working was lost at the Exploration load ([Masteries](#masteries)).
- With the Assyria DLC, the Antiquity techs unlocked Assyria's codex (`MOD_AQ_CODEX_REDUX`) in the Antiquity world and
  the base codex in the later worlds. Now every world has Assyria's codex and relic unlocks.
- Catch-up Research did not cover the civ trees of earlier DLC civs. Now their nodes have their own catch-up groups,
  which load only with the DLC.

Build checks, each refused by `--package`: `check_dlc_scope` (each DLC set loads exactly the copy groups whose DLC are
all in it), `check_dlc_own_rows` (a DLC alone keeps every row that the mod copies for it, also a row left out because
the world already had it), `check_node_depths` (above) and `check_dlc_sets` (no load issue or foreign-key violation in
any of the 97 DLC sets).

## Ocean travel

- In the Antiquity world, deep ocean is closed, as in the base game. A civ that researches the
  Exploration Breakthrough gets ocean travel and the other Exploration "baseline" rules for itself
  (ocean travel, embarking, deep-ocean trade, and the Exploration age-balance rules).
- The Exploration rule that deep ocean ends a unit's turn until Shipbuilding is loaded, so
  Shipbuilding keeps its meaning for a leading civ.
- **Land units on deep ocean (rule 6c).** The Antiquity data makes deep ocean invalid terrain for every unit
  (`AGE_ANTIQUITY_MOD_OCEAN_TERRAIN_INVALID`). The Exploration rule that opens it again names ships only. So up to
  version 0.6.0, in the Antiquity world, an embarked land unit could not leave the coast, also for a civ with the
  Modern Breakthrough or with Shipbuilding mastered (a player report: "Scouts do not cross the ocean until the main
  game reaches Exploration"). Now deep ocean is valid terrain for the land units of a civ past its Exploration
  Breakthrough, and the embarkation type decides, as in the Exploration world: shallow water at the Exploration
  Breakthrough, deep water with Shipbuilding's mastery or the Modern Breakthrough. This holds for every land unit,
  Settlers too. Proof: `scenarios/ocean_land.js`.
- **Reaching the Distant Lands in the Antiquity world (rule 6d).** The base game keeps every civ out of the Distant
  Lands (the hemisphere without the civ's capital) until the Exploration world: no unit goes ashore there, no one
  settles there, and no one meets their civs (Tonga's Tehina: "Cannot disembark in Distant Lands"). The engine reads
  this from one world setting, `Ages.NoVictoriesSecondaryHemisphere`, true only for Antiquity, with no per-civ
  exception. So up to version 0.7.0 a leading civ crossed the ocean but could not land, settle or trade there (a player
  report). The mod treats reaching the Distant Lands as content, the one system part that it treats so (see
  [Vision](../vision.md#core-concepts)): the setting is off in the Antiquity world, and a civ that can cross the ocean can
  land, settle and meet there, as an Exploration civ can.
  - Who gets there: a civ's ships cross deep ocean from its Exploration Breakthrough (so it meets the civs there then);
    its land units, Settlers among them, from deep-water embarkation (Shipbuilding mastered, or the Modern Breakthrough;
    rule 6c). No map type of the game setup joins the two halves by land or shallow water (live checks of 2026-12-03 and
    2026-12-04; see [Known limits](../known-limits.md), U-DISTANT-WORLD). The one unit that crosses before the Breakthrough
    is Tonga's Tehina (the base game lets it enter deep ocean in Antiquity): it can now go ashore there too (it does not
    settle; `distant_land.js` Tonga entry).
  - The AI gets the Exploration world's own rules for the Distant Lands, copied from the game's Exploration data at
    each build: the AI operation "Distant Lands" (ships and a Settler), its city strategy for coastal Distant Lands
    settlements, and the settlement score of the other hemisphere. They are on for every AI civ, because the world
    setting is one for all; only those past their Breakthrough can act on them. In test games with techs at 20 % cost,
    2 of 6 AI civs settled there in the Antiquity world (after turn 105 of about 140, in each of two seeds), and the
    colonies were kept through the transition. In the 13 whole games of the 0.8.0 release set (normal tech costs, all
    speeds) no AI civ settled there before the Exploration world: it reaches deep-water embarkation too late.
  - Trade follows the base game's trade network: it starts at the capital and links settlements within trade range,
    so a lone colony far from home does not trade until it is linked (as in the Exploration world). A trade route to a
    civ of the Distant Lands in the Antiquity world is not tested ([Known limits](../known-limits.md#not-tested)).
  - The Distant Lands' systems stay with the world: treasure resources and treasure fleets, the Exploration legacy paths,
    and victories start with the Exploration world. A town founded there in Antiquity is kept through the world
    transition, as every settlement is.
  - Proof: `scenarios/distant_land.js` (with `--disable-rule 6d` the units stay on the water), `scenarios/meet_distant.js`
    and `scenarios/distant_transition.js` (see [Scenarios](scenarios.md)); in whole games the report section "Distant Lands
    (rule 6d)".
- **Deep-ocean damage.** In the Antiquity world, a unit on deep ocean takes the Exploration damage (11
  to 20 each turn) until its civ has Shipbuilding, as in the Exploration world. The amount is a world
  value that only the Exploration data sets, so up to version 0.3.0 nothing took damage in the
  Antiquity world (a player report). Only civs past their gate can reach deep ocean there. A civ behind
  its gate is fully protected, as in the base game's Antiquity (Tonga's Tehina may enter deep ocean in
  Antiquity). The Modern world has no deep-ocean damage, as in the base game.
- **Meeting the civs of the Distant Lands.** In the base game's Antiquity world a civ cannot meet the civs of the
  other hemisphere; the base game lifts this only for Tonga. Up to version 0.3.0 a civ past its Exploration
  Breakthrough saw their cities but never met them (a player report). From 0.4.0 to 0.7.0 the Exploration baseline gave
  such a civ the meeting effect (only one of the two civs needed it). Since rule 6d the world has no such block: a civ
  meets them on contact, as in the Exploration world. The meeting effect stays in the baseline and has no work left in
  the Antiquity world (it is kept so that saved games load).
- Up to version 0.5.1, a civ that mastered Shipbuilding before a world transition lost the protection (and
  "deep ocean does not end the move") in the next world (a player report). See [Masteries](../mechanics.md#masteries).
- Proof: the scenario tests `scenarios/ocean_damage.js` and `scenarios/meet_distant.js` (see
  [Scenarios](scenarios.md)). AI civs seldom sail deep ocean in Antiquity, so autoplay runs show it only sometimes.
- The Exploration civs' free ship: see [Civs and ages](../civs-and-ages.md#exploration-world).

## World systems

These systems stay with the world age and start at the world transition, as in the base game:

- crises;
- legacy paths, triumphs, and golden and dark ages;
- treasure fleets and the Distant Lands' systems (their treasure resources and legacy paths; reaching the land itself
  is content, rule 6d in [Ocean travel](../mechanics.md#ocean-travel));
- independent powers and discoveries. The base game replaces every city-state and independent at each world
  transition, and the mod keeps this. Independents never research: they get the units that enough major civs have
  unlocked, so early in a world they field older units than in the base game (see
  [U-INDEPENDENT-TIER](engine-limits.md#u-independent-tier));
- the final victories (Modern world);
- religion steps and diplomacy actions of each age;
- the age's growth curve and balance values.

A leading civ therefore cannot score the next age's legacy paths before the world reaches that age.

**Future Tech and Future Civic belong to one world (rule 2s).** The base game ends each age's trees with a repeatable
Future Tech and Future Civic. The joined trees have one pair, after the last Modern techs and civics. Up to version
0.11.0 this was the Modern pair in every world. Each completion moved the age of the world forward by 10 points, also
in an earlier world. At a load the engine applies each repeatable node of the new world again, once for each earlier
completion, so the next world started 10 points further for each one and gave the attribute points again (a player
report of 2026-12-23: a new age started at 17%). The engine skips a node that the new world does not define. So the
Antiquity and Exploration worlds now have a pair of their own (`NODE_TECH_CA_FUTURE_TECH_<age>`,
`NODE_CIVIC_CA_FUTURE_CIVIC_<age>`) at the same place in the trees, and no other world defines it. The pair gives the
attribute point and the victory points of that age's own Future items, and no age progress. The Future Civic keeps the
Modern item's Artifact (`MOD_MO_ARTIFACT`, a run-once grant), as in 0.11.0. The base game's Antiquity and Exploration
items also give age progress and a boost for the next age; the mod's pair does not. The Modern world keeps the
Modern pair. Proof: `scenarios/future_replay.js`; for a game updated from 0.11.0, `scenarios/update_0110.js`.

**Effects of a world system count only in their own world age (rule 2p).** The mod puts the content of every age into
every world, and its joined trees live across worlds. Two kinds of effect would then count where the base game never
counts them:

- **Victory points of a tree node.** At each world load the game attaches again the unlock rows of each node's current
  depth, and a victory point grant adds its points again. Up to version 0.8.0 every civ had Literacy's +2 science
  victory points three times by the Modern world, and each mastered Exploration tech twice (the victory point entries
  of the Modern test saves of 0.3.0 to 0.7.0). Now each victory point row of the trees names a copy that
  needs the world age of the node's own age (15 rows in the Modern world; 13 in the Antiquity and Exploration worlds,
  where the two Future items of rule 2s give that world's points at once). The base game guards its persistent wonder
  grants the same way. A node
  done in its own world gives its points once; a node done in an earlier world gives them at the load of its own world;
  a node done in a later world gives none, as in the base game, where the tree is gone by then.
- **Treasure fleets.** The effects that make treasure fleets (automatic treasure fleets of the Inca, Songhai and Havana
  Harbor, the espionage and diplomacy actions that spawn them, narrative rewards that grant one, the belief that turns
  them into relics) are Exploration data. Their copies in the Antiquity and Modern worlds need the Exploration world.
  The yields of treasure resources (the Pirate Republic's Haven, a kept resource of rule 2j) are not on this list and
  count in every world.

The rule finds the effects by type in the game data, so a DLC's rows are included; an effect that looks like one of
these systems but is in no list stops the build (`check_world_system_rows` also stops it when a victory point row has
no copy). Saved games: see [From 0.8.0 to 0.9.0](../saved-games.md#from-080-to-090).

**Projects that feed a world system (rules 2k and 2l).** 11 projects give victory points, or a legacy path or a
victory of their age requires them. The game forgets which projects a civ completed at each world transition, so up
to version 0.4.0 a civ built Chart the Stars and Spherical Earth again in each later world (a player report), with
their victory points, Altar purchases and attribute point each time. The mod now puts each project in one of two
groups, found in the game data (`project_groups` in `build_mod.py`):

- **Final projects (rule 2k): built only in their own world age, as in the base game.** A project is final when a
  victory requires it, when it grants legacy path points itself or needs a completed legacy path (a legacy path exists
  only in its world age), when it can be repeated, when it has no single tech unlock, or when a triumph of its age in
  the default triumph set needs it and has one winner (first player only). Today: Launch Rocket (the Modern science
  victory), Operation Ivy (the Modern military victory, and its triumph has one winner), Crewed Space Flight Prep
  (repeatable) and Break the Sound Barrier (its Modern science triumph has one winner). In other worlds a city cannot start them, and the tech tree does not show them.
  Why the one-winner rule: a tag has no date. Built early, every civ with the tag would qualify for the triumph on the
  same turn, at the world start, and the engine, not the first civ to complete the project, would pick the winner. As
  a final project, Break the Sound Barrier is a race in the Modern world, as in the base game.
- **Achievement projects (rule 2l): built at the civ's own age, in any world, once per game.** Today: Chart the
  Stars, Spherical Earth, Heliocentric Model, Invent Calculus, Trans-Oceanic Flight, Launch Satellite, Crewed Space
  Flight Research. A civ with the tech can build one in any world: a leading civ builds
  Heliocentric Model in the Antiquity world, and a lagging civ builds Chart the Stars in the Exploration world. When the
  project is complete, the civ gets a hidden narrative tag, and a civ with the tag cannot build the project again.
  Every check of the world age that a civ "completed" an achievement project reads "done": completed in this world,
  or the tag (`CA_ONCE_DONE_<project>`). The checks are the triumphs of the project's age and the Exploration science
  legacy card `CARD_AT_MO_SCIENTIFIC_4`, which pays economic points in the Modern world for each of Trans-Oceanic
  Flight, Launch Satellite and Crewed Space Flight Research. A project built early counts when the world reaches its
  age. For example, Heliocentric Model built in the Antiquity world and Invent Calculus built in the Exploration world
  earn the Exploration science triumph. The tag is an ordinary game mechanism (the base game's narrative chains read
  tags across ages), and no screen shows it.

Effect on play: a leading civ can collect an achievement's rewards early (victory points, the attribute point, naval
movement), and its triumph and card points count when the world reaches that age. No Modern triumph reads a tag. The
Modern science points of Trans-Oceanic Flight, Launch Satellite and Crewed Space Flight Research are kept from an
earlier world (the game keeps that score across ages: `StaticCarryover`; not tested in a game). The build finds the
checks in the game data, not by file name. It stops if an effect would unlock a gated project, or if a check cannot be
rewritten (a game patch). A check that only a DLC defines is not copied, because the mod's data also loads without
that DLC: today one Babylon narrative story about Chart the Stars, which keeps "completed in this world". The Race
triumph set, a setup option, is an open check (see [Known limits](../known-limits.md#open-checks)).

**Religious units follow religion (rule 2m).** Religions are founded and spread, with their beliefs, only in the
Exploration world. The base game's Modern world has no beliefs and no religion screen; religion lives on there only in
the founder's legacy cards, which pay for each city that follows the religion. The religious units (the Missionary, and
the unique Kahuna, Pedanda and Hoceepkileni) are therefore trained, bought and kept only in the Exploration world: in the
Antiquity and Modern worlds a city cannot train or buy them, and the game removes them at the load into the Modern
world, as in the base game. Up to version 0.4.0 they were content of every world: a leading civ could train missionaries
in the Antiquity world before any religion could exist, and in the Modern world a missionary's conversions earned nothing
but changed the cities that the legacy cards count (a player report). The generator finds the units in the game data
(`religious_units` in `build_mod.py`).

Some Exploration rules are not world systems, because they follow from ocean travel, which a civ gets at
its own Breakthrough: deep-ocean damage, and reaching the Distant Lands (landing, settling and meeting there; the one
system part that the mod treats as content, see [Vision](../vision.md#core-concepts) and [Ocean travel](../mechanics.md#ocean-travel)).
