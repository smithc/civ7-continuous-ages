// Scenario test of rules 2s and 2t in a game updated from 0.11.0 (build: build_mod.py --install --checks --age-points 60
// --fast-test 0.001; suite: ContinuousAgesLiveLoad.json --set SaveName=CA_UPD0110_AQ). The save comes from make_save_0110.js
// with the rules of 0.11.0: in the Antiquity world, Tonga completed the Modern Future Tech and the Modern Future
// Civic once each, researches both again, and an Aerodrome Commander holds two aircraft.
// Phase 1: the save loads, the world has its own Future nodes and not the Modern ones, slot 0 can research both, and the
// game plays on to the age end.
// Phase 2 (the next world): the age starts at its normal points, the completions from before the update are not applied
// again, and the aircraft are in their commander.
// The age is long (60 points): the game did not let a Future item's 10 points pass the last 10 of a 20-point age
// (20261227-131222-w2), so a short age would hide them.
// The save CA_UPD0110_EX (an Exploration world; 34 points: a shorter time for wars and random events) does the
// same into the Modern world, which has the Modern nodes: the case of a player who completed them in the Exploration Age with 0.11.0 and then updates.
// Negative control: the same save on a build with --disable-rule futurenode: the new age starts at least 10 points further.
// No suite parameter: a --set key of the load suite goes into its LoadGame test, which this scenario cannot read.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "update_0110", phase: 1, name, ok: !!ok, detail }); };
const typeOf = (u) => GameInfo.Units.lookup(u?.type)?.UnitType ?? null;
const mine = () => P.Units.getUnitIds().map((id) => Units.get(id)).filter(Boolean);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const m = Game.AgeProgressManager;
const points = () => m.getCurrentAgeProgressionPoints();
const left = () => m.getMaxAgeProgressionPoints() - points();
const attributes = () => Array.from(GameInfo.Attributes).reduce((n, a) => n + (P.Identity.getAvailableAttributePoints(a.AttributeType) ?? 0), 0);
const ae = mine().find((u) => typeOf(u) === "UNIT_AERODROME_COMMANDER") ?? null;
const held = () => (ae ? Armies.get(Units.get(ae.id)?.armyId)?.unitCount ?? 0 : 0);
expect("control: the save loaded (an earlier world, turn > 1, an Aerodrome Commander with two aircraft)", world !== "AGE_MODERN" && Game.turn > 1 && held() === 2,
  { world, turn: Game.turn, held: held(), points: points(), attributes: attributes() });
const future = Array.from(GameInfo.ProgressionTreeNodes).filter((n) => n.Repeatable && ["TREE_TECHS_AQ", "TREE_CIVICS_AQ_MAIN"].includes(n.ProgressionTree));
const names = future.map((n) => n.ProgressionTreeNodeType).sort();
const airClasses = Array.from(GameInfo.Unit_TransitionShadows).filter((r) => r.Domain === "DOMAIN_AIR").length;
expect("rules 2s and 2t loaded: the world has two Future nodes of its own, and aircraft have shadow classes",
  names.length === 2 && names.every((n) => n.includes("_CA_FUTURE_")) && airClasses === 3, { names, airClasses });
const runs = {};
for (const n of future) {
  const op = n.ProgressionTree === "TREE_TECHS_AQ" ? PlayerOperationTypes.SET_TECH_TREE_NODE : PlayerOperationTypes.SET_CULTURE_TREE_NODE;
  const args = { ProgressionTreeNodeType: n.$hash };
  const can = Game.PlayerOperations.canStart(me, op, args, false);
  if (can?.Success) Game.PlayerOperations.sendRequest(me, op, args);
  await settle();
  const count = () => Game.ProgressionTrees.getNode(me, n.$hash)?.repeatedDepth ?? 0;
  const was = { count: count(), points: points(), turn: Game.turn };
  for (let i = 0; i < 5 && count() <= was.count; i++) await caLive.endTurn();
  runs[n.ProgressionTreeNodeType] = { can: !!can?.Success, reasons: can?.FailureReasons ?? null, times: count() - was.count, extra: points() - was.points - (Game.turn - was.turn) };
}
expect("test: slot 0 can research both nodes after the update, and they give no age progress", Object.values(runs).length === 2
  && Object.values(runs).every((r) => r.can && r.times >= 1 && r.extra === 0), runs);
// New tanks at intervals: an AI conquered the lone capital on turns 48 and 56 (20261227-141201-w3, 141203-w5).
const capital = () => P.Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital)?.location;
for (let i = 0; i < 70 && left() > 0 && capital(); i++) {
  if (i % 8 === 0) for (let k = 0; k < 2; k++) { try { await caLive.createUnitAndWait("UNIT_TANK", capital().x, capital().y); } catch (e) { /* no free plot */ } }
  // A random event or a pillage can damage the Airfield. The base game then puts its aircraft out, and removes them at the
  // end of the turn when no other commander has room (20261227-145739-w3). So a damaged Airfield is repaired (bought, as
  // the production screen does), and two new aircraft go in near the age end, as in make_save_0110.js.
  const spot = ae ? Units.get(ae.id)?.location : null;
  const damaged = () => spot && (MapConstructibles.getConstructibles(spot.x, spot.y) ?? []).map((id) => Constructibles.getByComponentID(id))
    .some((c) => c?.damaged && GameInfo.Constructibles.lookup(c.type)?.ConstructibleType === "BUILDING_AIRFIELD");
  if (damaged()) {
    const args = { ConstructibleType: GameInfo.Constructibles.lookup("BUILDING_AIRFIELD").$index, X: spot.x, Y: spot.y }, cityId = P.Cities.getCityIds()[0];
    const can = Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, args, false);
    if (can?.Success) Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, args);
    await caLive.waitFor(() => !damaged(), 5000);
    caLive.log({ scenario: "update_0110", phase: 1, repair: !damaged(), can: !!can?.Success, why: can?.FailureReasons ?? null, turn: Game.turn, held: held() });
  }
  for (const t of left() <= 2 && ae && held() < 2 ? ["UNIT_BIPLANE", "UNIT_BOMBER"].slice(held()) : []) {
    const at = Units.get(ae.id)?.location, n = held();
    const u = at ? await caLive.createUnitAndWait(t, at.x, at.y) : null;
    if (u) Game.UnitOperations.sendRequest(u.id, "UNITOPERATION_REBASE", { X: at.x, Y: at.y });
    await caLive.waitFor(() => held() > n, 8000);
    caLive.log({ scenario: "update_0110", phase: 1, restock: t, turn: Game.turn, held: held() });
  }
  try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ }
}
if (!capital()) { expect("setup: slot 0 still has its capital at the age end", false, { turn: Game.turn, points: points() }); return { ok: false, checks }; }
const before = { world, turn: Game.turn, attributes: attributes(), at: ae ? { x: Units.get(ae.id)?.location.x, y: Units.get(ae.id)?.location.y } : null, held: held() };
expect("the game played on to the age end", left() <= 0 && before.held === 2, before);
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const b = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "update_0110", phase: 2, name, ok: !!ok, detail }); };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const m = Game.AgeProgressManager;
const points = m.getCurrentAgeProgressionPoints();
const attributes = Array.from(GameInfo.Attributes).reduce((n, a) => n + (Players.get(me).Identity.getAvailableAttributePoints(a.AttributeType) ?? 0), 0);
expect("the world is the next age and slot 0 is human", world === { AGE_ANTIQUITY: "AGE_EXPLORATION", AGE_EXPLORATION: "AGE_MODERN" }[b.world] && Players.get(me).isHuman, { world, from: b.world, turn: Game.turn });
const counts = Array.from(GameInfo.ProgressionTreeNodes).filter((n) => n.Repeatable && ["TREE_TECHS_AQ", "TREE_CIVICS_AQ_MAIN"].includes(n.ProgressionTree))
  .map((n) => [n.ProgressionTreeNodeType, Game.ProgressionTrees.getNode(me, n.$hash)?.repeatedDepth ?? 0]);
const vps = ["VICTORY_SCIENCE_MODERN", "VICTORY_CULTURE_MODERN"].flatMap((v) => (Players.get(me).Victories?.getScoringForVictoryType(GameInfo.Victories.lookup(v)?.$hash) ?? [])
  .map((e) => [`${e.name}`, e.points, GameInfo.Ages.lookup(e.age)?.AgeType ?? e.age])).filter((e) => /future/i.test(e[0]));
expect("test: no completion from before the update is applied again (no Future node of this world has a count)",
  counts.length === 2 && counts.every(([, n]) => n === 0), { counts, vps });
expect("test: the new age starts at its normal points", Math.abs(points - Game.turn) <= 1, { points, max: m.getMaxAgeProgressionPoints(), turn: Game.turn });
// A story quest of the base game can give 1 point on this turn (ATTRIBUTE_QUEST_1017A at the Modern load, 20261227-130717-w2).
// The save has two completions from before the update, so points given again would be more.
expect("test: no attribute point is given again (at most one, from a story quest)", attributes <= b.attributes + 1, { before: b.attributes, now: attributes });
const units = Players.get(me).Units.getUnitIds().map((id) => Units.get(id)).filter(Boolean);
const ae = units.find((u) => GameInfo.Units.lookup(u.type)?.UnitType === "UNIT_AERODROME_COMMANDER" && u.location.x === b.at?.x && u.location.y === b.at?.y);
const held = ae ? Armies.get(ae.armyId)?.unitCount ?? 0 : 0;
expect("test: the Aerodrome Commander still holds its two aircraft", held === 2, { at: b.at, held });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks };
