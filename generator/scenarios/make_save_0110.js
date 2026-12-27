// Makes the save CA_UPD0110_AQ for update_0110.js (its entry in scenarios.json comes just before update_0110.js; a build
// with the rules of 0.11.0 for Future nodes and aircraft: build_mod.py --install --checks --disable-rule futurenode
// --disable-rule aircraft --age-points 60 --fast-test 0.001; suite ContinuousAgesLive.json --set Player0Civ=CIVILIZATION_TONGA).
// Slot 0 (Tonga) in the Antiquity world: the Modern Future Tech and the Modern Future Civic are completed once each, both
// are chosen again (in progress), and an Aerodrome Commander holds two aircraft.
// With StartAge=AGE_EXPLORATION the same steps make the save CA_UPD0110_EX.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "make_save_0110", name, ok: !!ok, detail }); };
const TECH = "NODE_TECH_MO_FUTURE_TECH", CIVIC = "NODE_CIVIC_MO_MAIN_FUTURE_CIVIC";
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
Visibility.revealAllPlots(me);
await settle();
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const airClasses = Array.from(GameInfo.Unit_TransitionShadows).filter((r) => r.Domain === "DOMAIN_AIR").length;
const SAVE = world === "AGE_EXPLORATION" ? "CA_UPD0110_EX" : "CA_UPD0110_AQ";
expect("setup: an earlier world with the rules of 0.11.0 (the Modern Future nodes; no shadow class for aircraft)",
  world !== "AGE_MODERN" &&!!GameInfo.ProgressionTreeNodes.lookup(TECH) && !!GameInfo.ProgressionTreeNodes.lookup(CIVIC) && airClasses === 0, { world, airClasses });
const grants = {};
for (const n of ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_CIVIC_CA_EXPLORATION_BREAKTHROUGH", "NODE_CIVIC_CA_MODERN_BREAKTHROUGH",
  "NODE_TECH_MO_FLIGHT", ...Array.from(GameInfo.ProgressionTreePrereqs).filter((p) => p.Node === TECH || p.Node === CIVIC).map((p) => p.PrereqNode)]) grants[n] = await caLive.grantNodeAndWait(n);
expect("setup: the Breakthroughs, Flight and the prerequisites of both nodes are granted", Object.values(grants).every(Boolean), grants);
const count = (t) => Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(t).$hash)?.repeatedDepth ?? 0;
const research = (t, op) => {
  const args = { ProgressionTreeNodeType: GameInfo.ProgressionTreeNodes.lookup(t).$hash };
  const can = Game.PlayerOperations.canStart(me, op, args, false);
  if (can?.Success) Game.PlayerOperations.sendRequest(me, op, args);
  return !!can?.Success;
};
// Aircraft first: buildings and units bought before the turns below.
for (let i = 0; i < 20; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle();
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital), home = Cities.get(cityId).location;
const tanks = [];  // defenders: a lone capital can fall before the age end
for (let i = 0; i < 4; i++) tanks.push(!!(await caLive.createUnitAndWait("UNIT_TANK", home.x, home.y)));
expect("setup: tanks defend the capital", tanks.every(Boolean), { tanks });
const field = GameInfo.Constructibles.lookup("BUILDING_AIRFIELD");
const typeOf = (u) => GameInfo.Units.lookup(u?.type)?.UnitType ?? null;
const mine = () => P.Units.getUnitIds().map((id) => Units.get(id)).filter(Boolean);
const aerodrome = () => mine().find((u) => typeOf(u) === "UNIT_AERODROME_COMMANDER") ?? null;
for (const i of Cities.get(cityId).getPurchasedPlots() ?? []) {
  const p = GameplayMap.getLocationFromIndex(i);
  const args = { ConstructibleType: field.$index, X: p.x, Y: p.y };
  if ((p.x === home.x && p.y === home.y) || !Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, args, false)?.Success) continue;
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, args);
  if (await caLive.waitFor(() => aerodrome() != null, 10000)) break;
}
const ae = aerodrome();
const inArmy = () => (ae ? Armies.get(Units.get(ae.id).armyId)?.unitCount ?? 0 : 0);
for (const t of ae ? ["UNIT_BIPLANE", "UNIT_BOMBER"] : []) {
  const n = inArmy(), at = Units.get(ae.id).location, u = await caLive.createUnitAndWait(t, at.x, at.y);
  if (u) Game.UnitOperations.sendRequest(u.id, "UNITOPERATION_REBASE", { X: at.x, Y: at.y });
  await caLive.waitFor(() => inArmy() > n, 8000);
}
expect("setup: an Aerodrome Commander holds two aircraft", inArmy() === 2, { at: ae?.location ?? null, inArmy: inArmy() });
// One completion of each: given again they would be 20 age progress and 2 attribute points, more than the one point that a
// story quest can give at a load. (A second completion of the tech costs too much: not done in 20 turns, 20261227-135912-w2.)
const WANT = [[TECH, PlayerOperationTypes.SET_TECH_TREE_NODE, 1], [CIVIC, PlayerOperationTypes.SET_CULTURE_TREE_NODE, 1]];
const started = [];
for (let i = 0; i < 20 && WANT.some(([t, , n]) => count(t) < n); i++) {
  // The game does not go on with a completed item: the player chooses it again.
  for (const [t, op, n] of WANT) if (count(t) < n && Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(t).$hash)?.state !== ProgressionTreeNodeState.NODE_STATE_IN_PROGRESS) started.push(research(t, op));
  await settle(1000);
  await caLive.endTurn();
}
const again = research(TECH, PlayerOperationTypes.SET_TECH_TREE_NODE);
const civic = research(CIVIC, PlayerOperationTypes.SET_CULTURE_TREE_NODE);
await settle();
const m = Game.AgeProgressManager;
const state = { turn: Game.turn, points: m.getCurrentAgeProgressionPoints(), techs: count(TECH), civics: count(CIVIC),
  activeTech: P.Techs?.getResearching?.()?.type ?? null, progress: Game.ProgressionTrees.getNode(me, GameInfo.ProgressionTreeNodes.lookup(TECH).$hash)?.progress ?? null };
expect("setup: Future Tech and Future Civic completed once each, both chosen again; 8 points or more left in the age", again && civic && state.techs === 1 && state.civics === 1
  && m.getMaxAgeProgressionPoints() - state.points >= 8, { started, again, civic, state, max: m.getMaxAgeProgressionPoints() });
const saved = Network.saveGame({ Location: SaveLocations.LOCAL_STORAGE, LocationCategories: SaveLocationCategories.NORMAL,
  Type: GameStateStorage.getGameConfigurationSaveType(), ContentType: SaveFileTypes.GAME_STATE, FileName: SAVE, Overwrite: true });
await settle(6000);
expect(`the game saved (${SAVE})`, saved !== false, { saved, turn: Game.turn });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, state };
