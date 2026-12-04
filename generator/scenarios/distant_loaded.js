// Scenario test of rule 6d in a game saved with 0.7.0 (suite: ContinuousAgesLiveLoad.json --set SaveName=<a 0.7.0
// Antiquity save, for example CA_V070_00_0100 that regression.py's saves item keeps>; build: the current one).
// Rule 6d is table rows only (the world setting and the AI rows), and the game builds its database from the mod's files
// at each load, so a loaded 0.7.0 game must have the rule at once (docs/known-limits.md, From 0.7.0 to 0.8.0).
//   test: the loaded game is in the Antiquity world; the world's hemisphere block is off; the AI operation
//   "Distant Lands" and its settlement score are in the database; the AI uses the operation within 3 turns (the game's
//   own AI log is not readable from here, so the check is that the rows exist).
// Negative control: the same save with --disable-rule 6d: the block is on and the rows are missing.
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "distant_loaded", name, ok: !!ok, detail }); };
const age = GameInfo.Ages.lookup(Game.age);
const save = (() => { try { return Automation.getParameter("CurrentTest", "SaveName") ?? null; } catch (e) { return null; } })();
expect("the loaded game is in the Antiquity world", age?.AgeType === "AGE_ANTIQUITY", { world: age?.AgeType, turn: Game.turn, save });
expect("rule 6d: the world's hemisphere block is off", !age?.NoVictoriesSecondaryHemisphere, { flag: age?.NoVictoriesSecondaryHemisphere });
const op = Array.from(GameInfo.AiOperationDefs ?? []).find((r) => r.OperationName === "Distant Lands");
const allowed = Array.from(GameInfo.AllowedOperations ?? []).some((r) => r.OperationDef === "Distant Lands");
const score = Array.from(GameInfo.AiFavoredItems ?? []).find((r) => r.Item === "Foreign Hemisphere" && r.ListType === "Default Exploration Settlement Plot Evaluations");
expect("rule 6d: the AI operation 'Distant Lands' is defined and allowed", !!op && allowed, { op: op?.BehaviorTree ?? null, allowed });
expect("rule 6d: the settlement score of the other hemisphere is in the database", score?.Value === 200, { value: score?.Value ?? null });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks };
