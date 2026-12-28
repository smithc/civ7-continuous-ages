# Release compatibility

[Documentation home](../README.md#documentation)

Use the release built for your game version and Steam build. Each mod version links to its record: the
changes, the DLC at build, the tests with their run stamps, and the hand test. [Installing a
release](../README.md#install) · [Updating a saved game](saved-games.md).

| Mod | Game (Steam build) | Tests in short | Save update |
| --- | --- | --- | --- |
| [0.12.0](releases/0.12.0.md) | 1.5.1.41 (26660673) | Release candidate, not released. Live scenarios of rules 2s and 2t passed, each with a negative control, also in games saved with the rules of 0.11.0 and across the Exploration and Modern transitions. Regression set 20261227-150931 (c5517b3): 22 of 22 items passed. Hand test: not yet. | [From 0.11.0](saved-games.md#from-0110-to-0120) |
| [0.11.0](releases/0.11.0.md) | 1.5.1.41 (26660673) | Released 2026-12-19. Live scenarios of rules 2r and 5j passed, each with a negative control, also in a game saved with the rules of 0.10.0 and across the Exploration transition. Regression set 20261219-111256 (536024d): 21 of 22 items passed; `live2` could not run (a test-build check, fixed in 942c886) and passed in the rerun 20261219-123623. Hand test: passed. | [From 0.10.0](saved-games.md#from-0100-to-0110) |
| [0.10.0](releases/0.10.0.md) | 1.5.1.41 (26660673) | Released 2026-12-17. Live scenarios of rule 2q passed, with a negative control, also in a game saved with the rules of 0.9.0 and across the Exploration transition. First set 20261216-135323 stopped by choice: 16 of 20 items passed; its Time-Tested FAIL and a live failure led to two rule 2c changes. Full set 20261217-001127 (963b0c8): every item passed or passed after a fix of the test channel (rerun 20261217-014754) or a re-analysis (default2002: the open check Legacy civ building). Hand test: passed. | [From 0.9.0](saved-games.md#from-090-to-0100) |
| [0.9.0](releases/0.9.0.md) | 1.5.1.41 (26660673) | Regression set 20261207-031401: 18 of 20 items passed; human passed with seeds 777 and 2468 (seed 4242 lost slot 0 to the AI); 2 live entries passed after a test fix. Five 0.8.0 saves loaded. Hand test: not yet. | [From 0.8.0](saved-games.md#from-080-to-090) |
| [0.8.0](releases/0.8.0.md) | 1.5.1.41 (26660673) | Catch-up +100% failed one army check in both runs; the other items passed (two live entries on a rerun). Five 0.7.0 saves loaded. Hand test: not yet. | [From 0.7.0](saved-games.md#from-070-to-080) |
| [0.7.0](releases/0.7.0.md) | 1.5.1.41 (26660673) | Five 0.6.0 saves loaded. Three live entries passed on a rerun. Hand test done (2026-11-25). | [From 0.6.0](saved-games.md#from-060-to-070) |
| [0.6.0](releases/0.6.0.md) | 1.5.1.32 (26334429) | Two failures passed after check fixes and a re-analysis. Regroup not run. One human game through a transition. | [From 0.5.1](saved-games.md#from-051-to-060-rule-2n) |
| [0.5.1](releases/0.5.1.md) | 1.5.1.32 (26334429) | The game patch removed one old narrative id. A lost Keshig stayed open. No human game on 1.5.1. | [From 0.5.0](saved-games.md#from-050-to-051) |
| [0.5.0](releases/0.5.0.md) | 1.5.0.44 (25516395) | Five 0.4.0 saves loaded. Two open checks. One human game through a transition. | [From 0.4.0](saved-games.md#from-040-to-050) |
| [0.4.0](releases/0.4.0.md) | 1.5.0.44 (25516395) | Five 0.3.0 saves loaded. One human game through the Antiquity to Exploration transition. | [From 0.3.0](saved-games.md#from-030-to-040) |
| [0.3.0](releases/0.3.0.md) | 1.5.0.44 (25516395) | Five 0.2.1 saves and one human 0.2.0 save loaded. No human game through a transition. | [From 0.2.1](saved-games.md#from-021-to-030) |
| [0.2.1](releases/0.2.1.md) | 1.5.0.44 (25516395) | UI fix only. Two saves checked in the civic tree screen. | — |
| [0.2.0](releases/0.2.0.md) | 1.5.0.44 (25516395) | Catch-up options tested to the Exploration transition. | — |
| [0.1.0](releases/0.1.0.md) | 1.5.0.44 (25516395) | First release candidate. AI games at all four speeds; a short human test. | — |
