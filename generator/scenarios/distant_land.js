// Scenario test of rule 6d: land units in the Distant Lands in the Antiquity world (a player report of 2026-12-03: "they
// can cross the sea but can't enter the Distant Lands ... can't trade with them until the world age is in Exploration").
// Build: build_mod.py --install --checks; suite: ContinuousAgesLive.json. Antiquity world (the rule), the negative
// control build --disable-rule 6d with CAExpect=blocked (the base game's block), and StartAge=AGE_EXPLORATION (the
// reference: the Exploration world has no block).
// Engine (static disassembly of 1.5.1.41): the check whether a unit can enter a plot fails on a land plot in the
// owner's Distant Lands while the world age's Ages.NoVictoriesSecondaryHemisphere is true (in the base game: Antiquity
// only). It has no per-player exception. Rule 6d sets the column false in the Antiquity world (docs/vision.md: reaching
// the Distant Lands is the one system part treated as content).
//   control: an embarked Scout next to free land of the homeland goes ashore (in every entry)
//   test: an embarked Scout, Settler and Merchant next to free land of the Distant Lands go ashore (CAExpect=lands, the
//   default), or stay on the water (CAExpect=blocked: the --disable-rule 6d build)
// Slot 0 has the Exploration and the Modern Breakthrough (deep-water embarkation, as the player had). Tonga entry
// (Player0Civ=CIVILIZATION_TONGA, CAGrant=0, CAUnits=TEHINA): the Tehina crosses deep ocean before the gate in the base
// game, and with rule 6d it goes ashore in the Distant Lands too (the one case before the gate; docs/known-limits.md).
const me = GameContext.localPlayerID;
const P = Players.get(me);
const EXG = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", MOG = "NODE_TECH_CA_MODERN_BREAKTHROUGH";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const age = GameInfo.Ages.lookup(Game.age);
const world = age?.AgeType;
const flag = !!age?.NoVictoriesSecondaryHemisphere;
const expectParam = (() => { try { return Automation.getParameter("CurrentTest", "CAExpect"); } catch (e) { return null; } })();
const want = expectParam ?? "lands";
const checks = [];
const expect = (name, ok, detail = {}) => {
  checks.push({ name, ok: !!ok, detail });
  caLive.log({ scenario: "distant_land", world, want, flag, name, ok: !!ok, detail });
};
const depth = (n) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(n)?.$hash)?.depthUnlocked ?? 0;
async function grantTo(node, d) {
  for (let k = 0; k < 4 && depth(node) < d; k++) {
    const was = depth(node);
    caLive.grantNode(node);
    for (let i = 0; i < 10 && depth(node) <= was; i++) await settle(500);
  }
  return depth(node) >= d;
}
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
Visibility.revealAllPlots(me);
await settle();
// CAGrant=0: no grants (Tonga's Tehina crosses deep ocean before the gate, as in the base game); CAUnits=TEHINA+...: the
// units to test (joined by '+'; the first is also the homeland control).
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const grant = `${param("CAGrant", "1")}` !== "0";
const unitList = param("CAUnits", null) ? `${param("CAUnits", "")}`.split("+").map((t) => `UNIT_${t.trim().replace(/^UNIT_/, "")}`)
  : ["UNIT_SCOUT", "UNIT_SETTLER", "UNIT_MERCHANT"];
if (grant) expect("setup: the Exploration and the Modern Breakthrough are granted", (await grantTo(EXG, 1)) && (await grantTo(MOG, 1)),
  { exg: depth(EXG), mog: depth(MOG) });
else expect("setup: no grants; behind the Exploration Breakthrough", !caLive.hasNode(EXG), { exg: depth(EXG), civ: GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType });
await settle();

// Free, unowned, passable land L next to free sea W whose neighbours are all unowned (no foreign border in the way).
const W = GameplayMap.getGridWidth(), H = GameplayMap.getGridHeight();
const dirs = Object.entries(DirectionTypes).filter(([k]) => k !== "NO_DIRECTION").map(([, v]) => v);
const adj = (p) => dirs.map((d) => GameplayMap.getAdjacentPlotLocation(p, d)).filter((q) => q && q.x >= 0 && q.y >= 0);
const free = (x, y) => (MapUnits.getUnits(x, y)?.length ?? 0) === 0;
const used = [];
function pick(distant) {
  for (let y = 3; y < H - 3; y++) for (let x = 0; x < W; x++) {
    if (GameplayMap.isWater(x, y) || P.isDistantLands({ x, y }) !== distant) continue;
    if (GameplayMap.getOwner(x, y) !== -1 || GameplayMap.isImpassable(x, y) || !free(x, y)) continue;
    if (used.some((u) => GameplayMap.getPlotDistance(u.x, u.y, x, y) < 4)) continue;
    const w = adj({ x, y }).find((q) => GameplayMap.isWater(q.x, q.y) && !GameplayMap.isLake(q.x, q.y) && free(q.x, q.y)
      && adj(q).every((r) => GameplayMap.getOwner(r.x, r.y) === -1));
    if (w) { used.push({ x, y }); return { land: { x, y }, water: w }; }
  }
  return null;
}
const at = (u) => u ? { x: u.location.x, y: u.location.y, embarked: u.isEmbarked, water: GameplayMap.isWater(u.location.x, u.location.y),
  distant: P.isDistantLands(u.location), moves: u.Movement?.movementMovesRemaining } : null;
async function goAshore(type, distant, existing = null) {
  const c = existing?.c ?? pick(distant);
  if (!c) return { type, placed: false, error: "no plot" };
  const u0 = existing ? { id: existing.id } : await caLive.createUnitAndWait(type, c.water.x, c.water.y);
  const u = u0 ? Units.get(u0.id) : null;
  if (!u) return { type, c, placed: false };
  const start = at(u);
  const args = { X: c.land.x, Y: c.land.y };
  const can = Game.UnitOperations.canStart(u.id, UnitOperationTypes.MOVE_TO, args, false);
  if (can?.Success) Game.UnitOperations.sendRequest(u.id, UnitOperationTypes.MOVE_TO, args);
  for (let i = 0; i < 20; i++) {
    const v = Units.get(u.id);
    if (v && !GameplayMap.isWater(v.location.x, v.location.y)) break;
    await settle(500);
  }
  const end = at(Units.get(u.id));
  return { type, c, id: u.id, placed: true, start, startOnWater: !!start?.water, canStart: !!can?.Success, end,
           ashore: !!end && !end.water && !end.embarked };
}

const home = await goAshore(unitList[0], false);
expect(`control: an embarked ${unitList[0].replace("UNIT_", "").toLowerCase()} next to free homeland land goes ashore`,
  home.placed && home.startOnWater && home.ashore && !home.end.distant, home);

const units = [];
for (const type of unitList) units.push(await goAshore(type, true));
for (const r of units) {
  const name = r.type.replace("UNIT_", "").toLowerCase();
  const setupOk = r.placed && r.startOnWater;
  if (want === "blocked")
    expect(`test: an embarked ${name} next to free Distant Lands land stays on the water (${world})`, setupOk && !r.ashore && r.end?.water, r);
  else
    expect(`test: an embarked ${name} next to free Distant Lands land goes ashore (${world})`, setupOk && r.ashore && r.end?.distant, r);
}
// A new turn (full moves again): the Scout tries once more.
await caLive.endTurn();
const scout = units[0];
if (scout.placed && Units.get(scout.id)) {
  const again = await goAshore(scout.type, true, { c: scout.c, id: scout.id });
  if (want === "blocked")
    expect("test: on the next turn, with full moves, the Scout still stays on the water", again.startOnWater && !again.ashore, again);
  else if (!scout.ashore)
    expect("test: on the next turn the Scout goes ashore", again.ashore, again);
} else if (want === "blocked") {
  expect("test: on the next turn, with full moves, the Scout still stays on the water", false, { error: "Scout gone", scout });
}
expect(`world flag NoVictoriesSecondaryHemisphere is ${want === "blocked"} (${world})`, flag === (want === "blocked"), { flag });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, world, want, flag };
