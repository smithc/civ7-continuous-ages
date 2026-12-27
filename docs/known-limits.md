# Known limits and open items

[Documentation home](../README.md#documentation)

These limits come from the game engine. Each one is named in the test reports. None of them is a
reset of a civ's progress except where noted. Each name links to its full record.

In a test with Catch-up Research, a converted Knight came back outside its army, but it was not lost
([Converted Knight](reference/investigations.md#converted-knight)).

## Contents

- [Engine limits](#engine-limits)
- [Updating a game in progress](#updating-a-game-in-progress)
- [Not tested](#not-tested)
- [Open checks](#open-checks)
- [Ideas not built](#ideas-not-built)

## Engine limits

| Limit | Effect in play |
| --- | --- |
| [Half swap](reference/engine-limits.md#half-swap) | A civ behind its Breakthrough can get a new civ's name before its unique content. Mostly cosmetic. Avoid it by keeping your civ, or with the AI option Persistence. |
| [Cross-tree prerequisites](reference/engine-limits.md#cross-tree-prerequisites) | The game never opens a prerequisite in another tree. The civic tree has its own Breakthroughs for this reason. |
| [U-CIVTREE](reference/engine-limits.md#u-civtree) | A civ that keeps its civ can lose 2 to 4 completed civics of its Antiquity civ tree. A small reset: 150 to 250 culture per civic to research them again. |
| [U-UNIQUE-COMMANDER](reference/engine-limits.md#u-unique-commander) | The game removes some unique commanders at a load, with their promotions: almost always for a civ that keeps its civ, sometimes at a civ change. The mod makes the commander again in single player, with its level and XP, and gives its promotions again. In multiplayer it stays lost. |
| [Commander conversion](reference/engine-limits.md#commander-conversion) | The game converts a kept commander to the new civ's unique commander. Cosmetic. |
| [U-COMMANDER-GAP](reference/engine-limits.md#u-commander-gap) | A civ whose unique commander replaces the Army Commander cannot train an Army Commander before its Breakthrough. |
| [U-POLICY-LOAD](reference/engine-limits.md#u-policy-load) | At the Modern load the game gives every civ the Exploration main-tree policies, earned or not. Policies change; none are lost. |
| [U-GREAT-PERSON](reference/engine-limits.md#u-great-person) | The game removes every great person at each load. Plague Physicians end with their crisis (U-CRISIS-UNIT). As in the base game. |
| [U-LEVY](reference/engine-limits.md#u-levy) | A levy from an independent can give a major civ a later-age unit before its Breakthrough. Rare. |
| [U-TOWN-PURCHASE](reference/engine-limits.md#u-town-purchase) | A town that may buy buildings of a tag can buy some later-age buildings early, with gold. Base-game behavior. |
| [U-INDEPENDENT-TIER](reference/engine-limits.md#u-independent-tier) | Early in a later world, independents have older units than in the base game, until enough major civs pass the world's Breakthrough. |
| [U-CAP-AGAIN](reference/engine-limits.md#u-cap-again) | Each civ gains settlement cap again at each world transition. |
| [U-ARMY-GARRISON](reference/engine-limits.md#u-army-garrison) | An army can come back with a city's garrison of the same class and cost in place of its own unit. That unit then stands in the city. |
| [U-DISTANT-WORLD](reference/engine-limits.md#u-distant-world) | The engine blocks the Distant Lands with one setting for the whole Antiquity world. The mod turns it off; the ocean gate keeps the effect per civ. Tonga's Tehina can go ashore early. |
| [U-OVERBUILD](reference/engine-limits.md#u-overbuild) | A civ ahead of the world cannot build over a building of the current world age: for example, no Observatory over a Library or Academy in the Antiquity world. It can build the new building on another tile. After the next world transition it can build over them, as in the base game. |

## Updating a game in progress

[Updating a saved game](saved-games.md) says, for each version, what changes in a game saved with the
version before.

## Not tested

- **Human play at a transition.** The screens a person uses at a world transition (civ choice,
  government choice, legacy cards) were used by hand in one game through the Antiquity to Exploration
  transition (0.4.0, 2026-11-01). The release records of 0.5.0, 0.6.0 and 0.7.0 name a hand test
  through a transition, but not which screens were used. The hand test of 0.8.0 is not done yet. No
  hand test went through the Modern transition. Scripted games do not use these screens. Please report
  problems with them. See the [release records](releases.md) and [how live tests
  work](reference/scenarios.md#how-live-tests-work). The unit inventory (0.9.0) is written when the age ends;
  that event comes in the scripted games too, but no game with a person at these screens has used it yet.
- **Rule 6d, the parts without a test** (see U-DISTANT-WORLD):
  - a trade route to a civ of the Distant Lands in the Antiquity world. No run made one, also not in the Exploration
    world: a town of slot 0 four plots from a distant capital was not in its trade network (20261203-213459-w1
    Exploration, 213714-w1 Antiquity);
  - what the world setting does to victories and Antiquity legacy paths (its name is `NoVictoriesSecondaryHemisphere`;
    no reader in victory code was found, but the search was not complete);
  - a city that changes owner between the two hemispheres in the Antiquity world (by conquest or revolt; the setting is
    read next to the revolt code);
  - Tonga's Tehina in the Distant Lands beyond going ashore (befriending independents, discoveries there);
  - whether a town founded there in the Antiquity world counts for the Exploration legacy path of Distant Lands
    settlements. The script call `LegacyPaths.getScore` read 0 for it at the load and 3 turns later
    (20261203-234103-w1), but also for a town founded on the first turn of an Exploration game (5 turns,
    20261204-001526-w1), so the call does not show these points.
- **Multiplayer.** There the unit inventory is off: the UI writes it, and in multiplayer each client would
  write it on its own. The [shadow plan](reference/mechanics.md#units) alone decides which units come back. A unit that the game removes with no
  shadow, and a lost unique commander, do not come back. Units of a legacy civ (Syncretism) at a load were not
  tested with the shadow plan alone.
- A whole game that starts in Exploration or Modern (some live scenarios use an Exploration start). See
  [Settings](settings.md#start-age-and-civ-selection-at-game-start).
- Whole games on maps other than Continents and Earth. For rule 6d, a search on 15 script maps and both
  Earth maps found no land or shallow-water path between the hemispheres
  ([U-DISTANT-WORLD](reference/engine-limits.md#u-distant-world)).
- The new map **Randomized Earth** (game 1.5.1) in a whole game. Its transition takes the generic resource
  step, as on every map.
- The **Catch-up Research** option (see [Settings](settings.md#catch-up-research-mod-option)): costs in
  the Modern world and of civ-specific civic trees (also the DLC civ trees, new in 0.9.0) were not measured.
- **A game with only some DLC.** The copies of DLC content of other ages (rule 2o) load only with their DLC. The
  build checks every DLC set offline, and the games with all DLC loaded the copies. No game with a DLC turned off
  or not owned was played. Players with different DLC in one multiplayer game: not tested either. A worker can now
  turn one DLC off for a test game (`--dlc-off`, see [Tools](reference/tools.md)).
- **Treasure fleets in the Antiquity and Modern worlds (rule 2p).** The effects that make treasure fleets (for example
  the Inca's Qhapaq Nan, Havana Harbor) count only in the Exploration world. Only the build check shows it: each copy
  of such an effect in the other worlds needs the Exploration world (`check_world_system_rows`). No game step could
  read the effect: its modifier was never in the active modifier list, also in the Exploration world.
  For the player: a civ in Exploration before the world gets no treasure fleets from such an ability until the world
  reaches Exploration, and the ability's text in the game does not say this.
- **An AI's Squadron Commander at a transition (rule 2t).** Only the human's UI can order it to set its base again. An
  AI's aircraft stay on its plot. At the end of the turn the game moves them to another commander with room, or removes
  them when none has room (seen for slot 0 without the order: 20261227-125437-w4, 142243-w1). AI civs train Squadron
  Commanders in the Modern world, but no run had one at a transition.
- **The great people that game update 1.5.1 moved into civ abilities** (Alim, Conquistador, Saga Hero, Jacobin,
  Revolucionario, Uparat): the build gates their grant modifiers with rule 5e (`CA_GATE_TRAIT_MOD_GRANT_*`), and in run
  20261110-114253-w1 Abbasid (Persia's new civ, behind its gate) had 0 of 5 gated modifiers active at the Exploration
  load. No game has shown such a grant fire after the civ's Breakthrough.

## Open checks

| Check | What is known, what is open |
| --- | --- |
| [Converted Knight](reference/investigations.md#converted-knight) | In two Catch-up +100% runs, one converted unit was not put back into its army. The unit was kept. |
| [Scouts outside their army](reference/investigations.md#scouts-outside-their-army) | When Maya becomes another civ, its Jaguar Slayers in an army become Scouts. The game takes only one of them back into the army. The others stand next to it; none is lost. |
| [Modern first-turn projects](reference/investigations.md#modern-first-turn-projects) | On game 1.5.1.41, in 2 of 3 runs, the capital could start no project on the first turn of the Modern world. It can on the next turn. |
| [One-time grants](reference/investigations.md#one-time-grants) | Victory points were given again at each world load (rule 2p since 0.9.0), and so were the effects of Future Tech and Future Civic (rule 2s since 0.12.0), also their run-once attribute points. Open: other run-once grants (units, great works). |
| [Settlement cap](reference/investigations.md#settlement-cap) | The cap rises again at each transition (U-CAP-AGAIN). Open: other sources than the tech and civic unlocks. |
| [Mastery values](reference/investigations.md#mastery-values) | Rule 2n: some modifier values and the civ-tree rows are not tested in a game. |
| [AI after debug grants](reference/investigations.md#ai-after-debug-grants) | A crash when the AI plays a civ with many granted nodes, in a test setup only. The cause is not known. |
| [Legacy civ building](reference/investigations.md#legacy-civ-building) | Up to 0.10.0 a civ that kept its civ could get a second legacy civ in a later world, with its unique buildings, before its Breakthrough (rule 5j's Antiquity node was not gated). Fixed in 0.11.0. Since then the Antiquity Syncretism civic, which comes back in later worlds, costs culture there and gives nothing. Open: Antiquity attribute civics done again in a later world (their traditions are not checked); the first case of 2026-11-07 (a legacy civ chosen in the Antiquity world). |
| [Race triumph set](reference/investigations.md#race-triumph-set) | A shared requirement set can give a race triumph at world start. Not tested with a Race on. |
| [AI triumphs](reference/investigations.md#ai-triumphs) | The scenarios test slot 0. No AI completed a project early in the game that was checked. |
| [Military resource balance](reference/investigations.md#military-resource-balance) | Kept Iron and Salt keep their combat and production effects in later worlds. The effect on balance is not measured. |
| [Mirroring civ choice](reference/investigations.md#mirroring-civ-choice) | An AI civ of a later age took a civ of an earlier age. Not compared with the base game yet. |

Hangs and crashes of test games come from the base game; see [Hangs and crashes in test
games](reference/tools.md#hangs-and-crashes-in-test-games).

## Ideas not built

- **Two whole-game checks (for the version after 0.11.0; the user's choice, 2026-12-18).** (1) Each Syncretism civ
  choice in `RandCalls.csv` follows a completed Syncretism node that is valid in that world (`Game_Gossip.csv`): the
  world's own node past the gate, the Antiquity node only in the Antiquity world. Today the leak check sees a wrong
  choice only when the AI builds a legacy civ's item. (2) Aerodrome Commanders equal Airfields per player at each age
  end (the `UNITS` and `CONS` records have the data).

- **Cheap re-research for U-CIVTREE.** One modifier per Antiquity civ tree, with a large research
  speed-up (`EFFECT_PLAYER_ADJUST_PROGRESSION_TREE_EFFICIENCY`) for civs past the Exploration
  Breakthrough. Lost civics would come back in about a turn. Limit: the game keeps no record of which
  civics were lost, so a civ past its Breakthrough would get all its old civ-tree civics cheaply.
  The Catch-up Research option (off by default) covers this in part: with it on, lost civics of an
  earlier age cost half or two thirds of the turns.
