# Mechanics: what changes

This page lists each game mechanic that the mod changes, compared with the base game.

## Contents

- [Research](#research)
  - [Joined tech and civic trees](#joined-tech-and-civic-trees)
  - [The Breakthrough techs](#the-breakthrough-techs)
  - [Civics](#civics)
- [The world transition: no reset](#the-world-transition-no-reset)
  - [What is kept](#what-is-kept)
  - [Units](#units)
  - [Cities, gold and influence](#cities-gold-and-influence)
  - [Resources](#resources)
  - [Policies and traditions](#policies-and-traditions)
  - [Masteries](#masteries)
  - [Governments](#governments)
  - [Legacy cards](#legacy-cards)
- [Content locked by civ age](#content-locked-by-civ-age)
- [Buildings across ages](#buildings-across-ages)
- [Unit upgrades across ages](#unit-upgrades-across-ages)
- [Ocean travel](#ocean-travel)
- [World systems](#world-systems)
- [The civ age banner](#the-civ-age-banner)

## Research

### Joined tech and civic trees

In the base game each age has its own tech tree and civic tree. In this mod:

- The main techs of all three ages form **one tech tree**.
- The main civics of all three ages form **one civic tree**.
- The trees have the same id in every world age, so completed research stays completed across world
  transitions.

A civ can research techs and civics of a later age before the world reaches that age, but only after
the Breakthrough of that tree (see below).

### The Breakthrough techs

Two techs are new:

| Tech | Requires | Cost (standard speed) | Opens |
| --- | --- | --- | --- |
| **Exploration Breakthrough** | Iron Working, Mathematics, Navigation | 885 | The first Exploration techs (Astronomy, Cartography, Machinery) |
| **Modern Breakthrough** | Gunpowder, Urban Planning | 4350 | The first Modern techs (Academics, Military Science, Steam Engine) |

A civ's age is the age of its last Breakthrough tech:

- no Breakthrough: Antiquity;
- Exploration Breakthrough: Exploration;
- Modern Breakthrough: Modern.

The civ's age controls its later-age content: units, buildings and improvements that techs unlock,
starter items, civ abilities, unique items, and ocean travel (see
[Content locked by civ age](#content-locked-by-civ-age)).

### Civics

The civic tree has its own Breakthrough of each age. A civ researches it with culture, as any civic:

| Civic | Requires | Cost (standard speed) | Opens |
| --- | --- | --- | --- |
| **Exploration Breakthrough** | Commerce, Entertainment, Organized Military, Philosophy (the last Antiquity civics) | 900 | Economics and Piety (the first Exploration civics) |
| **Modern Breakthrough** | Imperialism, Social Class, Sovereignty (the last Exploration civics) | 2520 | Modernization, Natural History, Social Question (the first Modern civics) |

- The two trees are independent. A civ with strong culture can research Exploration civics, and use
  what they unlock (policies, wonders, buildings), before its Exploration Breakthrough tech. A civ
  with strong science can be in a later age in techs than in civics.
- So culture always has a use: after the last civics of an age, the civ researches the next civic
  Breakthrough. Only the last age has the base game's repeatable Future Civic (and Future Tech).
- Civ-specific civic trees of a later age: a unique tree shows with the civ's Breakthrough tech, a
  Test of Time tree with its civic Breakthrough, and branch trees (Theology, ideologies) keep their
  base-game conditions. The Test of Time civic Syncretism (a legacy civ) also needs the Breakthrough
  tech, and works only in its own world age. See [Civs and ages](civs-and-ages.md#unique-content-civ-abilities-and-civic-trees).
- Why no tech prereq on a civic: the game never opens a prereq that is in another tree. Up to
  version 0.2.1 the first civics of each later age needed the Breakthrough tech, and no civ could ever
  research an Exploration or Modern civic (a player report; iterations 20261029-141650 and 142802).

Optional: with the **Catch-up Research** setup option, techs and civics of ages before the world age
are faster to research. See [Settings](settings.md#catch-up-research-mod-option).

## The world transition: no reset

The world transition happens as in the base game, when the world's age progress is complete. The mod
replaces the game's transition script with a copy that has the reset steps removed.

### What is kept

| Item | Base game | Continuous Ages |
| --- | --- | --- |
| Techs and civics | Each age has new trees | Kept (one joined tree) |
| Units | Commanders are kept with their promotions (only commanders have promotions); other military units are remade as the new age's types, and units that the armies do not take back can be lost | Kept as they are: type and position, and packed units stay in their commander's army; commanders with their promotions. Religious units are removed at the Modern load (rule 2m) |
| Cities | All cities except the capital become towns | Cities stay cities |
| Gold and influence | Capped | Not capped |
| Settlement cap | Kept (each age has a minimum) | Kept, and it rises at each transition: techs and civics add their +1 again (known limit U-CAP-AGAIN, see [Masteries](#masteries)) |
| Buildings and improvements | Kept; the base game's rules for older-age buildings apply | Kept; the same rules apply |
| Old-age resources | Removed from the map | Stay on the map, with the effects of their last valid age |
| Policies | The new age's trees replace the old ones | Every policy the civ has earned stays (see below) |
| Traditions | Kept | Kept |
| Civ | The civ takes a new civ (or keeps its civ with Test of Time) | Unchanged: the game still decides (see [Civs and ages](civs-and-ages.md)) |

### Units

- Every unit is kept as it is, except religious units: the game removes them at the load into the Modern world
  (rule 2m, see [World systems](#world-systems)).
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
  back into their armies (run 20261124-224126-w1; without the fix, none: 20261124-224407-w1). One case is still
  open: at a civ change the game removes a unique unit of the previous civ that is packed in an army (for example a
  Medjay), and no replacement comes back ([Known limits](known-limits.md#open-checks)).
- The game also creates replacement units for some units ("shadows"). The mod uses a shadow only to
  replace a unit that the game removed (for example a unique unit of the civ's previous civ). The
  replacement keeps the removed unit's class, and it is the best unit of that class that the civ
  can build in its own age.

### Cities, gold and influence

No city becomes a town, and gold and influence are not capped.

### Resources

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

### Policies and traditions

- Each main-tree and branch-tree policy (Theology, the ideologies) is unlocked again for every civ
  that has completed its civic (to the depth that the policy needs). A transition can therefore not
  remove an earned policy.
- Traditions are kept.

### Masteries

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
    they are. Whether a civ at the first level gets one again at a transition is an open check
    ([Known limits](known-limits.md#open-checks)).
  - The **settlement cap** is the opposite case. The game carries the cap number across a transition by
    itself (the base game gives each age a minimum, not a reset). So a mastered tech keeps its +1 without
    any bonus attached. An unlock at the level the civ has now is attached again at each load, on top of
    the carried number: a tech with no mastery (Irrigation), a tech at its first level (Feudalism), or a
    +1 that the mastery gives (Mass Production). So each civ gains settlement cap at each transition: 2
    to 5 and 5 to 10 in one whole game. This is a known limit (U-CAP-AGAIN in
    [Known limits](known-limits.md#engine-limits)), in every version so far.
- Proof: `scenarios/mastery_unlocks.js` (normal research), `scenarios/mastery_census.js` (every row on the
  joined trees, both transitions) and `scenarios/update_051.js` (a game saved with 0.5.1); see
  [Testing](testing.md). A game
  saved with 0.5.1 gets the lost bonuses back at its next world transition
  ([Known limits](known-limits.md#updating-a-game-in-progress)).

### Governments

At a world transition, every civ takes a government of the new world age, as in the base game: the
government choice lists only the world age's governments, and the AI takes one of them too. Up to version
0.3.0 the AI often kept or took a government of another age, because the mod loads the governments of all
ages and the AI follows its civ's favourite government (for example Egypt kept Oligarchy in the Modern
world, and a Time-Tested Mughal took Bureaucratic Monarchy in Antiquity). The test runs check it
(`GOV-AGE`).

### Legacy cards

Legacy cards are chosen at a world transition as in the base game. Some advanced start cards and
transition legacy cards grant a named tech or civic of the new age (for example the science legacy
card that unlocks Academics). For a civ behind its Breakthrough, that grant now waits: the civ gets
the tech when it researches the Breakthrough tech, and the civic when it researches the civic
Breakthrough (for example the Exploration Dedication that grants Piety). (18 card grants: 7 civics,
11 techs.)

## Content locked by civ age

A civ can use content of its own age and of earlier ages. Content of a later age needs that age's
Breakthrough. This applies even after the world has moved on:

- techs of a later age, and units, buildings, improvements, wonders and projects that they unlock (the projects
  that feed a world system, and religious units, have their own rules: see [World systems](#world-systems));
- civics of a later age, and what they unlock, need the civic Breakthrough of that age (see
  [Civics](#civics));
- "starter" units and buildings that a later age gives at its start;
- civ-specific content (see [Civs and ages](civs-and-ages.md)).

A lock never takes away what the base game gives. A unique unit of a later age that replaces a base
unit of an earlier age (for example Mughal's Zamindar, which replaces the Settler) does not block the
base unit before the civ's Breakthrough: the civ trains the Settler. After the Breakthrough the civ
trains the Zamindar and not the Settler, as in the base game. Up to version 0.3.0 such a civ could
train neither (a player report: Mughal had no Settlers in Antiquity). The rule covers 9 pairs: the
Settler (Norman, Dai Viet, Mughal), the Merchant (Ming, Songhai, England, Qing) and the Scout (Inca,
Nepal). The generator finds the pairs in the game data.

The unique army commanders (Mongolia, Bulgaria, Buganda, Joseon, Qajar) are left out. The game keeps
commanders at a world transition. When a civ takes a new civ, the game uses the same data row to
convert the old civ's unique commander to an Army Commander, with its promotions. Without the row,
the game removed the commander (iterations 20261031-155019 and 161244). So these civs have no Army
Commander before their Breakthrough, as in version 0.3.0 (see
[Known limits](known-limits.md#engine-limits)).

When a civ takes a new civ, a unit of one of the 9 pairs is not converted: the game removes it. Its
shadow then makes the base unit (a Sokeman comes back as a Settler, a Mandarin as a Merchant), as the
base game does for a removed unit.

## Buildings across ages

- The game offers only buildings of the current world age (and ageless ones). The mod sets each
  building's age to the earlier of its own age and the world age. So a leading civ can build
  later-age buildings, and in a later world all earlier buildings can still be built.
- Old buildings stay after a transition, and a civ can build over them by choice, as in the base game.

## Unit upgrades across ages

The base game has no upgrade from one age's units to the next age's units, because its transition
remakes armies. With every unit kept, the mod adds these upgrades:

| Class | Antiquity unit | Upgrades to (Exploration) | Exploration unit | Upgrades to (Modern) |
| --- | --- | --- | --- | --- |
| Infantry | Phalanx | Swordsman | Pikeman | Line Infantry |
| Ranged | Archer | Heavy Archer | Arquebusier | Field Cannon |
| Siege | Ballista | Catapult | Bombard | Mortar |
| Cavalry | Horseman | Courser | Lancer | Cuirassier |
| Naval | Quadrireme | Cog | Galleon | Frigate |

An upgrade needs the civ to be able to build the target unit, so the age gates apply.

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
  [Vision](vision.md#core-concepts)): the setting is off in the Antiquity world, and a civ that can cross the ocean can
  land, settle and meet there, as an Exploration civ can.
  - Who gets there: a civ's ships cross deep ocean from its Exploration Breakthrough (so it meets the civs there then);
    its land units, Settlers among them, from deep-water embarkation (Shipbuilding mastered, or the Modern Breakthrough;
    rule 6c). No map type of the game setup joins the two halves by land or shallow water (live checks of 2026-12-03 and
    2026-12-04; see [Known limits](known-limits.md), U-DISTANT-WORLD). The one unit that crosses before the Breakthrough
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
    civ of the Distant Lands in the Antiquity world is not tested ([Known limits](known-limits.md#not-tested)).
  - The Distant Lands' systems stay with the world: treasure resources and treasure fleets, the Exploration legacy paths,
    and victories start with the Exploration world. A town founded there in Antiquity is kept through the world
    transition, as every settlement is.
  - Proof: `scenarios/distant_land.js` (with `--disable-rule 6d` the units stay on the water), `scenarios/meet_distant.js`
    and `scenarios/distant_transition.js` (see [Testing](testing.md)); in whole games the report section "Distant Lands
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
  "deep ocean does not end the move") in the next world (a player report). See [Masteries](#masteries).
- Proof: the scenario tests `scenarios/ocean_damage.js` and `scenarios/meet_distant.js` (see
  [Testing](testing.md)). AI civs seldom sail deep ocean in Antiquity, so autoplay runs show it only sometimes.
- The Exploration civs' free ship comes once per civ, at the later of its Exploration Breakthrough
  and the Exploration world.

## World systems

These systems stay with the world age and start at the world transition, as in the base game:

- crises;
- legacy paths, triumphs, and golden and dark ages;
- treasure fleets and the Distant Lands' systems (their treasure resources and legacy paths; reaching the land itself
  is content, rule 6d in [Ocean travel](#ocean-travel));
- independent powers and discoveries. The base game replaces every city-state and independent at each world
  transition. In the `MINORS` records of game 1.5.1, the new world's independents have no tech and a starter army,
  with the mod (run 20261110-114253-w1) and with the control build (-w2). The `RELOADMINOR` record of the transition
  script (city-states only: the game's loop skips independents) found no city-state at either load of -w1. The mod
  keeps this. Independents never research (0 nodes all game, mod and base game), and their units do not follow their
  own techs: they get the units that enough major civs have unlocked. A world's starter units (Exploration: Swordsman,
  Heavy Archer, Courser, Catapult, Cog; Modern: Line Infantry, Cuirassier, Field Cannon, Mortar, Frigate) need no tech
  in the base game, and the Breakthrough in the mod, so early in a world the mod's independents field older units than the base
  game's (see U-INDEPENDENT-TIER in [Known limits](known-limits.md#engine-limits));
- the final victories (Modern world);
- religion steps and diplomacy actions of each age;
- the age's growth curve and balance values.

A leading civ therefore cannot score the next age's legacy paths before the world reaches that age.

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
triumph set, a setup option, is an open check (see [Known limits](known-limits.md#open-checks)).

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
system part that the mod treats as content, see [Vision](vision.md#core-concepts) and [Ocean travel](#ocean-travel)).

## The civ age banner

A small banner shows "Your age: X · World age: Y", by default at the top center of the screen. It and its
option are the only new interface elements.

Its place is an option: **Options > Interface > Continuous Ages > Age banner position**. The choices are Top
center (the default), Top center lower, Top left, Top right, Bottom left, Bottom center, Bottom right, and
Hidden. Choose another place if the banner covers the banner of another mod (a player report). The choice is
kept between game sessions (in the game's UI storage), and it changes the banner at once. Proof:
`scenarios/banner_position.js`.
