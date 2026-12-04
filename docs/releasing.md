# Releasing

How to make a release of the mod: a zip on GitHub and an item on the Steam Workshop.

## Contents

- [Why each release names a game version](#why-each-release-names-a-game-version)
- [Release steps](#release-steps)
- [Steam Workshop](#steam-workshop)
- [Save compatibility](#save-compatibility)
- [Compatibility table](#compatibility-table)
- [Versions](#versions)

## Why each release names a game version

The mod is generated from the installed game files. Two parts depend on the exact game version:

- the copied content of the other ages and the rules that refer to it;
- the mod's transition script, which is a copy of the game's transition script with the reset steps
  removed.

A game patch can change either one. A release therefore says which game version it was built from
and tested with. After a game patch, build the mod again, run the tests, and make a new release (or
add the new game version to the table when the build has not changed).

The build also includes the DLC installed on the build machine. Players without some of that DLC
should still be able to load the mod (the rules that name DLC items change nothing when the DLC is
absent), but this has not been tested. Test it on a game without DLC before the first public release.

## Release steps

1. Update the game, and commit all changes.
2. Run the release tests (see [Development](development.md#automated-tests)):
   - the release set: every suite, all live scenarios and the save load test, on parallel game workers
     (see [Parallel games](development.md#parallel-games); `python gamepool.py check` must say READY first):

     ```
     cd generator
     python regression.py run --workers 6
     python regression.py status          # while it runs, and after
     python regression.py rerun           # only the items that did not pass
     ```

   - one game played by hand through one age transition.
3. Check that saved games of the previous release still load (see
   [Save compatibility](#save-compatibility)): the database check (against the published zip after a game
   update), and the load test (the release set's `saves` items).
4. Set `MOD_VERSION` in `generator/build_mod.py` (see [Versions](#versions)). Add the row to the
   [compatibility table](#compatibility-table) (game version and Steam build of the installed game, which step 5
   writes into `build-info.json`; what was tested, with the run stamps of the set). Commit.
5. Build the release:

   ```
   cd generator
   python build_mod.py --package
   ```

   This builds the mod without the test scripts, validates the three world ages, writes
   `build-info.json` into the mod (mod version, game version, Steam build, DLC list, git commit) and
   writes `build/dist/continuous-ages-<mod version>-civ7-<game version>.zip`. It refuses test
   settings (`--checks`, `--fast-test`, `--age-points`) and a build with validation issues.
   If `build-info.json` says `"git_dirty": true`, commit first and build again. The build report goes
   to `build/continuous-ages-build-report.md`, not into the mod folder: the Workshop uploader publishes
   every file in that folder (up to 0.4.0, the report was in it, and the 0.3.0 Workshop item has it).
6. Make the GitHub release, only when the user asks to publish. In the repo folder:
   - Tag the build commit (`git_commit` in `build-info.json`) first, with a lightweight tag (as every tag from
     `v0.2.0` to `v0.6.0`), and push the tag:

     ```
     git tag v<mod version> <git_commit>
     git push github main
     git push github v<mod version>
     ```

     Without the tag, `gh release create` makes the tag at the HEAD of `main`. That is wrong when a commit
     (for example a docs commit, step 8) comes after the build commit.
   - Write the notes into a file: the game version from `build-info.json`, the "New in <mod version>" list
     (the same list as the modinfo description and `workshop/description.bbcode`), what was tested, and the
     open problems. After a game update, tell players to turn the mod on again in the Add-ons screen before
     they load a game: the update turns off every mod once ([Known limits](known-limits.md#from-050-to-051)).
     Links must be absolute, `https://github.com/smithc/civ7-continuous-ages/blob/v<mod version>/docs/...`:
     relative links do not work in release notes (10 Nov 2026).
   - Create the release with the zip:

     ```
     gh release create v<mod version> build/dist/<zip> --repo smithc/civ7-continuous-ages --verify-tag --title "Continuous Ages <mod version>" --notes-file <scratch>\notes.md
     gh release download v<mod version> --repo smithc/civ7-continuous-ages --pattern "*.zip" --dir <scratch>
     ```

     `--verify-tag` stops when the tag is not on GitHub. The SHA-256 of the downloaded zip must match the
     local zip (`Get-FileHash`).
7. Upload the same mod folder (`build/continuous-ages`, or the zip's `continuous-ages` folder) to the
   Steam Workshop (below). The folder must hold the same files as the zip, and no `.md` file. After the
   tag exists, the folder must be the tagged build: a later commit on `main` does not change the release.
8. The user plays the hand test (step 2) with the release build (`build_mod.py --package --install`), so
   its result comes after the build commit and its tag. Put it into the row as a docs commit (11 Nov 2026:
   a0d2b16 after the tag of 0.6.0 on 87e7c48). It needs no new build and no new tag.

### Install from the zip (for players)

Unzip the `continuous-ages` folder into the game's Mods folder:
`%LOCALAPPDATA%\Firaxis Games\Sid Meier's Civilization VII\Mods\`. Then enable "Continuous Ages" in
the game's Additional Content (Mods) screen.

## Steam Workshop

Civilization VII has Steam Workshop support since game update 1.2.2 (June 2025): players subscribe
to an item, and Steam installs it at the next game start. Firaxis released a Modding SDK with the
same update.

Upload steps were not confirmed when this page was written. Expected steps, based on Civilization VI
and other Steam games:

1. In Steam, open Library, Tools, and install the Civilization VII development tools (the Modding
   SDK).
2. Use its Workshop upload tool. Give it the mod folder, a title, a description, the preview image
   (`workshop/preview.jpg`) and the visibility (start with Private or Friends only to test).
3. Subscribe to the item from a second account or after removing the local copy, and check that the
   game loads it.

Update this section with the real steps after the first upload.

The uploader takes the first description from the modinfo (plain text, because the game's Mods
screen shows the same text). After the upload, replace the Workshop description with
`workshop/description.bbcode` (Steam formatting). Update its version line for each release.

The preview image is `workshop/preview.jpg`: a square JPEG, 1254 x 1254, 708 KB. Steam needs a preview
image under 1 MB. It is not part of the mod or the release zip.

Workshop description checklist:

- what the mod does (the first lines of the README);
- the game version it was built for;
- the recommended settings ([Settings](settings.md#summary));
- the known limits ([Known limits](known-limits.md));
- a link to this repository.

## Save compatibility

A player can update the mod in the middle of a game. A saved game records the mod's id and name, not
its version, so the game loads it with whatever version is installed. The modinfo's `version`
attribute is always `1`. A save refers to game objects by their type and modifier ids, so a new
version must not remove or rename an id that an earlier version created.

Two checks, before each release:

1. **Database check** (about 2 minutes; build the current version first). Compare with the published
   files of the previous release:

   ```
   cd generator
   python build_mod.py
   python -m zipfile -e <previous zip> <scratch>
   python tools/savecompat.py --old <scratch>\continuous-ages
   ```

   The previous zip is in `build/dist`, or get it with
   `gh release download v<previous version> --repo smithc/civ7-continuous-ages --pattern "*.zip" --dir <scratch>`.
   For each world age the check loads the base game, the DLC and one mod build into the offline database,
   once for each build, and compares the two databases. It fails if a `Types` row or a modifier id was
   removed. Other changes are listed for review. Ids that come from a list position (for example rule 5c's
   `CA_KEEP_TRADITION_<policy>_<n>`) must keep their positions: add new rows after the old ones.

   `python tools/savecompat.py v<previous version>` builds the previous release from its git tag in a
   temporary worktree, on the installed game. After a game update that build is not the published one: the
   mod copies the content of the other ages from the installed game, so a game change is in both builds, and
   the check passes by construction. After a game update, the `--old` form with the published zip is
   necessary (10 Nov 2026: only that form found `BREAKS SAVES: Modifiers removed ['262B_NARRATIVE_MODIFIER2']`,
   see [Known limits](known-limits.md#from-050-to-051)). The `v<ref>` form is enough when the previous release
   was built on the installed game version (the same game version in its row of the
   [compatibility table](#compatibility-table)). After a game update it also shows which changes come from the
   mod and not from the game.
2. **Load test** of real saves of the previous version: the release set's `saves` items do it
   (`python regression.py run --only saves`). `saves:play` plays the previous version in a game worker
   (its own `build_mod.py`, from a git worktree, installs the old mod into the worker; the current runner
   plays its suite) and keeps five autosaves, at least one per world age and one just before each world
   transition, as `CA_<TAG>_<world>_<turn>.Civ7Save` in the real `Saves/Single` folder. Each
   `saves:<world>_<turn>` item then loads one of them with the current build and plays 20 turns:

   ```
   python iterate.py --suite ContinuousAgesFromSaveCompat.json --no-fast-test --turns 20 --observe NONE --timeout 25 --set SaveName=CA_V040_01_0060 --worker 2
   ```

   Without `--set SaveName`, the suite loads `CA_COMPAT.Civ7Save`. Each run must pass. Also compare each
   civ's state at the save with its first state after the load (cities, towns, units, policies and
   traditions equal; techs and civics not lower).

## Compatibility table

| Mod version | Game version (Steam build) | DLC at build | Tested | Notes |
| --- | --- | --- | --- | --- |
| 0.8.0 | 1.5.1.41 (26660673) | all (78 folders) | Regression set 20261204-011456 on git fe7cb4b (78 min on 6 workers; see [Testing](testing.md#keeping-the-tests-current)): transition (20261204-011612-w6), Regroup (011557-w5), Persistence (013847-w6), Time-Tested (014317-w5), Epic (011542-w4), Marathon (011527-w3), Quick (021838-w2), human slot (011512-w2), default seeds 1001, 2002, 3003 (020443-w6, 021308-w3, 015847-w2), seed 777 (021008-w5): all PASS, each with the hemisphere block off and all 6 AI civs starting the Distant Lands operation; Catch-up +100%: FAIL on one check in both runs (015742-w4 after a base-game save hang, 023427-w2): one converted unit not put back into its army (open check in [Known limits](known-limits.md#open-checks); army code unchanged since 0.7.0); `live.py all` 39 of 41 (20261204-022855-w1-all.md), the 2 others passed on a rerun: the Tonga entry of `distant_land.js` (its game ended before it was ready: 022919-w1) and `project_achievements.js` (a debug grant of the Modern Breakthrough did not take: 023041-w1); the `saves` item ran in set 20261204-023411 (the first try found a worktree left by a stopped set): five 0.7.0 saves loaded and played 20 turns (024923-w6, 024907-w5, 024852-w4, 024837-w3, 024822-w1), the two Antiquity saves with the block off and the AI operation started after the load; `distant_loaded.js` on the 0.7.0 save `CA_V070_00_0100` (20261204-025704-w1; control 025839-w1). `tools/savecompat.py --old <0.7.0 zip>`: compatible. An earlier set on 8c481c2 (20261204-002510, stopped at the first failure) found the runner race that fe7cb4b fixes. Hand test: not yet | Rule 6d: the Distant Lands are reachable in the Antiquity world (land, settle, meet) for a civ that can cross the ocean, with the Exploration world's AI rules; the vision names it as the one system part treated as content (a player report). Built for game 1.5.1.41. Known: as 0.7.0 |
| 0.7.0 | 1.5.1.41 (26660673) | all (78 folders) | Regression set 20261125-111722 on git 8d50437 (18 of 19 items passed, 83 min on 6 workers; see [Testing](testing.md#keeping-the-tests-current)): transition (20261125-111838-w6), Regroup (111823-w5), Persistence (114128-w6), Time-Tested (114713-w5), Epic (111808-w4), Marathon (111753-w3), Quick (121449-w4), human slot (111738-w2), default seeds 1001, 2002, 3003 (121134-w2, 121314-w5, 120959-w3), seed 777 (121149-w6), Catch-up +100% (115229-w4); 51 units packed in AI armies came back into them, none missed (`ARMIES`); `live.py all` 31 of 34 (20261125-124008-w1-all.md), the 3 others passed on a rerun: `dlc_wonder_world.js` (a setup grant lost under load, now sent again: 124128-w1), `ocean_land.js` (the game crashed in its own code while the Exploration game started; all 3 entries: 124502-w1, 124558-w1, 124656-w1), `project_achievements.js` (that crash's dump, packed late, stopped its start: 124855-w1); five 0.6.0 saves loaded and played 20 turns (123120-w2, 123235-w6, 123345-w4, 123405-w3, 123530-w5). `tools/savecompat.py --old <0.6.0 zip>`: compatible. The set before, 20261125-032604 on 9e00cf3, passed after fixes too; the sets of the night before (20261124-234913, 20261125-022213) found the army misses that 939207f and 9e00cf3 fix. Hand test: the user tested the 0.7.0 build (2026-11-25) | Armies keep their packed units at a transition; rule 6c (land units on deep ocean in the Antiquity world); the age banner's position option (three player reports). Built for game 1.5.1.41. Known: a packed unique unit of the previous civ is lost at a civ change (open check) |
| 0.6.0 | 1.5.1.32 (26334429) | all (78 folders) | Regression set of 2026-11-11 on git 033dab7 (17 of 19 results passed, all 19 after two check fixes and a re-analysis in 384c159; see [Testing](testing.md#keeping-the-tests-current)): transition (20261111-151145-w5), Persistence (151200-w6), Time-Tested (153514-w5), Epic (151130-w4), human slot (151100-w2), Marathon (151115-w3), Quick (162054-w1), default seeds 1001, 2002, 3003 (160324-w3, 161936-w6, 160029-w2), seed 777 (160427-w5), Catch-up +100% (154316-w6), `live.py all` 25 of 25 (20261111-161500-w1-all.md), five 0.5.1 saves loaded and played 20 turns each; `tools/savecompat.py v0.5.1`: compatible. Rule 2n scenarios with negative controls: see [Testing](testing.md#scenario-tests). Regroup not run. Hand test: the user played one game through an age transition with the 0.6.0 build (2026-11-11) | Rule 2n: a mastered tech or civic keeps its first-level bonuses across a world transition (a player report). New known limit U-CAP-AGAIN (settlement cap), in every version |
| 0.5.1 | 1.5.1.32 (26334429) | all (78 folders) | Regression set of 2026-11-10 on git e73c502 (16 of 19 items passed; see [Testing](testing.md#keeping-the-tests-current)): transition (20261110-132318-w4), Persistence (132333-w5), Time-Tested (132348-w6), human slot (132233-w1), Catch-up (134758-w4), default seeds 1001, 3003 (135441-w3, 134902-w5), Quick, Epic, Marathon (141750-w5, 132303-w3, 132248-w2), five 0.5.0 saves (v0.5.0 rebuilt on 1.5.1) played 20 turns (140830-w6 to 141407-w4). Not passed: seed 777 (141509-w2, a check error, fixed: re-analysis PASS), default seed 2002 (141728-w6, a Keshig lost at a change to Qajar, an open check, see [Known limits](known-limits.md#open-checks)), the live scenarios (two scenarios broken by game 1.5.1, fixed). After the fixes (git b70d901): all 20 live scenarios (20261110-155915-w4-all.md), the rule 2j negative control (20261110-152516-w4), Regroup (20261110-154406-w1). Save database check against v0.5.0 rebuilt on 1.5.1: compatible; against the published 0.5.0 zip: one narrative id removed by the game update ([Known limits](known-limits.md#from-050-to-051)). No DLC: offline load of the three worlds, 0 issues. No human game on 1.5.1 | Built for game 1.5.1; rules of 0.5.0 unchanged. The great people that 1.5.1 moved into civ abilities are gated by rule 5e (not seen firing in a game). The game update turns off every mod once |
| 0.5.0 | 1.5.0.44 (25516395) | all (78 folders) | Regression set of 2026-11-07 on git 42b6a00 (15 of 18 items passed; see [Testing](testing.md#keeping-the-tests-current)): transition (20261107-221526-w4), Persistence (221541-w5), Epic (221511-w3), human slot (221441-w1), Catch-up (223922-w4), default seeds 1001, 2002, 3003 (224142-w6, 225907-w1, 224057-w5), seed 777 (224557-w3), Quick (230152-w4), five 0.4.0 saves played 20 turns (230347-w3 to 231503-w3); Regroup (235511-w2). Not passed: Time-Tested (221556-w6) and Marathon (222452-w2), with two open checks ([Known limits](known-limits.md#open-checks)); the live scenarios (one control under load, fixed). After that: the project, update and ocean scenarios (20261107-220723-w1, 215829-w1, 20261108-110815-w1). Save database check against v0.4.0: compatible. A human game through a world transition with the release build (2026-11-08) | Rules 2j (kept resources keep their effects), 2k and 2l (world projects, achievement projects once per game), 2m (religious units in the Exploration world). A game updated from 0.4.0 gets the achievement projects at the next world transition ([Known limits](known-limits.md#from-040-to-050)) |
| 0.4.0 | 1.5.0.44 (25516395) | all (78 folders) | Regression of 2026-10-31 and 2026-11-01: Time Tested (20261031-212933); AI three-age test (20261031-215220); seed 777 (20261031-220643); Persistence (20261031-221704); default settings with seeds 1001, 2002 and 3003 (20261031-223240, 20261101-011332, 20261031-224445); Catch-up +100% (20261031-225850); one human slot played by the autoplay (20261101-012319); Quick, Epic and Marathon speeds (20261031-235851, 20261101-000959, 20261101-002719); all 7 live scenarios (20261101-021300-all.md); save compatibility with 0.3.0 (a 0.3.0 three-age game, 20261101-014304; five of its saves played 20 turns, 20261101-021301 to 20261101-022021). The first seed 2002 and human-slot runs (20261031-214228, 20261031-231344) failed on test-check errors; the checks were fixed and both reruns passed. One human game through the transition from Antiquity to Exploration (2026-11-01: the transition script ran, no script errors in Scripting.log); no human game through the Modern transition | A unique unit that replaces a base unit of an earlier age does not block that base unit before its Breakthrough (rule 2i); in the Antiquity world, a civ past its Exploration Breakthrough meets the civs of the Distant Lands and takes deep-ocean damage until Shipbuilding; AI civs take a government of the new world age (rule 3). Continues 0.3.0 games; an AI government of an earlier age stays until the next world transition |
| 0.3.0 | 1.5.0.44 (25516395) | all (78 folders) | AI three-age test (20261029-202958); stress test, seed 777 (20261029-204508: one extra unit, an older limit with DLC content, see [Known limits](known-limits.md#open-checks); 20261029-210043 passed, with a shadow-step change that was then removed); Persistence and Catch-up +100% tests; save compatibility with 0.2.1 (database check; five 0.2.1 saves and one 0.2.0 save played 20 turns); UI test. No human game through a transition | The civic tree has its own Breakthroughs (in 0.2.1 no civ could research an Exploration or Modern civic); Test of Time trees open with the civic Breakthrough; Syncretism needs the Breakthrough tech and works only in its own world age. Continues 0.2.1 games |
| 0.2.1 | 1.5.0.44 (25516395) | all (78 folders) | 0.2.0 tests (game rules unchanged: UI fix only); UI test (`ui_test.py`) with two Antiquity saves; civic tree checked in a human game | Civic tree: no empty columns or stray lines at the age borders; hover highlight past the Breakthrough techs |
| 0.2.0 | 1.5.0.44 (25516395) | all (78 folders) | 0.1.0 tests (rules unchanged with the option off); AI three-age test with Catch-up +100%; Catch-up +50% and +100% to the Exploration transition | Adds the Catch-up Research setup option |
| 0.1.0 | 1.5.0.44 (25516395) | all (78 folders) | AI three-age tests, all game speeds; short human test | First release candidate |

## Versions

`MOD_VERSION` uses `major.minor.patch`:

- **patch:** a rebuild for a new game version, or a bug fix with no rule change;
- **minor:** a new or changed rule;
- **major:** a change that breaks saved games.

The mod affects saved games (`AffectsSavedGames`). Tell players when a release cannot continue a
game started with an earlier release.
