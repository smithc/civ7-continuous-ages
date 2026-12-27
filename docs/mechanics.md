# Mechanics: what changes

[Documentation home](../README.md#documentation)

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
  Breakthrough. Only the end of the Modern part has the base game's repeatable Future Tech and Future
  Civic. In each world age each of them gives one attribute point and the victory points of that age's
  own Future item in the base game (Antiquity 2 science or 5 culture, Exploration 3 or 7, Modern 3 or
  10). The Future Civic also gives the Modern item's Artifact, also before the Modern world. Only in the
  Modern world do they also move the age forward (10 points of age progress for a human player). How
  often you completed them, and so their cost, starts again in each world.
- Civ-specific civic trees of a later age: a unique tree shows with the civ's Breakthrough tech, a
  Test of Time tree with its civic Breakthrough, and branch trees (Theology, ideologies) keep their
  base-game conditions. The Test of Time civic Syncretism (a legacy civ) also needs the Breakthrough
  tech, and works only in its own world age. See [Civs and ages](civs-and-ages.md#unique-content-civ-abilities-and-civic-trees).
  Up to 0.10.0 the Antiquity Syncretism still worked in later worlds
  ([Legacy civ building](reference/investigations.md#legacy-civ-building)).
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
| Units | Commanders are kept with their promotions (only commanders have promotions); other military units are remade as the new age's types, and units that the armies do not take back can be lost | Units and promotions carry over. A unit that the game removes at the load comes back; a unique commander comes back with its level, XP and promotions. See [unit exceptions](#units). |
| Cities | All cities except the capital become towns | Cities stay cities |
| Gold and influence | Capped | Not capped |
| Settlement cap | Kept (each age has a minimum) | Kept, and it rises at each transition: techs and civics add their +1 again (known limit U-CAP-AGAIN, see [Masteries](#masteries)) |
| Buildings and improvements | Kept; the base game's rules for older-age buildings apply | Kept; the same rules apply |
| Old-age resources | Removed from the map | Stay on the map, with the effects of their last valid age |
| Policies | The new age's trees replace the old ones | Every policy the civ has earned stays (see below) |
| Traditions | Kept | Kept |
| Civ | The civ takes a new civ (or keeps its civ with Test of Time) | Unchanged: the game still decides (see [Civs and ages](civs-and-ages.md)) |

### Units

Packed land units and ships return to their commander with their class preserved. A garrison of equal class and cost can exchange places with a packed unit. Aircraft return to their Aerodrome or Carrier Commander in the same way. A Squadron Commander gets its aircraft back on your first turn: it moves to the nearest free tile, because the game does not let it set its base on its old tile while its aircraft are there. Wait some seconds before you end that turn, so that the aircraft are in it: the game can remove aircraft that are outside a commander at the end of a turn. An empty Squadron Commander must establish its base again. At the age end the mod records how many units of each type every civ has (the unit inventory). At the load it makes again each unit that the game removed, for example a packed unique unit or a unique commander. The unit keeps its type when the civ can still have it (Rome keeps its Legions); else it takes the type that the game's own conversion gives. A unique commander that comes back gets its level and XP at the load. Your recorded promotions are given again on your first turn of the new world, when the game is ready for them (a promotion whose points you spent first is not given); an AI chooses its promotions again. The inventory is for single player; in multiplayer some removed units do not come back ([Settings](settings.md#other-settings)). Religious units leave at the Modern transition, and great people at each load, as in the base game. A Catch-up Research run left a converted Knight outside its army with the unit still alive. [Converted Knight](reference/investigations.md#converted-knight) · [Unit step and repacking](reference/mechanics.md#units).

### Cities, gold and influence

No city becomes a town, and gold and influence are not capped.

### Resources

Old resources keep the effects of their last valid age. For example, Salt still gives its unit-production bonus in Exploration. The usual assignment and improvement rules apply. At the Exploration transition the game replaces some island resources with treasure resources. Districts and improved tiles are protected from new-age resource placement. [Resource rules, including Earth maps](reference/mechanics.md#resources).

### Policies and traditions

- Each main-tree and branch-tree policy (Theology, the ideologies) is unlocked again for every civ
  that has completed its civic (to the depth that the policy needs). A transition can therefore not
  remove an earned policy.
- Traditions are kept.

### Masteries

A mastered tech or civic keeps its first-level bonuses across world transitions (rule 2n). A ship protected by Shipbuilding still has that protection in the next world. The settlement cap is a known exception to ordinary bonus accounting and can rise again at a transition. [Mastery rules and proof](reference/mechanics.md#masteries) · [Settlement-cap evidence](reference/engine-limits.md#u-cap-again) · [Updating a 0.5.1 save](saved-games.md#from-051-to-060-rule-2n).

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

Each tree's Breakthrough opens that age's content, even if the world is already further ahead. For example, a Mughal civ can train a Settler until its Modern Breakthrough opens the Zamindar. DLC content of every age is in every world too, and it loads only when you have its DLC: for example Bulgaria's Boyars have their data in the Modern world (so no extra units come back at the transition), and the Mausoleum at Halicarnassus can still be built in the Exploration world. With the Assyria DLC, every world uses Assyria's codex and relic unlocks. A civ past its Exploration Breakthrough can train the Fleet Commander after Astronomy, also in the Antiquity world. A civ past its Modern Breakthrough can train the Squadron Commander (after Flight) and the Carrier Commander (after Mobilization), and its Airfield gives an Aerodrome Commander, also in the Antiquity and Exploration worlds. Certain unique commanders still block the base Army Commander before their gate. [Civ-specific gates](civs-and-ages.md#unique-content-civ-abilities-and-civic-trees) · [Replacement pairs and commander exceptions](reference/mechanics.md#content-locked-by-civ-age) · [Town purchases that bypass unlocks](reference/engine-limits.md#u-town-purchase).

## Buildings across ages

- The game offers only buildings of the current world age (and ageless ones). The mod sets each
  building's age to the earlier of its own age and the world age. So a leading civ can build
  later-age buildings, and in a later world all earlier buildings can still be built.
- Old buildings stay after a transition, and a civ can build over them by choice, as in the base game.
- A building of the current world age cannot be built over, also by a civ ahead of the world
  ([U-OVERBUILD](reference/engine-limits.md#u-overbuild)).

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

| In the Antiquity world | What becomes possible |
| --- | --- |
| Exploration Breakthrough | Ships cross deep ocean and can meet distant civs. Until Shipbuilding, deep ocean ends a unit's turn and can damage it. |
| Shipbuilding mastery or Modern Breakthrough | Embarked land units, including Settlers, can cross deep ocean. They can land and settle in the Distant Lands. |
| Tonga's Tehina | This scout can cross and go ashore before a Breakthrough. It cannot found a settlement. |

A colony survives the transition. Trade still needs a connected route within range. Treasure resources, treasure fleets and Exploration legacy paths wait for the Exploration world. In the 0.8.0 release set no AI founded a distant colony in Antiquity at normal research costs. Accelerated games showed that the AI can do it. [Ocean rules 6b–6d and tested conditions](reference/mechanics.md#ocean-travel).

## World systems

Crises, legacy paths, triumphs, treasure fleets, independent powers, discoveries, religion, victories and age balance follow the world. Independents draw units from what major civs have unlocked. Final victory projects and one-winner projects run in their own world age. Achievement projects can be completed once per game when the civ qualifies, and their triumph counts when the world reaches the appropriate age. Missionaries and their unique equivalents can be trained and kept only in the Exploration world. The victory points of a tech or civic count only in the world of that node's age, once (a civ that completes the node in a later world gets none, as in the base game), and treasure fleets are made only in the Exploration world, also by effects of other ages (the gold of the Pirate Republic's Haven for each Treasure resource counts in every world). [Project lists, religion and world rules](reference/mechanics.md#world-systems).

## The civ age banner

A small banner shows "Your age: X · World age: Y", by default at the top center of the screen. It and its
option are the only new interface elements.

Its place is an option: **Options > Interface > Continuous Ages > Age banner position**. The choices are Top
center (the default), Top center lower, Top left, Top right, Bottom left, Bottom center, Bottom right, and
Hidden. Choose another place if the banner covers the banner of another mod (a player report). The choice is
kept between game sessions (in the game's UI storage), and it changes the banner at once. Proof:
`scenarios/banner_position.js`.
