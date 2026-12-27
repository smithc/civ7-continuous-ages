// Scenario test of rule 2s: Future Tech and Future Civic of an earlier world (a player report of 2026-12-23: "the Age
// Transition starts at 17%"). Build: build_mod.py --install --checks --age-points 40 --fast-test 0.001; suite:
// ContinuousAgesLive.json (Antiquity world, or StartAge=AGE_EXPLORATION).
// At a world load the engine unlocks a repeatable node again, once for each earlier completion, when the new world
// defines the node. Up to 0.11.0 the Modern Future Tech and Future Civic were in every world, so the next world got
// their age progress (+10 points each, human only) and their attribute points again.
// Phase 1: slot 0 gets the prerequisites by debug grants and researches Future Tech and Future Civic once each, the
// normal way. The age progress of an earlier world does not rise by 10 (the age belongs to the world: docs/vision.md);
// each completion gives one attribute point and the victory points of the base game's Future item of that age (Antiquity:
// 2 science, 5 culture; Exploration: 3 and 7). Slot 0 then ends its own turns to the age end. Tanks defend the capital: in
// a long Exploration age slot 0 lost it and the game (20261227-122038-w3, 20261227-122322-w2).
// Phase 2 (the next world): the age starts at its normal points, and no attribute or victory point is given again.
// Negative control: --disable-rule futurenode with --set CAExpect=replay (the 0.11.0 behavior): +10 for each completion
// and no victory point in phase 1; 20 points too many and 2 attribute points again at the load; the Modern world's load
// gives the victory points of the Modern item (3 and 10) for the earlier completions.
// Baseline: --set CAExpect=none, the same game with no Future item researched (what a load gives by itself). From the
// Exploration world use --age-points 20: every step is done by turn 5, and slot 0 lost its capital on turn 33.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const mode = (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}`; } catch (e) { return ""; } })();
const replay = mode === "replay", none = mode === "none";
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "future_replay", phase: 1, name, ok: !!ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const m = Game.AgeProgressManager;
const points = () => m.getCurrentAgeProgressionPoints();
const left = () => m.getMaxAgeProgressionPoints() - points();
// All attribute points that slot 0 has not spent (slot 0 spends none: the script plays it).
const attributes = () => Array.from(GameInfo.Attributes).reduce((n, a) => n + (Players.get(me).Identity.getAvailableAttributePoints(a.AttributeType) ?? 0), 0);
const node = (t) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(t)?.$hash);
const count = (t) => node(t)?.repeatedDepth ?? 0;
const repeatable = (tree) => Array.from(GameInfo.ProgressionTreeNodes).filter((n) => n.Repeatable && n.ProgressionTree === tree).map((n) => n.ProgressionTreeNodeType);
const TECH = repeatable("TREE_TECHS_AQ"), CIVIC = repeatable("TREE_CIVICS_AQ_MAIN");
expect("setup: one Future Tech and one Future Civic in the joined trees; slot 0 is human", TECH.length === 1 && CIVIC.length === 1 && P.isHuman,
  { world, TECH, CIVIC, points: points(), max: m.getMaxAgeProgressionPoints(), replay });
// The Breakthroughs first, as in play: a civ with Modern nodes and no Breakthrough is a FAIL line of the check script.
const gates = {};
for (const g of ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_CIVIC_CA_EXPLORATION_BREAKTHROUGH", "NODE_CIVIC_CA_MODERN_BREAKTHROUGH"])
  gates[g] = await caLive.grantNodeAndWait(g);
expect("setup: the Breakthroughs are granted", Object.values(gates).every(Boolean), gates);
const home = Players.get(me).Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital)?.location;
const tanks = [];
for (let i = 0; i < 5; i++) { const u = await caLive.createUnitAndWait("UNIT_TANK", home.x, home.y); tanks.push(u ? `${u.location.x},${u.location.y}` : null); }
expect("setup: tanks defend the capital", tanks.every(Boolean), { home, tanks });
// The victory point entries of the Future items, as the victory screen reads them (one entry per grant).
const vps = () => ["VICTORY_SCIENCE_MODERN", "VICTORY_CULTURE_MODERN"].flatMap((v) => (Players.get(me).Victories?.getScoringForVictoryType(GameInfo.Victories.lookup(v)?.$hash) ?? [])
  .map((e) => ({ victory: v, name: `${e.name}`, points: e.points, turn: e.turn, age: GameInfo.Ages.lookup(e.age)?.AgeType ?? e.age }))).filter((e) => /future/i.test(e.name));
const WANT = { AGE_ANTIQUITY: [2, 5], AGE_EXPLORATION: [3, 7] }[world];
const rows = (t) => Array.from(GameInfo.ProgressionTreeNodeUnlocks).filter((u) => u.ProgressionTreeNodeType === t).map((u) => u.TargetType);
const runs = [];
for (const [t, op] of [[TECH[0], PlayerOperationTypes.SET_TECH_TREE_NODE], [CIVIC[0], PlayerOperationTypes.SET_CULTURE_TREE_NODE]]) {
  const pre = {};
  for (const r of Array.from(GameInfo.ProgressionTreePrereqs).filter((p) => p.Node === t)) pre[r.PrereqNode] = await caLive.grantNodeAndWait(r.PrereqNode);
  await settle();
  if (none) { expect(`setup: the prerequisites of ${t} are granted, and it is not researched`, Object.values(pre).every(Boolean), pre); continue; }
  const b = { turn: Game.turn, points: points(), attributes: attributes(), count: count(t) };
  const args = { ProgressionTreeNodeType: GameInfo.ProgressionTreeNodes.lookup(t).$hash };
  const can = Game.PlayerOperations.canStart(me, op, args, false);
  if (can?.Success) Game.PlayerOperations.sendRequest(me, op, args);
  await settle();
  let state = null;
  for (let i = 0; i < 12 && count(t) <= b.count; i++) { await caLive.endTurn(); state = node(t); }
  await settle();
  const a = { turn: Game.turn, points: points(), attributes: attributes(), count: count(t) };
  // The normal progress is 1 point per turn; anything above it came from the completion.
  const run = { node: t, rows: rows(t), pre, can: !!can?.Success, reasons: can?.FailureReasons ?? null, before: b, after: a,
    extra: a.points - b.points - (a.turn - b.turn), attributes: a.attributes - b.attributes, times: a.count - b.count, progress: state?.progress ?? null };
  runs.push(run);
  expect(`${t} completed once by research`, run.times === 1, run);
  expect(replay ? `${t}: the age progress rises by 10 (build without the rule)` : `${t}: no age progress from its completion in an earlier world`,
    run.extra === (replay ? 10 : 0), { extra: run.extra, before: b, after: a });
  expect(`${t} gives one attribute point`, run.attributes === 1, { before: b.attributes, after: a.attributes });
  const victory = t === TECH[0] ? "VICTORY_SCIENCE_MODERN" : "VICTORY_CULTURE_MODERN", want = WANT[t === TECH[0] ? 0 : 1];
  const got = vps().filter((e) => e.victory === victory);
  expect(replay ? `${t}: no victory point in an earlier world (build without the rule)` : `${t} gives ${want} victory points once, in this world`,
    replay ? got.length === 0 : got.length === 1 && got[0].points === want && got[0].age === world, { want, got });
  // No more research of the repeatable node: another node of the tree, if one is open, else what the game picks.
  for (const n of Array.from(GameInfo.ProgressionTreeNodes).filter((x) => x.ProgressionTree === GameInfo.ProgressionTreeNodes.lookup(t).ProgressionTree && !x.Repeatable)) {
    const other = { ProgressionTreeNodeType: n.$hash };
    if (!Game.PlayerOperations.canStart(me, op, other, false)?.Success) continue;
    Game.PlayerOperations.sendRequest(me, op, other);
    break;
  }
}
for (let i = 0; i < 90 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const before = { world, turn: Game.turn, points: points(), attributes: attributes(), techs: count(TECH[0]), civics: count(CIVIC[0]),
  times: count(TECH[0]) + count(CIVIC[0]), vps: vps() };
expect(none ? "the age is at its end; no Future node was completed" : "the age is at its end; each Future node was completed at least once",
  left() <= 0 && (none ? before.times === 0 : before.techs >= 1 && before.civics >= 1), before);
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, runs, before, replay, none, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0] ?? {};
const b = prev.before ?? {};
const replay = !!prev.replay;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "future_replay", phase: 2, name, ok: !!ok, detail }); };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const NEXT = { AGE_ANTIQUITY: "AGE_EXPLORATION", AGE_EXPLORATION: "AGE_MODERN" };
expect("the world is the next age and slot 0 is human", world === NEXT[b.world] && Players.get(me).isHuman, { world, from: b.world, turn: Game.turn });
const m = Game.AgeProgressManager;
const points = m.getCurrentAgeProgressionPoints(), max = m.getMaxAgeProgressionPoints();
const extra = points - Game.turn;  // 1 point per turn, from turn 1 on
const attributes = Array.from(GameInfo.Attributes).reduce((n, a) => n + (Players.get(me).Identity.getAvailableAttributePoints(a.AttributeType) ?? 0), 0);
const nodes = Array.from(GameInfo.ProgressionTreeNodes).filter((n) => n.Repeatable && ["TREE_TECHS_AQ", "TREE_CIVICS_AQ_MAIN"].includes(n.ProgressionTree))
  .map((n) => ({ node: n.ProgressionTreeNodeType, count: Game.ProgressionTrees.getNode(me, n.$hash)?.repeatedDepth ?? null }));
const detail = { turn: Game.turn, points, max, extra, percent: Math.round((points / max) * 1000) / 10, nodes, before: b };
if (replay) expect("negative control: the new age starts with 10 points for each earlier completion", b.times > 0 && extra === 10 * b.times, detail);
else expect("test: the new age starts at its normal points", (prev.none || b.times > 0) && Math.abs(extra) <= 1, detail);
// A story quest of the base game can give 1 point on this turn (ATTRIBUTE_QUEST_1017A at the Modern load: logs
// Balance_Identity.csv of 20261227-125811-w3, which names the source of each point). So 1 point more is allowed, and the
// two completions of phase 1 would show as 2 or more.
const again = attributes - b.attributes;
const attr = { again, before: b.attributes, now: attributes, times: b.times };
if (replay) expect("negative control: the attribute points are given again", b.times >= 2 && again >= b.times, attr);
else if (prev.none) expect("baseline: the load gives at most one attribute point (a story quest)", again <= 1, attr);
else expect("test: no attribute point is given again (at most one, from a story quest)", b.times >= 2 && again <= 1, attr);
const vps = ["VICTORY_SCIENCE_MODERN", "VICTORY_CULTURE_MODERN"].flatMap((v) => (Players.get(me).Victories?.getScoringForVictoryType(GameInfo.Victories.lookup(v)?.$hash) ?? [])
  .map((e) => ({ victory: v, name: `${e.name}`, points: e.points, turn: e.turn, age: GameInfo.Ages.lookup(e.age)?.AgeType ?? e.age }))).filter((e) => /future/i.test(e.name));
const here = vps.filter((e) => e.age === world), carried = vps.filter((e) => e.age !== world);
const vp = { before: b.vps, now: vps };
if (prev.none) expect("baseline: no victory point of a Future item", vps.length === 0, vp);
else if (!replay) {
  expect("test: the load gives no victory point of a Future item again", here.length === 0, vp);
  expect("the victory points of the earlier world are carried", (b.vps ?? []).length > 0 && carried.length === b.vps.length, vp);
} else if (world === "AGE_MODERN") expect("negative control: the Modern load gives the Modern item's victory points for the earlier completions",
  here.length === b.times && here.every((e) => e.points === (e.victory === "VICTORY_SCIENCE_MODERN" ? 3 : 10)), vp);
else expect("negative control: no victory point of a Future item before the Modern world", vps.length === 0, vp);
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, points, max, extra, attributes, again, nodes, vps };
