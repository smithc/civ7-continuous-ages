// Scenario test of overbuilding across a world transition (known limit U-OVERBUILD; a player report of 2026-12-15).
// Claim under test: a civ ahead of the Antiquity world cannot overbuild its Library and Academy there, but it can after
// the transition, and an Exploration building that it built early stays current (not an overbuild target, no lost
// adjacency). The engine could keep an "age built" per building; this test tells. Build: build_mod.py --install --checks
// --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json.
// Phase 1 (Antiquity world): Library and Academy bought on tile A (the purchased tile with the most adjacent resources);
// the Exploration Breakthrough and Astronomy granted; the Observatory bought on an empty tile B; tile A offers no
// overbuild (as overbuild.js CAExpect=none); the science of tiles A and B recorded; slot 0 ends its turns to the age end.
// Phase 2 (Exploration world): Library and Academy now have an earlier age; Education granted; the University's placement
// on tile A names the Library or Academy, and the University bought there replaces one (the test); no building's
// placement on tile B names the Observatory (the test: it stays current); tile B's science does not drop (the test);
// tile A's science drops (the control: the measurement sees a building become old).
// CAExpect=control: the base-game control build. There the Observatory cannot be built in the Antiquity world (a check);
// phase 2 tests tile A only.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH";
const LIB = "BUILDING_LIBRARY", ACA = "BUILDING_ACADEMY", OBS = "BUILDING_OBSERVATORY";
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const control = `${param("CAExpect", "")}` === "control";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "overbuild_transition", phase: 1, name, ok, detail }); };
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital);
const city = Cities.get(cityId);
const unlockOf = (type) => GameInfo.ProgressionTreeNodeUnlocks.filter((u) => u.TargetType === type).map((u) => u.ProgressionTreeNodeType);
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
const SCI = GameInfo.Yields.lookup("YIELD_SCIENCE");
const science = (idx) => {
  let s = 0;
  for (const [t, v] of GameplayMap.getYields(idx, me) ?? []) if (t == SCI.$index || t == SCI.$hash || t === "YIELD_SCIENCE") s += v;
  return s;
};
const workersAt = (idx) => { try { return (city.Workers.GetAllPlacementInfo() ?? []).filter((w) => w.PlotIndex == idx)
  .map((w) => ({ n: w.NumWorkers ?? null, yields: w.CurrentYields ?? null })); } catch (e) { return `error ${e}`; } };
const adjResources = (loc) => (GameplayMap.getPlotIndicesInRadius(loc.x, loc.y, 1) ?? []).filter((i) => {
  const l = GameplayMap.getLocationFromIndex(i);
  return !(l.x === loc.x && l.y === loc.y) && GameplayMap.getResourceType(l.x, l.y) != ResourceTypes.NO_RESOURCE;
}).length;
const placementsOf = (type) => {
  const def = GameInfo.Constructibles.lookup(type);
  if (!def) return [];  // the base game's Antiquity data has no Observatory (control build)
  return city.Yields?.calculateAllBuildingsPlacements?.()?.buildings?.find((b) => b.constructibleType == def.$hash)?.placements ?? [];
};
const typeOfIndex = (i) => (i === undefined || i === null || i == -1) ? null
  : GameInfo.Constructibles.find((c) => c.$index == i)?.ConstructibleType ?? `${i}`;

// Setup: techs, gold, tile A.
for (const t of [LIB, ACA]) for (const n of unlockOf(t)) if (/^NODE_TECH_AQ_/.test(n)) await caLive.grantNodeAndWait(n);
for (let i = 0; i < 8; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle(1500);
const plots = (city.getPurchasedPlots() ?? []).map((idx) => ({ ...GameplayMap.getLocationFromIndex(idx), index: idx }))
  .filter((l) => !(l.x === city.location.x && l.y === city.location.y))
  .map((l) => ({ ...l, adj: adjResources(l) })).sort((a, b) => b.adj - a.adj);
let tileA = null;
const setup = {};
for (const loc of plots) {
  if (!canBuy(LIB, loc)?.Success) continue;
  setup.library = await buy(LIB, loc);
  if (!setup.library.bought) continue;
  setup.academy = await buy(ACA, loc);
  tileA = loc;
  break;
}
const onA = tileA ? onPlot(tileA) : [];
expect("setup: a Library and an Academy bought on tile A", !!tileA && onA.includes(LIB) && onA.includes(ACA), { world, tileA, setup, onA });
if (!tileA || !onA.includes(ACA)) return { ok: false, error: "setup failed", world, checks };

// The Observatory on an empty tile B (mod build), or its absence (control build).
const gateNode = !!GameInfo.ProgressionTreeNodes.lookup(GATE);
if (gateNode) expect("the Exploration Breakthrough granted", await caLive.grantNodeAndWait(GATE));
const obsUnlocks = unlockOf(OBS);
for (const n of obsUnlocks) await caLive.grantNodeAndWait(n);
await settle();
let tileB = null;
const obsPlacements = placementsOf(OBS);
const atA = obsPlacements.find((p) => p.plotID == tileA.index);
if (control) {
  expect("control build: the Observatory cannot be built in the Antiquity world", obsPlacements.length === 0 && !gateNode,
    { gateNode, obsUnlocks, defined: !!GameInfo.Constructibles.lookup(OBS), placements: obsPlacements.length });
} else {
  expect("tile A offers no overbuild to the Observatory in the Antiquity world", !typeOfIndex(atA?.overbuiltConstructibleID) && !canBuy(OBS, tileA)?.Success,
    { inPlacements: !!atA, overbuilt: atA?.overbuiltConstructibleID ?? null });
  for (const p of obsPlacements) {
    const loc = { ...GameplayMap.getLocationFromIndex(p.plotID), index: p.plotID };
    if (p.plotID == tileA.index || onPlot(loc).length > 0 || typeOfIndex(p.overbuiltConstructibleID)) continue;
    const r = await buy(OBS, loc);
    if (r.bought) { tileB = loc; break; }
  }
  expect("setup: the Observatory bought on an empty tile B", !!tileB, { tileB, onB: tileB ? onPlot(tileB) : null, placements: obsPlacements.length });
  if (!tileB) return { ok: false, error: "no tile B", world, checks };
}
await settle();
const before = {
  turn: Game.turn, world,
  A: { ...tileA, on: onPlot(tileA), science: science(tileA.index), workers: workersAt(tileA.index) },
  B: tileB ? { ...tileB, on: onPlot(tileB), science: science(tileB.index), workers: workersAt(tileB.index) } : null,
  ages: Object.fromEntries([LIB, ACA, OBS].map((t) => [t, GameInfo.Constructibles.lookup(t)?.Age ?? null])),
};
caLive.log({ scenario: "overbuild_transition", phase: 1, before });

// Slot 0 ends its own turns to the age end (no AI play of slot 0).
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const end = { turn: Game.turn, A: { on: onPlot(tileA), science: science(tileA.index) }, B: tileB ? { on: onPlot(tileB), science: science(tileB.index) } : null };
expect("the age is at its end; tile A still has the Library and Academy", left() <= 0 && end.A.on.includes(LIB) && end.A.on.includes(ACA)
  && (!tileB || end.B.on.includes(OBS)), { left: left(), end });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, before, end, transition: { auto: true } };

//// PHASE 2: the Exploration world
const me = GameContext.localPlayerID;
const P = Players.get(me);
const LIB = "BUILDING_LIBRARY", ACA = "BUILDING_ACADEMY", OBS = "BUILDING_OBSERVATORY", UNI = "BUILDING_UNIVERSITY";
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const control = `${param("CAExpect", "")}` === "control";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "overbuild_transition", phase: 2, name, ok, detail }); };
const prev = (globalThis.caPrev ?? [])[0] ?? {};
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital);
const city = Cities.get(cityId);
const unlockOf = (type) => GameInfo.ProgressionTreeNodeUnlocks.filter((u) => u.TargetType === type).map((u) => u.ProgressionTreeNodeType);
const onPlot = (loc) => (MapConstructibles.getConstructibles(loc.x, loc.y) ?? [])
  .map((c) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(c)?.type)?.ConstructibleType).filter(Boolean);
const purchaseArgs = (type, loc) => ({ ConstructibleType: GameInfo.Constructibles.lookup(type).$index, X: loc.x, Y: loc.y });
const canBuy = (type, loc) => Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, purchaseArgs(type, loc), false);
const SCI = GameInfo.Yields.lookup("YIELD_SCIENCE");
const science = (idx) => {
  let s = 0;
  for (const [t, v] of GameplayMap.getYields(idx, me) ?? []) if (t == SCI.$index || t == SCI.$hash || t === "YIELD_SCIENCE") s += v;
  return s;
};
const workersAt = (idx) => { try { return (city.Workers.GetAllPlacementInfo() ?? []).filter((w) => w.PlotIndex == idx)
  .map((w) => ({ n: w.NumWorkers ?? null, yields: w.CurrentYields ?? null })); } catch (e) { return `error ${e}`; } };
const typeOfIndex = (i) => (i === undefined || i === null || i == -1) ? null
  : GameInfo.Constructibles.find((c) => c.$index == i)?.ConstructibleType ?? `${i}`;
const A = prev.before?.A, B = prev.before?.B;
const ages = Object.fromEntries([LIB, ACA, OBS, UNI].map((t) => [t, GameInfo.Constructibles.lookup(t)?.Age ?? null]));
const now = {
  turn: Game.turn, world, ages, capital: !!city,
  A: A ? { on: onPlot(A), science: science(A.index), workers: workersAt(A.index) } : null,
  B: B ? { on: onPlot(B), science: science(B.index), workers: workersAt(B.index) } : null,
};
caLive.log({ scenario: "overbuild_transition", phase: 2, now });
expect("the world is Exploration, slot 0 is human, phase 1's tiles are known", world === "AGE_EXPLORATION" && P.isHuman && !!A && (control || !!B),
  { world, before: prev.before ?? null });
if (!A || !city) return { ok: false, error: "no phase 1 data or no capital", checks, now };
expect("tile A still has the Library and the Academy; they now have an earlier age than the world",
  now.A.on.includes(LIB) && now.A.on.includes(ACA) && ages[LIB] === "AGE_ANTIQUITY" && ages[ACA] === "AGE_ANTIQUITY", { A: now.A, ages });
if (!control) expect("tile B still has the Observatory, whose age is the world's", now.B.on.includes(OBS) && ages[OBS] === "AGE_EXPLORATION", { B: now.B, ages });

// Measurements: tile A's science must drop (control: old buildings lose their adjacency), tile B's must not.
expect("control: tile A's science drops at the transition (the Library and Academy are now old)", now.A.science < A.science,
  { before: A.science, after: now.A.science, adjResources: A.adj, workersBefore: A.workers, workersAfter: now.A.workers });
if (!control) expect("test: tile B's science does not drop (the Observatory built in the Antiquity world stays current)", now.B.science >= B.science,
  { before: B.science, after: now.B.science, workersBefore: B.workers, workersAfter: now.B.workers });

// The University overbuilds tile A; nothing names the Observatory on tile B.
for (const n of unlockOf(UNI)) await caLive.grantNodeAndWait(n);
for (let i = 0; i < 8; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle();
const all = city.Yields?.calculateAllBuildingsPlacements?.()?.buildings ?? [];
const uniDef = GameInfo.Constructibles.lookup(UNI);
const uniAtA = (all.find((b) => b.constructibleType == uniDef.$hash)?.placements ?? []).find((p) => p.plotID == A.index);
const overA = typeOfIndex(uniAtA?.overbuiltConstructibleID);
const atB = B ? all.flatMap((b) => (b.placements ?? []).filter((p) => p.plotID == B.index)
  .map((p) => ({ type: GameInfo.Constructibles.lookup(b.constructibleType)?.ConstructibleType ?? `${b.constructibleType}`, overbuilt: typeOfIndex(p.overbuiltConstructibleID) }))) : [];
expect("test: the University's placement on tile A names the Library or the Academy to replace", [LIB, ACA].includes(overA),
  { unlocks: unlockOf(UNI), inPlacements: !!uniAtA, overbuilt: overA, buildings: all.length });
const buyA = canBuy(UNI, A);
let afterA = now.A.on;
if (buyA?.Success) {
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, purchaseArgs(UNI, A));
  await caLive.waitFor(() => onPlot(A).includes(UNI), 10000);
  afterA = onPlot(A);
}
expect("test: the University bought on tile A replaces the Library or the Academy",
  afterA.includes(UNI) && (!afterA.includes(LIB) || !afterA.includes(ACA)), { purchase: !!buyA?.Success, reasons: buyA?.FailureReasons ?? null, afterA });
if (!control) expect("test: no building's placement on tile B names the Observatory to replace", atB.length > 0 && !atB.some((p) => p.overbuilt === OBS),
  { placementsAtB: atB });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, now, overA, afterA, atB, control };
