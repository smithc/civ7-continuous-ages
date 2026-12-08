// Scenario test of a node's max depth across a world transition (the Iron Working loss of runs 20261206-220345-w3 and
// -w5): the Gauls DLC adds Iron Working's only depth-2 unlock (WONDER_VIX) to the Antiquity world. Up to 0.8.0 the
// later worlds had max depth 1, and at the Exploration load the engine reset a mastered Iron Working to depth 0. The DLC
// copies (rule 2o) bring the row into the later worlds; the build check check_node_depths stops a build where a node
// has a lower max depth in a later world. Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01;
// suite: ContinuousAgesLive.json. Needs the Gauls DLC (the first check fails without it).
// Phase 1 (Antiquity world): Iron Working has a depth-2 row and max depth 2 here; Iron Working and Engineering (the
// control: max depth 2 in every world) researched the normal way to their mastery (a debug grant in an earlier world
// did not act like research after a transition: docs/reference/scenarios.md); slot 0 ends its own turns to the age end.
// Phase 2 (Exploration world): Iron Working is still at depth 2 and its max depth reads 2 (the test); Engineering is at
// depth 2 (control). The depth and max are read as the CATCHUP records read them (getNode depthUnlocked, maxDepth).
// Negative control: build --disable-rule dlccopy with --set CAExpect=lost: the bug comes back (Iron Working at depth 0,
// max depth 1, after the load; Engineering kept).
const me = GameContext.localPlayerID;
const IRON = "NODE_TECH_AQ_IRON_WORKING", ENGINEERING = "NODE_TECH_AQ_ENGINEERING";
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "dlc_node_depth", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const node = (n) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(n)?.$hash);
const depth = (n) => node(n)?.depthUnlocked ?? 0;
async function grant(n) { caLive.grantNode(n); for (let i = 0; i < 10 && depth(n) < 1; i++) await settle(500); return depth(n) >= 1; }
// Normal research of a node up to a depth: its missing prerequisites granted, then the research order and turns.
async function research(n, target) {
  const pre = {};
  for (const r of Array.from(GameInfo.ProgressionTreePrereqs).filter((p) => p.Node === n)) pre[r.PrereqNode] = depth(r.PrereqNode) >= 1 || await grant(r.PrereqNode);
  const args = { ProgressionTreeNodeType: GameInfo.ProgressionTreeNodes.lookup(n).$hash };
  const can = !!Game.PlayerOperations.canStart(me, PlayerOperationTypes.SET_TECH_TREE_NODE, args, false)?.Success;
  if (can) Game.PlayerOperations.sendRequest(me, PlayerOperationTypes.SET_TECH_TREE_NODE, args);
  await settle();
  let turns = 0;
  for (; turns < 10 && depth(n) < target; turns++) await caLive.endTurn();
  return { node: n, target, pre, can, turns, depth: depth(n), turn: Game.turn };
}
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const rows = Array.from(GameInfo.ProgressionTreeNodeUnlocks).filter((r) => r.ProgressionTreeNodeType === IRON).map((r) => `${r.TargetType}@${r.UnlockDepth}`);
const deep = rows.filter((r) => r.endsWith("@2"));
expect("setup: the Antiquity world, and Iron Working has a depth-2 unlock row (the Gauls DLC: WONDER_VIX)", world === "AGE_ANTIQUITY" && deep.length > 0, { world, deep });
if (deep.length === 0) return { ok: false, checks, error: "no depth-2 row for Iron Working: the Gauls DLC is not loaded" };
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
expect("setup: Iron Working's max depth reads 2 in the Antiquity world", node(IRON)?.maxDepth === 2, { max: node(IRON)?.maxDepth, d: depth(IRON) });
const iron1 = await research(IRON, 1);
const iron2 = await research(IRON, 2);
const eng1 = await research(ENGINEERING, 1);
const eng2 = await research(ENGINEERING, 2);
expect("setup: Iron Working and Engineering researched to their mastery (depth 2) the normal way", depth(IRON) === 2 && depth(ENGINEERING) === 2,
  { iron1, iron2, eng1, eng2, engineeringMax: node(ENGINEERING)?.maxDepth });
// Slot 0 ends its own turns to the age end (no AI play of slot 0).
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const end = { iron: depth(IRON), ironMax: node(IRON)?.maxDepth, engineering: depth(ENGINEERING), turn: Game.turn };
expect("the age is at its end, both nodes still mastered", left() <= 0 && end.iron === 2 && end.engineering === 2, { left: left(), end });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, end, transition: { auto: true } };

//// PHASE 2: the Exploration world
const me = GameContext.localPlayerID;
const IRON = "NODE_TECH_AQ_IRON_WORKING", ENGINEERING = "NODE_TECH_AQ_ENGINEERING";
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "dlc_node_depth", phase: 2, name, ok, detail }); };
const node = (n) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(n)?.$hash);
const prev = (globalThis.caPrev ?? [])[0] ?? {};
const lost = (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}` === "lost"; } catch (e) { return false; } })();
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const iron = { d: node(IRON)?.depthUnlocked ?? 0, max: node(IRON)?.maxDepth };
const eng = { d: node(ENGINEERING)?.depthUnlocked ?? 0, max: node(ENGINEERING)?.maxDepth };
expect("the world is Exploration and slot 0 is human", world === "AGE_EXPLORATION" && Players.get(me).isHuman, { world, turn: Game.turn, before: prev.end });
expect("control: Engineering (max depth 2 in every world) is still mastered", eng.d === 2, { engineering: eng });
if (lost) {
  // The negative control (--disable-rule dlccopy, as 0.8.0): the bug of runs 20261206-220345-w3 and -w5.
  expect("negative control: without the DLC copies Iron Working's max depth is 1 here and the mastered node was reset to depth 0",
    iron.max === 1 && iron.d === 0, { iron });
} else {
  expect("test: Iron Working is still mastered (depth 2) after the load into the Exploration world", iron.d === 2, { iron });
  expect("test: Iron Working's max depth reads 2 in the Exploration world (the Gauls row copied)", iron.max === 2, { iron });
}
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, iron, engineering: eng, expect: lost ? "lost" : "kept" };
