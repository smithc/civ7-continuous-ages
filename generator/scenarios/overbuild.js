// Scenario test of overbuilding (a player report of 2026-12-15: "In a sector with a library and an Academy, I am
// unable to build an Observatory with Astronomy unlocked"; build: build_mod.py --install --checks; suite:
// ContinuousAgesLive.json). The base game lets a building replace (overbuild) a building of an earlier age than the
// world age. Rule 2 gives a later-age building the world age as its Age, so in the Antiquity world the Library,
// Academy and Observatory all have the Age AGE_ANTIQUITY.
//   setup: a Library and an Academy bought on one tile next to slot 0's capital (Writing and Mathematics granted)
//   then the Exploration Breakthrough and Astronomy granted; the Observatory's placement on that tile is read from
//   the engine (city.Yields.calculateAllBuildingsPlacements: overbuiltConstructibleID; CityCommands PURCHASE at the
//   tile), and the Observatory is bought there when the engine allows it
// CAExpect=overbuild (the default): the Observatory replaces one of the two buildings (as in the base game's
// Exploration world). CAExpect=none: the engine offers no overbuild on that tile (the Antiquity world).
const me = GameContext.localPlayerID;
const P = Players.get(me);
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH";
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const want = `${param("CAExpect", "overbuild")}`;
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => {
  checks.push({ name, ok, detail });
  caLive.log({ scenario: "overbuild", name, ok, detail });
};
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital);
const city = Cities.get(cityId);
const unlockOf = (type) => GameInfo.ProgressionTreeNodeUnlocks.filter((u) => u.TargetType === type).map((u) => u.ProgressionTreeNodeType);
const LIB = "BUILDING_LIBRARY", ACA = "BUILDING_ACADEMY", OBS = "BUILDING_OBSERVATORY";
const ages = Object.fromEntries([LIB, ACA, OBS].map((t) => [t, GameInfo.Constructibles.lookup(t)?.Age ?? null]));
caLive.log({ scenario: "overbuild", world, ages, unlocks: { [LIB]: unlockOf(LIB), [ACA]: unlockOf(ACA), [OBS]: unlockOf(OBS) } });
const onPlot = (loc) => (MapConstructibles.getConstructibles(loc.x, loc.y) ?? [])
  .map((c) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(c)?.type)?.ConstructibleType).filter(Boolean);
const purchaseArgs = (type, loc) => ({ ConstructibleType: GameInfo.Constructibles.lookup(type).$index, X: loc.x, Y: loc.y });
const canBuy = (type, loc) => Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, purchaseArgs(type, loc), false);
async function buy(type, loc) {
  const r = canBuy(type, loc);
  if (!r?.Success) return { bought: false, reasons: r?.FailureReasons ?? null, unlock: r?.NeededUnlock ?? null };
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, purchaseArgs(type, loc));
  const ok = await caLive.waitFor(() => onPlot(loc).includes(type), 10000);
  return { bought: !!ok, on: onPlot(loc) };
}

// Setup: the techs, gold, and a tile next to the capital that takes a Library and then an Academy.
for (const t of [LIB, ACA]) for (const n of unlockOf(t)) if (/^NODE_TECH_AQ_/.test(n)) await caLive.grantNodeAndWait(n);
for (let i = 0; i < 6; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle(1500);
let tile = null;
const plots = (city.getPurchasedPlots() ?? []).map((idx) => ({ ...GameplayMap.getLocationFromIndex(idx), index: idx }))
  .filter((l) => !(l.x === city.location.x && l.y === city.location.y));
const setup = { plots: plots.length, how: "purchase", refused: null };
for (const loc of plots) {
  if (!canBuy(LIB, loc)?.Success) continue;
  setup.library = await buy(LIB, loc);
  if (!setup.library.bought) continue;
  setup.academy = await buy(ACA, loc);
  tile = loc;
  break;
}
// A world where the purchase is refused (for example an Antiquity building in the Exploration world): the debug
// call that the tuner's map panel uses places both on a land tile next to the capital. The reason is recorded.
if (!tile) {
  const first = plots.find((l) => !GameplayMap.isWater(l.x, l.y) && !GameplayMap.isImpassable(l.x, l.y) && onPlot(l).length === 0);
  setup.refused = first ? { [LIB]: canBuy(LIB, first) ?? null } : "no land tile";
  if (first) {
    setup.how = "CREATE_ELEMENT";
    for (const t of [LIB, ACA]) {
      Game.PlayerOperations.sendRequest(me, "CREATE_ELEMENT", { Kind: "CONSTRUCTIBLE", Type: t, Location: { x: first.x, y: first.y }, Owner: me });
      await caLive.waitFor(() => onPlot(first).includes(t), 10000);
    }
    tile = first;
  }
}
const before = tile ? onPlot(tile) : [];
expect("setup: a Library and an Academy on one tile", !!tile && before.includes(LIB) && before.includes(ACA), { tile, setup, before });
if (!tile || !before.includes(ACA)) return { ok: false, error: "setup failed", world, ages, setup, checks };

// The Observatory, past the gate.
// The control build (base game rules) has no Breakthrough node: then the check records its absence.
const gateNode = !!GameInfo.ProgressionTreeNodes.lookup(GATE);
expect("the Exploration Breakthrough granted (or absent: base-game control build)", gateNode ? await caLive.grantNodeAndWait(GATE) : true, { gateNode });
for (const n of unlockOf(OBS)) expect(`${n} granted`, await caLive.grantNodeAndWait(n));
await settle();
const obsDef = GameInfo.Constructibles.lookup(OBS);
const query = (Game.CityOperations.canStartQuery(cityId, CityOperationTypes.BUILD, CityQueryType.Constructible) ?? [])
  .find((x) => x.index === obsDef.$index)?.result;
const build = Game.CityOperations.canStart(cityId, CityOperationTypes.BUILD, { ConstructibleType: obsDef.$index }, false);
const all = city.Yields?.calculateAllBuildingsPlacements?.();
const placements = all?.buildings?.find((b) => b.constructibleType == obsDef.$hash)?.placements ?? [];
const atTile = placements.find((p) => p.plotID == tile.index);
const overbuilt = atTile?.overbuiltConstructibleID;
// The id is the definition's $index (model-place-building-v2.js compares it with collectionIndex = def.$index).
const overbuiltType = overbuilt !== undefined && overbuilt !== null && overbuilt != -1
  ? GameInfo.Constructibles.find((c) => c.$index == overbuilt)?.ConstructibleType ?? `${overbuilt}` : null;
const buyTile = canBuy(OBS, tile);
const engine = {
  world, ages,
  observatoryCanBuild: !!query?.Success, neededUnlock: query?.NeededUnlock ?? null,
  buildPlots: (build?.Plots ?? []).includes(tile.index), buildExpand: (build?.ExpandUrbanPlots ?? []).includes(tile.index),
  placementPlots: placements.length, tileInPlacements: !!atTile, overbuiltConstructibleID: overbuilt ?? null, overbuiltType,
  purchaseAtTile: !!buyTile?.Success, purchaseReasons: buyTile?.FailureReasons ?? null,
};
caLive.log({ scenario: "overbuild", engine });
expect("the Observatory can be built in the capital (somewhere)", !!query?.Success, engine);
let after = before;
if (buyTile?.Success) {
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, purchaseArgs(OBS, tile));
  await caLive.waitFor(() => onPlot(tile).includes(OBS), 10000);
  after = onPlot(tile);
}
const replaced = after.includes(OBS) && (!after.includes(LIB) || !after.includes(ACA));
const result = { tile, before, after, replaced, ...engine };
if (want === "none") {
  expect("no overbuild: the engine offers the tile to the Observatory with no building to replace", !overbuiltType && !replaced, result);
} else {
  expect("overbuild: the engine names a building on the tile to replace", !!overbuiltType && [LIB, ACA].includes(overbuiltType), result);
  expect("overbuild: the Observatory bought on the tile replaces the Library or the Academy", replaced, result);
}
return { ok: checks.every((c) => c.ok), want, result, failed: checks.filter((c) => !c.ok), checks };
