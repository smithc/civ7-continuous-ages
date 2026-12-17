# Releasing

[Documentation home](../README.md#documentation)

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
should still be able to load the mod: the rules that name DLC items change nothing when the DLC is
absent, and the copies of DLC content of other ages load only with their DLC (a `ModInUse` condition in
the mod's modinfo). Each release build (and `verify.py`'s offline build; test builds of `iterate.py` and
`live.py install` leave it out with `--no-dlc-checks`) loads the mod offline with no DLC, all DLC, each DLC alone and each pair
of DLC that a DLC condition links, checks which copy groups each set loads, and `--package` refuses a
build with a problem ([Development](development.md#how-the-mod-is-built), step 6). In a game, the copies
loaded with all DLC in use. No game without DLC, or with a DLC turned off, has been played: that the game
reads `ModInUse` in a mod's modinfo as in a DLC's is likely, not tested.

## Release steps

1. Update the game, and commit all changes.
2. Run the automated release tests (see [Development](development.md#automated-tests)):
   - the release set: every suite, all live scenarios and the save load test, on parallel game workers
     (see [Parallel games](development.md#parallel-games); `python gamepool.py check` must say READY first):

     ```
     cd generator
     python regression.py run --workers 6
     python regression.py status          # while it runs, and after
     python regression.py rerun           # only the items that did not pass
     ```

3. Check that saved games of the previous release still load (see
   [Save compatibility](#save-compatibility)): the database check (against the published zip after a game
   update), and the load test (the release set's `saves` items).
4. Set `MOD_VERSION` in `generator/build_mod.py` (see [Versions](#versions)). Add the row to the
   [compatibility index](releases.md) with the game version and Steam build, which step 5 writes into `build-info.json`. Put the full test results and run stamps in the per-version record. Commit.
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
   Install the packaged release build (`build_mod.py --package --install`) for the hand test. Play through one age transition and record the game version, transition and outcome. The test applies to the packaged commit. If its result arrives later, record the pending status and add the result in a documentation commit (step 8).
6. Make the GitHub release, only when the user asks to publish. In the repo folder:
   - Tag the build commit (`git_commit` in `build-info.json`) first, with a lightweight tag (as every tag from
     `v0.2.0` to `v0.6.0`), and push the tag:

     ```
     git tag v<mod version> <git_commit>
     git push github main
     git push github v<mod version>
     ```

     Without the tag, `gh release create` makes the tag at the HEAD of `main`. That is wrong when a commit
     (for example a later hand-test record) comes after the build commit.
   - Write the notes into a file: the game version from `build-info.json`, the "New in <mod version>" list
     (the same list as `workshop/description.bbcode`), what was tested, and the
     open problems. After a game update, tell players to turn the mod on again in the Add-ons screen before
     they load a game: the update turns off every mod once ([Known limits](saved-games.md#from-050-to-051)).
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
8. When the hand test ends after the package or the tag, write its result in the version's release record as a docs commit. No new package or tag is needed (0.6.0: docs commit `a0d2b16` after the tag on `87e7c48`).

### Install from the zip (for players)

[Unzip, enable the mod, and start a game](../README.md#from-a-release-zip).

## Steam Workshop

Players subscribe to the [existing Workshop item](https://steamcommunity.com/sharedfiles/filedetails/?id=3827428455). Steam installs it at the next game start. Workshop support and the Modding SDK arrived with game update 1.2.2 in June 2025.

1. Prepare the release folder from the verified tagged zip. A checks build can overwrite the local output, so compare what you are uploading with the release zip.
2. Use the Civilization VII development tools' Workshop uploader to update the existing item with its title, `continuous-ages` folder and `workshop/preview.jpg`. The preview is a square JPEG, 1254 × 1254, 708 KB, below Steam's 1 MB limit. Keep it outside the mod folder and zip.
3. The uploader initially reads the plain-text name and the short description from the modinfo (the Mods screen shows that description as one line). After the upload, apply [the formatted Workshop description](../workshop/description.bbcode), including its version and the same changes as the release notes. Check the game version, recommended settings, known limits and repository link.
4. Test the subscribed copy with the local mod moved aside, or from a second account. Check that the game loads it. The [early planning note](releases/0.2.0.md#early-workshop-planning-note) preserves the original first-upload instructions.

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
   see [Known limits](saved-games.md#from-050-to-051)). The `v<ref>` form is enough when the previous release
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

[Look up the mod version, game build, save upgrade and recorded validation](releases.md). Each row links to the complete evidence for that release.

## Versions

`MOD_VERSION` uses `major.minor.patch`:

- **patch:** a rebuild for a new game version, or a bug fix with no rule change;
- **minor:** a new or changed rule;
- **major:** a change that breaks saved games.

The mod affects saved games (`AffectsSavedGames`). Tell players when a release cannot continue a
game started with an earlier release.
