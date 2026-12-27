# Updating a saved game

[Documentation home](../README.md#documentation)

Find the version you played in the left column. If you skipped versions, read each step between them.
Each section says what a load test showed and what is inferred but not tested.

| Upgrade | What to expect |
| --- | --- |
| [From 0.11.0 to the next version](#from-0110-to-the-next-version) | The next world age starts at its normal progress, also when you completed Future Tech or Future Civic before the update. Aircraft stay with their commander from the next transition. |
| [From 0.10.0 to 0.11.0](#from-0100-to-0110) | Squadron and Carrier Commanders can be trained at the load. An Airfield built before the update in an earlier world gets no Aerodrome Commander. The Antiquity Syncretism gives no legacy civ in a later world; a legacy civ already taken stays. |
| [From 0.9.0 to 0.10.0](#from-090-to-0100) | The Fleet Commander fix applies at the load, also for a civ that already has Astronomy (tested with a save made with the rules of 0.9.0). |
| [From 0.8.0 to 0.9.0](#from-080-to-090) | The unit inventory starts at the next age end; the DLC copies apply at the load. Five 0.8.0 saves loaded and played 20 turns. |
| [From 0.7.0 to 0.8.0](#from-070-to-080) | 0.8.0 applies the Distant Lands change when a 0.7.0 save loads. |
| [From 0.6.0 to 0.7.0](#from-060-to-070) | Repacking begins at the next world transition. A civ that already unlocked ocean travel may still have to wait for Exploration. |
| [From 0.5.1 to 0.6.0 (rule 2n)](#from-051-to-060-rule-2n) | Mastery bonuses come back with later research and at the next world transition. A specialist or tradition bonus can temporarily double. |
| [From 0.5.0 to 0.5.1](#from-050-to-051) | Enable the mod again after the game update. A removed narrative modifier affects saves in which its story fired. |
| [From 0.4.0 to 0.5.0](#from-040-to-050) | Achievement projects unlock at the next transition. An update during Modern can leave those projects locked for the rest of the game. |
| [From 0.3.0 to 0.4.0](#from-030-to-040) | An AI government already chosen under the old rules lasts until the next transition. |
| [From 0.2.1 to 0.3.0](#from-021-to-030) | Later-age civics open at load. Banked culture can finish one civic per turn for a while. |

## From 0.11.0 to the next version

Rule 2s gives the Antiquity and Exploration worlds their own Future Tech and Future Civic, and rule 2t adds the aircraft
classes to the transition tables. Both apply when the save loads. No saved id is removed (`tools/savecompat.py --old <the
published 0.11.0 zip>`, 2026-12-27: compatible).

- **Future Tech and Future Civic.** In an Antiquity or Exploration world, the count of earlier completions starts again
  at 0, and research in progress on the old items is not kept as progress on the new ones (inferred). The next world age
  starts at its normal progress, also when an item was completed before the update: `update_0110.js` loads saves made with
  the rules of 0.11.0 in both worlds (20261227-132842-w2, 133412-w2). What 0.11.0 already added to the current age stays. The victory
  points that 0.11.0 held back for the Modern world are not given for those earlier completions.
- **Aircraft.** They stay with their commander from the next transition. Aircraft that an earlier transition put in the
  capital stay there until you move them.

## From 0.10.0 to 0.11.0

Rule 2r adds the rows of the Squadron, Carrier and Aerodrome Commanders to the Antiquity and
Exploration worlds and removes 2 Civilopedia page excludes there; rule 5j re-targets one unlock row of the Antiquity
Syncretism and adds one modifier in the Exploration and Modern worlds. No saved id is removed
(`tools/savecompat.py --old <the published 0.10.0 zip>`, 2026-12-18, on the candidate with both rules: compatible). A
game saved with 0.10.0 gets the types when it loads: in
`update_0100.js` a civ that got the Modern Breakthrough, Flight and Mobilization in the Exploration world before the
update can train both commanders after the load (20261218-191736-w1; the save from `make_save_0100.js`, 191534-w1).
The Airfield that it bought before the update stays without an Aerodrome Commander, also after a turn: the Airfield
grants its commander once, when it is built, and that grant ran when the type did not exist (same run). In the
autoplay runs of 0.9.0 and 0.10.0, no such Airfield had a commander at the Modern start ([evidence](reference/mechanics.md#content-locked-by-civ-age)).
A new Airfield gives its commander in a new game (`modern_commanders.js`); in an updated save this is inferred, not
tested (`update_0100.js` buys no new Airfield). The mod does not repair the old Airfields (decided 2026-12-18: a repair
at the load would need a script that makes a static unit for its building, which is not tested, for a one-time loss).

Rule 5j: after the load, the Antiquity Syncretism gives no legacy civ in a later world (the row is read at each load;
`aq_syncretism_load.js` tests it at a transition load, not at an update). Inferred, not tested: a legacy civ that a
civ already took from it under 0.10.0 stays, and a choice that was already open when the game was saved stays open
until it is used or the world changes (the modifier was already attached).

## From 0.9.0 to 0.10.0

Rule 2q changes one row of the `Units` table. The game loads table rows from the mod's files at each load, so a game
saved with 0.9.0 gets the fix when it loads. A civ that got Astronomy before the update can train the Fleet Commander
after the load, with no new research: `update_090.js` loads a save made with the rules of 0.9.0 (20261215-174443-w1;
on a build without rule 2q the same save fails, 20261215-172428-w1). Five saves of a 0.9.0 autoplay game (Antiquity
turns 100 and 135, Exploration turns 60 and 135, Modern turn 60) loaded and played 20 turns with rule 2q (set
20261216-135323), and again with the released rules (set 20261217-001127, 963b0c8). The two rule 2c changes act in the scripts and apply from
the next world transition.

## From 0.8.0 to 0.9.0

Five saves of a 0.8.0 autoplay game loaded with 0.9.0 and played 20 turns (set 20261207-031401, see
[0.9.0](releases/0.9.0.md)). What follows from how each change works:

- **The unit inventory** is written when an age ends and read at the next load. Its narrative tag rows are table
  rows, which the game loads from the mod's files at each load. A game saved with 0.8.0 therefore gets the record at
  the end of its current age, and the transition after that uses it. The new shadow plan is in the transition
  script, so it also applies from the next transition. The same holds for the commander slots (level, XP and
  promotions).
- Units lost at earlier transitions do not come back.
- **Rule 2p (effects of a world system)** changes unlock rows and adds modifiers. The new modifiers attach at the next
  world transition, so until then the game keeps its current victory point and treasure-fleet effects. Victory points
  that a game got again at earlier transitions stay.
- **The DLC copies (rule 2o)** are table rows and modifier definitions, so they apply when the game loads. New
  modifiers attach only at the next world transition (engine fact, see [From 0.4.0 to 0.5.0](#from-040-to-050)).
  With the Assyria DLC, the Exploration and Modern worlds switch to Assyria's codex and relic unlocks: a civ that
  already got a codex from a node can get one more at the next transition (likely, not tested). Iron Working
  mastered before the update and already lost at the Exploration load stays lost until it is researched again.
- `tools/savecompat.py --old <the published 0.8.0 zip>`: compatible on the DLC-copies branch (offline, commit
  e91ff61). Not run on the merged build yet.

## From 0.7.0 to 0.8.0

- **Rule 6d (the Distant Lands in the Antiquity world)** is table rows only: the world setting and the AI rows. The
  game builds its database from the mod's files at each load, so a game saved with 0.7.0 in the Antiquity world gets the
  rule when it loads: `distant_loaded.js` with the 0.7.0 save `CA_V070_00_0100` (turn 99) found the block off and the AI
  rows in the database (20261204-025704-w1; without the rule the block was on and the rows missing: 025839-w1), and in
  the release set the two Antiquity saves of 0.7.0 played on with all 6 AI civs starting the operation after the load
  (20261204-024923-w6, 024907-w5). No modifier was added or removed, so nothing waits for the next transition.
- `tools/savecompat.py --old <the published 0.7.0 zip>` (2026-12-04, game 1.5.1.41): compatible, no saved id removed;
  the Antiquity world changes one `Ages` row and adds the rule's 17 AI rows.

## From 0.6.0 to 0.7.0

- **Units packed in a commander** stay packed at every world transition after the update. The change is in the
  transition script, which runs at the transition, so a game saved with 0.6.0 gets it at its next transition. An army
  that came back empty before the update stays empty: pack its units again by hand.
- **Rule 6c (land units on deep ocean in the Antiquity world)** is a hidden unlock of the Exploration Breakthrough. A civ
  that researches its Breakthrough after the update gets it at once. A civ that had its Breakthrough before the update
  does not get it: in a game saved in the Antiquity world, its land units still cannot cross deep ocean; the Exploration
  world has no such block. This follows from the engine fact of [From 0.5.1 to 0.6.0](#from-051-to-060-rule-2n): a
  load does not attach the new unlocks of a node that is already complete (run 20261111-121754-w1); it was not run for
  this rule.
- The age banner's position option needs no new game.
- `tools/savecompat.py --old <the published 0.6.0 zip>` (2026-11-24, game 1.5.1.41): compatible, no saved id removed;
  the Antiquity world adds one modifier and one unlock row (rule 6c).

## From 0.5.1 to 0.6.0 (rule 2n)

Rule 2n keeps the first-level bonuses of a mastered tech or civic across a world transition (see
[Mechanics](mechanics.md#masteries)). It works through the unlocks of the tech itself, so a game saved with 0.5.1
gets it step by step (scenario `update_051.js`, 20261111-143506-w1, with a save made under the rules of 0.5.1):

- **A tech or civic that the civ researches or masters after the update works at once.** Tested: Shipbuilding
  researched after the update protects ships, and its mastery keeps the protection.
- **Bonuses that a civ lost before the update come back at its next world transition, not before.** A civ that
  mastered Shipbuilding in an earlier world and is in the Exploration world now keeps the deep-ocean damage until the
  Modern world (which has none). The saved game holds the attached bonuses, and a load does not attach new ones.
  Tested with another form of the fix (run 20261111-121754-w1: nothing came back at the load); for rule 2n itself it is
  inferred from the same engine fact, not run.
- **One bonus can count twice until the next world transition:** a specialist cap, a tradition slot or the combat bonus
  of the Pirate Republic civic, when the civ researched the first level before the update and masters the tech after it. The old bonus stays attached in the saved game, and the mastery adds the copy.
  Tested: Currency, +1 specialist cap once more, gone after the transition.
- The settlement cap does not change with the update ([U-CAP-AGAIN](reference/engine-limits.md#u-cap-again)).
- `tools/savecompat.py v0.5.1` (2026-11-11): compatible, no saved id removed. The rule adds 33 to 37 modifiers per world
  and changes the target of 12 to 14 unlock rows.

## From 0.5.0 to 0.5.1

0.5.1 is 0.5.0 built for game update 1.5.1 (no rule change). Checks of 2026-11-10:

- `tools/savecompat.py v0.5.0` (v0.5.0 rebuilt on 1.5.1 with `oldversion.py`): the same tables in all three worlds.
- `tools/savecompat.py --old <the published 0.5.0 zip, built on 1.5.0>`: one saved id is gone,
  `262B_NARRATIVE_MODIFIER2`, in the Antiquity and Exploration worlds. Game update 1.5.1 deleted it from its own Modern
  data, which the mod copies into the other worlds; the base game lost it in the Modern world too. A save breaks there
  only if that narrative story had fired.
- The save test of the release set plays v0.5.0 rebuilt on 1.5.1 and loads its autosaves with 0.5.1. Those are not saves
  made on game 1.5.0. Five saves (Antiquity turns 100 and 135, Exploration turns 60 and 135, Modern turn 60) each played
  20 turns with 0.5.1: all passed (20261110-140830-w6, 141240-w6, 141337-w5, 141352-w1, 141407-w4).

- **The game update turns off every mod once.** At its first start on a new version the game disables every mod
  (`AppOptions.txt`, `[Modding] DisableModsOnStartupVersion`) and shows "Mod settings reset". A Continuous Ages save
  needs the mod: turn it on again in the Add-ons screen (Additional Content) before you load the game.
- **The great people that 1.5.1 moved into civ abilities wait for the next world transition.** Game update 1.5.1 grants
  the Alim, Conquistador, Saga Hero, Jacobin, Revolucionario and Uparat through new civ-ability modifiers
  (`TRAIT_MOD_GRANT_*`), and rule 5e gates them (`CA_GATE_TRAIT_MOD_GRANT_*`). A modifier that a new version adds does
  not attach when an older save loads (see [the 0.4.0 update](#from-040-to-050)), so in a game continued from 1.5.0 these civs get none of
  these units until the next world transition (inferred from the engine fact of rule 2l; not seen in a game). The base
  game has the same issue for its own new modifiers.
- **Games of the published 0.5.0 on game 1.5.1** (offline check only, 2026-11-10: the 0.5.0 zip's database loaded into
  the 1.5.1 database with the `validate` steps of `build_mod.py`, and its transition script's imports compared with the
  1.5.1 files): no load issue in any world, and every import is still there. It keeps the 1.5.0 transition (without the
  1.5.1 loop over city-states, which found none in runs 20261110-114253-w1 and 121302-w1) and the 1.5.0 version of the
  content that it copies into other worlds.

## From 0.4.0 to 0.5.0

Tested with a 0.4.0 save that was made for this test (`make_save_040.js` with the v0.4.0 build: Chart the Stars
completed in the Antiquity world) and loaded with 0.5.0 (`update_040.js`, run 20261107-215829-w1). The save test of
the release set (five autosaves of a 0.4.0 game, 20 turns each) is in the release regression.

- **Achievement projects wait for the next world transition (rule 2l).** A modifier that a new version adds does not
  attach when an older save loads (engine fact: rule 2l's unlock, a `TraitModifiers` row, had no effect in the loaded
  world; a `GameModifiers` probe had none either). The rule's tables do apply at once (`RequiresUnlock`), so in the
  loaded world no achievement project can be started: Chart the Stars, Spherical Earth, Heliocentric Model, Invent
  Calculus, Trans-Oceanic Flight, Launch Satellite and Crewed Space Flight Research. At the next world transition the
  unlock attaches, and the projects and their tags work (same run). In a game updated during the Modern world, the
  three Modern achievements stay locked for the rest of the game: their rewards are lost (score points, a unit, a map
  reveal, the economic points of `CARD_AT_MO_SCIENTIFIC_4`). The Modern science victory does not need them: its
  legacy path points come from the Modern triumphs, and no Modern triumph reads an achievement project.
- **Completions of 0.4.0 left no tag.** A civ can build each achievement project that it completed under 0.4.0 once
  more in a later world (same run: Chart the Stars in the Exploration world).
- **Kept resources of an earlier age get their effects at the next world transition (rule 2j).** Their effects are
  new `GameModifiers` rows, so the same engine fact applies (inferred, not tested with a resource). Until then they
  give only their base yield, as in 0.4.0.
- **Religious units (rule 2m)** are SQL only and apply at once. The game removes religious units at the load into
  the Modern world. A 0.4.0 game saved in the Modern world already holds its missionaries: they stay, and they can still
  convert cities, but no new one can be trained or bought. Not tested with a real 0.4.0 save.

## From 0.3.0 to 0.4.0

Saves of 0.3.0 load with 0.4.0. Tested with five saves of a 0.3.0 game (iteration 20261101-014304:
Antiquity turns 100 and 135, Exploration turns 60 and 135, Modern turn 60), each played 20 turns with
0.4.0, through the next world transition where there was one.

- **AI governments of an earlier age stay until the next world transition (U-GOV-SAVE).** In 0.3.0 an
  AI civ could keep a government of an earlier age (Egypt kept Oligarchy, Rome kept Classical
  Republic). Rule 3 acts at a world transition, so such a civ keeps that government until the next one.
  In the Exploration save of turn 135, every civ took a government of the Modern age at the transition
  (iteration 20261101-010214). In a Modern-world save, the government stays for the rest of the game.
  The test report names it as `KNOWN LIMIT (U-GOV-SAVE)`, only for a government that the civ had at the
  load, in a world that the run did not enter by a transition.

## From 0.2.1 to 0.3.0

Saves of 0.2.1 load with 0.3.0, and every civ keeps its state. Tested with five 0.2.1 saves (Antiquity
turns 100 and 135, Exploration turns 60 and 135, Modern turn 60), each played 20 turns with 0.3.0,
through the next world transition where there was one, and one 0.2.0 save of a human game
(`tools/savecompat.py` and the load test, see [Releasing](releasing.md#save-compatibility)):

- Cities, towns, units, traditions and policies are the same after the load. The stuck civics open
  at once: each civ can research its civic Breakthrough.
- **Civics finish one per turn for a while, and show "0 turns".** While no civic was open in 0.2.1, the
  game kept each civ's culture in a hidden bank (`CultureOverflow` in the save). When the civics open,
  the game pays the bank out, one civic per turn, and the civic screen counts the bank in its turns. It
  is culture the civ earned, so the mod keeps it (design goal 6). It ends by itself when the bank is
  spent, and the next world transition clears what is left. No script call can read or change the bank.
  Seen in the load test 20261029-184748: Egypt (bank about 3,900) finished one civic per turn from turn
  61 to 65, with 122 culture per turn. New games do not build a bank. The test runs check that
  (`BANK`, see [Testing](testing.md)).
- One difference until the next world transition: a civ that kept its civ already shows the Test of
  Time tree of the current age (0.2.1 showed it but kept it locked). In 0.3.0 that tree has no locked
  first civics, so the civ can research it before its civic Breakthrough. The tree was revealed in
  the saved game, which the new rules cannot take back; the next world transition sets the trees
  again (iterations 20261029-184748, 184915, 185138).
