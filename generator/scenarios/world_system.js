// Scenario test of rule 2p: effects of a world system count only in their own world age, the victory point part.
// Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json.
//   Literacy (an Antiquity civic) gives +2 science victory points (VICTORY_SCIENCE_MODERN). Up to 0.8.0 the engine gave
//   them again at each world load (it attaches again the unlock rows of each node's current depth), so a civ had
//   Literacy three times by the Modern world. With the rule the row names a copy that needs the Antiquity world.
//   The points are read as the game's victory screen reads them: Players.get(id).Victories.getScoringForVictoryType(hash)
//   gives one entry per grant (name, points, turn, age, trackerType).
//   The treasure-fleet part of the rule has no step here: a placed Havana Harbor and a debug-granted Inca civic were
//   never in the active modifier list, also in the Exploration world on both builds (runs 20261207-011543-w1 to
//   012901-w1), so the list cannot show it. The build proves that part.
// Phase 1 (Antiquity world): Literacy researched the normal way gives one entry of +2 with the age Antiquity; slot 0
// ends its own turns to the age end.
// Phase 2 (Exploration world): no Literacy entry of the Exploration world (the test); the Antiquity entry is carried.
// Negative control: build --disable-rule worldsys with --set CAExpect=again: Literacy has a second entry of +2 with the
// age Exploration.
const me = GameContext.localPlayerID;
const LITERACY = "NODE_CIVIC_AQ_MAIN_LITERACY";
const again = (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}` === "again"; } catch (e) { return false; } })();
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "world_system", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const depth = (n) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(n)?.$hash)?.depthUnlocked ?? 0;
async function grant(n) { caLive.grantNode(n); for (let i = 0; i < 10 && depth(n) < 1; i++) await settle(500); return depth(n) >= 1; }
// Normal research of a civic: its missing prerequisites granted, then the research order and turns.
async function research(n) {
  const pre = {};
  for (const r of Array.from(GameInfo.ProgressionTreePrereqs).filter((p) => p.Node === n)) pre[r.PrereqNode] = depth(r.PrereqNode) >= 1 || await grant(r.PrereqNode);
  const args = { ProgressionTreeNodeType: GameInfo.ProgressionTreeNodes.lookup(n).$hash };
  const can = !!Game.PlayerOperations.canStart(me, PlayerOperationTypes.SET_CULTURE_TREE_NODE, args, false)?.Success;
  if (can) Game.PlayerOperations.sendRequest(me, PlayerOperationTypes.SET_CULTURE_TREE_NODE, args);
  await settle();
  let turns = 0;
  for (; turns < 15 && depth(n) < 1; turns++) await caLive.endTurn();
  return { node: n, pre, can, turns, depth: depth(n), turn: Game.turn };
}
const science = GameInfo.Victories.lookup("VICTORY_SCIENCE_MODERN")?.$hash;
const entries = () => (Players.get(me).Victories?.getScoringForVictoryType(science) ?? []).map((e) => ({
  name: `${e.name}`, points: e.points, turn: e.turn, age: GameInfo.Ages.lookup(e.age)?.AgeType ?? e.age, tracker: e.trackerType }));
const literacy = () => entries().filter((e) => /LITERACY/i.test(e.name));
const points = () => Players.get(me).Victories?.getPointsForVictoryType(science) ?? null;
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
expect("setup: the Antiquity world, slot 0 human, without Literacy; the victory point reader works", world === "AGE_ANTIQUITY" && Players.get(me).isHuman
  && depth(LITERACY) === 0 && science !== undefined && Array.isArray(Players.get(me).Victories?.getScoringForVictoryType(science)),
  { world, literacy: depth(LITERACY), science, again });
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
const before = { points: points(), literacy: literacy() };
const lit = await research(LITERACY);
const after = { points: points(), literacy: literacy() };
expect("Literacy researched the normal way gives one victory point entry of +2 with the age Antiquity",
  lit.depth >= 1 && after.literacy.length === 1 && after.literacy[0].points === 2 && after.literacy[0].age === "AGE_ANTIQUITY", { lit, before, after });
// Slot 0 ends its own turns to the age end (no AI play of slot 0).
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const end = { points: points(), literacy: literacy(), turn: Game.turn };
expect("the age is at its end, Literacy still has one entry", left() <= 0 && end.literacy.length === 1, { left: left(), end });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, end, again, transition: { auto: true } };

//// PHASE 2: the Exploration world
const me = GameContext.localPlayerID;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "world_system", phase: 2, name, ok, detail }); };
const prev = (globalThis.caPrev ?? [])[0] ?? {};
const again = !!prev.again;
const science = GameInfo.Victories.lookup("VICTORY_SCIENCE_MODERN")?.$hash;
const entries = () => (Players.get(me).Victories?.getScoringForVictoryType(science) ?? []).map((e) => ({
  name: `${e.name}`, points: e.points, turn: e.turn, age: GameInfo.Ages.lookup(e.age)?.AgeType ?? e.age, tracker: e.trackerType }));
const literacy = entries().filter((e) => /LITERACY/i.test(e.name));
const points = Players.get(me).Victories?.getPointsForVictoryType(science) ?? null;
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
expect("the world is Exploration and slot 0 is human", world === "AGE_EXPLORATION" && Players.get(me).isHuman, { world, turn: Game.turn, before: prev.end });
const here = literacy.filter((e) => e.age === "AGE_EXPLORATION");
const detail = { literacy, points, pointsBefore: prev.end?.points };
if (again) expect("negative control: without the rule, the Exploration load gives Literacy's +2 again (an entry with the age Exploration)",
  here.length === 1 && here[0].points === 2, detail);
else expect("test: the Exploration load does not give Literacy's victory points again (no entry with the age Exploration)", here.length === 0, detail);
expect("Literacy's Antiquity entry is carried into the Exploration world", literacy.some((e) => e.age === "AGE_ANTIQUITY" && e.points === 2), detail);
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, literacy, points, expect: again ? "again" : "once" };
