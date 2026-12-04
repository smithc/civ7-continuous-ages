// Scenario test of rule 6d across the world transition (build: build_mod.py --install --checks --age-points 8
// --fast-test 0.01; suite: ContinuousAgesLive.json). Rule 6d makes the Distant Lands reachable in the Antiquity world for
// a civ that can cross the ocean (docs/vision.md: the one system part treated as content). The base game never has a
// civ with a settlement in the other hemisphere at the Exploration load; this test makes one.
// Phase 1 (Antiquity): with both Breakthroughs, slot 0 founds a town in the Distant Lands, buys a Granary there (the
// world's plot checks for building read the same flag), and leaves a Scout there; slot 0 then only ends its turns until
// the game makes the transition.
// Phase 2 (Exploration): the town is still slot 0's, on its plot, with its Granary; the Scout is on its plot; the
// Exploration legacy scores and the treasure resources near the town are recorded.
// Negative control: --disable-rule 6d (the Settler cannot found a town there: phase 1 fails).
const me = GameContext.localPlayerID;
const P = Players.get(me);
const checks = [];
const note = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "distant_transition", phase: 1, name, ok: !!ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const depth = (n) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(n)?.$hash)?.depthUnlocked ?? 0;
async function grantTo(node, d) {
  for (let k = 0; k < 4 && depth(node) < d; k++) {
    const was = depth(node); caLive.grantNode(node);
    for (let i = 0; i < 10 && depth(node) <= was; i++) await settle(500);
  }
  return depth(node) >= d;
}
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
Visibility.revealAllPlots(me);
await settle();
const granted = { exg: await grantTo("NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", 1), mog: await grantTo("NODE_TECH_CA_MODERN_BREAKTHROUGH", 1),
                  agriculture: await grantTo("NODE_TECH_AQ_AGRICULTURE", 1) };
const flag = !!GameInfo.Ages.lookup(Game.age)?.NoVictoriesSecondaryHemisphere;
note("setup: Breakthroughs and Agriculture granted; rule 6d: the world's hemisphere block is off", granted.exg && granted.mog && granted.agriculture && !flag, { granted, flag });
const W = GameplayMap.getGridWidth(), H = GameplayMap.getGridHeight();
const freeArea = (x, y, r) => GameplayMap.getPlotIndicesInRadius(x, y, r).every((i) => {
  const q = GameplayMap.getLocationFromIndex(i);
  return GameplayMap.getOwner(q.x, q.y) === -1 && !MapCities.getCity(q.x, q.y);
});
let site = null;
for (let y = 4; y < H - 4 && !site; y++) for (let x = 0; x < W && !site; x++) {
  if (GameplayMap.isWater(x, y) || GameplayMap.isImpassable(x, y) || !P.isDistantLands({ x, y })) continue;
  if ((MapUnits.getUnits(x, y)?.length ?? 0) || !freeArea(x, y, 4)) continue;
  site = { x, y };
}
if (!site) return { ok: false, error: "no free site in the Distant Lands", checks };
const settler = await caLive.createUnitAndWait("UNIT_SETTLER", site.x, site.y);
const s = settler ? Units.get(settler.id) : null;
const sAt = s ? { x: s.location.x, y: s.location.y, distant: P.isDistantLands(s.location) } : null;
const can = s ? Game.UnitOperations.canStart(s.id, "UNITOPERATION_FOUND_CITY", {}, false) : null;
if (can?.Success) Game.UnitOperations.sendRequest(s.id, "UNITOPERATION_FOUND_CITY", {});
const city = await caLive.waitFor(() => P.Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c && sAt && c.location.x === sAt.x && c.location.y === sAt.y) ?? null, 15000);
note("a town is founded in the Distant Lands (Antiquity)", !!city && P.isDistantLands(city.location), { site, settler: sAt, canFound: !!can?.Success, reasons: can?.FailureReasons ?? null });
// A Granary bought in that town (gold given first).
const has = (cityId, type) => (Cities.get(cityId)?.Constructibles?.getIds() ?? [])
  .some((k) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(k)?.type)?.ConstructibleType === type);
const bought = { allowed: false, bought: false, unlock: null };
if (city) {
  for (let i = 0; i < 4; i++) P.Treasury.changeGoldBalance(500, -1);
  await settle(1500);
  const d = GameInfo.Constructibles.lookup("BUILDING_GRANARY");
  bought.unlock = Game.CityCommands.canStart(city.id, CityCommandTypes.PURCHASE, { ConstructibleType: d.$index }, false)?.NeededUnlock ?? null;
  for (const idx of Cities.get(city.id).getPurchasedPlots() ?? []) {
    const loc = GameplayMap.getLocationFromIndex(idx);
    const args = { ConstructibleType: d.$index, X: loc.x, Y: loc.y };
    if (!Game.CityCommands.canStart(city.id, CityCommandTypes.PURCHASE, args, false)?.Success) continue;
    bought.allowed = true;
    Game.CityCommands.sendRequest(city.id, CityCommandTypes.PURCHASE, args);
    for (let i = 0; i < 10 && !has(city.id, "BUILDING_GRANARY"); i++) await settle(500);
    bought.bought = has(city.id, "BUILDING_GRANARY");
    break;
  }
}
note("the Distant Lands town buys a Granary", bought.bought, bought);
const scoutPlot = city ? GameplayMap.getPlotIndicesInRadius(city.location.x, city.location.y, 2).map((i) => GameplayMap.getLocationFromIndex(i))
  .find((q) => !GameplayMap.isWater(q.x, q.y) && !GameplayMap.isImpassable(q.x, q.y) && !MapCities.getCity(q.x, q.y) && !(MapUnits.getUnits(q.x, q.y)?.length)) : null;
const scout = scoutPlot ? await caLive.createUnitAndWait("UNIT_SCOUT", scoutPlot.x, scoutPlot.y) : null;
const sc = scout ? Units.get(scout.id) : null;
const before = {
  city: city ? { x: city.location.x, y: city.location.y, name: city.name, isTown: city.isTown, pop: city.population, owner: city.owner } : null,
  granary: bought.bought,
  scout: sc ? { x: sc.location.x, y: sc.location.y, distant: P.isDistantLands(sc.location) } : null,
  cityCount: P.Cities.getCityIds().length,
};
note("a Scout stands on Distant Lands land", !!before.scout?.distant, before.scout ?? {});
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
note("the age is at its end", left() <= 0, { turn: Game.turn, left: left() });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((x) => x.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const P = Players.get(me);
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const note = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "distant_transition", phase: 2, name, ok: !!ok, detail }); };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
note("the world is Exploration", world === "AGE_EXPLORATION", { world, turn: Game.turn });
const cid = prev.city ? MapCities.getCity(prev.city.x, prev.city.y) : null;
const c = cid ? Cities.get(cid) : null;
const has = (cityId, type) => (Cities.get(cityId)?.Constructibles?.getIds() ?? [])
  .some((k) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(k)?.type)?.ConstructibleType === type);
const cityNow = c ? { x: c.location.x, y: c.location.y, name: c.name, owner: c.owner, isTown: c.isTown, pop: c.population,
                      distant: P.isDistantLands(c.location), granary: has(c.id, "BUILDING_GRANARY") } : null;
note("the Distant Lands town is still slot 0's, on its plot, with its Granary", !!c && c.owner === me && cityNow.granary === !!prev.granary,
  { before: prev.city, granaryBefore: prev.granary, now: cityNow });
const sc = prev.scout ? (MapUnits.getUnits(prev.scout.x, prev.scout.y) ?? []).map((id) => Units.get(id)).find((u) => u?.owner === me) : null;
note("the Scout is still on its Distant Lands plot", !!sc, { before: prev.scout });
const mine = P.Cities.getCityIds().map((id) => Cities.get(id)).filter(Boolean);
const scores = () => Object.fromEntries(Array.from(GameInfo.LegacyPaths).filter((d) => d.LegacyPathType.includes("EXPLORATION"))
  .map((d) => [d.LegacyPathType.replace("LEGACY_PATH_EXPLORATION_", ""), P.LegacyPaths?.getScore(d.LegacyPathType) ?? null]));
const s0 = scores();
const treasure = c ? GameplayMap.getPlotIndicesInRadius(c.location.x, c.location.y, 3).map((i) => GameplayMap.getLocationFromIndex(i))
  .map((q) => GameInfo.Resources.lookup(GameplayMap.getResourceType(q.x, q.y))).filter((r) => r?.ResourceClassType === "RESOURCECLASS_TREASURE").map((r) => r.ResourceType) : [];
for (let i = 0; i < 3; i++) { try { await caLive.endTurn(60000); } catch (e) { /* recorded below */ } }
const s3 = scores();
note("records: legacy scores and treasure resources", true, { distantCities: mine.filter((x) => P.isDistantLands(x.location)).length,
  cityCount: mine.length, beforeCount: prev.cityCount, scoresAtLoad: s0, scoresAfterThreeTurns: s3, treasureNearTown: treasure, turn: Game.turn });
return { ok: checks.every((x) => x.ok), checks, cityNow, s0, s3, treasure };
