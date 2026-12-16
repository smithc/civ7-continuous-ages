// Scenario test of rule 2q in a game updated from 0.9.0 (build: build_mod.py --install --checks; suite:
// ContinuousAgesLiveLoad.json --set SaveName=CA_UPD090_AQ). The save comes from make_save_090.js with the rules of 0.9.0:
// slot 0 (Tonga) got its Exploration Breakthrough and Astronomy in the Antiquity world BEFORE the update, and the Fleet
// Commander was locked. Nothing is granted after the load.
//   controls: the save loaded (the Antiquity world, slot 0 still has the Breakthrough and Astronomy, Tonga)
//   rule loaded: the Fleet Commander row has no trait in this world
//   test: the Fleet Commander can be trained in the capital, and its build order enters the capital's queue
// Not a purchase: in this save the game refuses to buy any ship in the capital, also Tonga's Kalia, with "No suitable
// location to spawn this Unit." (20261215-174052-w1; both coast plots next to the city were free and slot 0's).
// The negative control: the same save on a build without rule 2q (--disable-rule traitlock) fails (20261215-172428-w1),
// and make_save_090.js checks that the save's state refused the Fleet Commander.
const me = GameContext.localPlayerID;
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", ASTRONOMY = "NODE_TECH_EX_ASTRONOMY", FC = "UNIT_FLEET_COMMANDER";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "update_090", name, ok, detail }); };
const P = Players.get(me);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType ?? null;
const nodes = { gate: caLive.hasNode(GATE), astronomy: caLive.hasNode(ASTRONOMY) };
expect("control: the save loaded (the Antiquity world, Tonga, turn > 1)", world === "AGE_ANTIQUITY" && civ === "CIVILIZATION_TONGA" && Game.turn > 1,
  { world, civ, turn: Game.turn });
expect("control: slot 0 has the Exploration Breakthrough and Astronomy from before the update", nodes.gate && nodes.astronomy, nodes);
const trait = GameInfo.Units.lookup(FC)?.TraitType ?? null;
expect("rule 2q loaded: the Fleet Commander has no trait in this world", trait == null, { trait });
const fc = caLive.canTrain(FC);
expect("test: the Fleet Commander can be trained", fc.ok && fc.queryOk, fc);
// The build order (what a player does in the production list) enters the capital's queue. Control first: the civ's own
// Antiquity warship (Tonga's Kalia), the same way. Each order replaces the queue (Exclusive).
const city = P.Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital);
const queue = () => { try { return (city?.BuildQueue?.getQueue() ?? []).map((e) => GameInfo.Units.lookup(e.unitType)?.UnitType ?? null); } catch (e) { return []; } };
async function order(type) {
  const args = { UnitType: GameInfo.Units.lookup(type).$hash, InsertMode: CityOperationsParametersValues.Exclusive };
  const can = city ? Game.CityOperations.canStart(city.id, CityOperationTypes.BUILD, args, false) : null;
  if (can?.Success) Game.CityOperations.sendRequest(city.id, CityOperationTypes.BUILD, args);
  const queued = can?.Success ? await caLive.waitFor(() => queue().includes(type)) : false;
  let turns = null;
  try { turns = city?.BuildQueue?.getTurnsLeft(GameInfo.Units.lookup(type).UnitType) ?? null; } catch (e) { /* information only */ }
  return { type, canOrder: !!can?.Success, reasons: can?.FailureReasons ?? [], queued: !!queued, queue: queue(), turns };
}
const shipRow = GameInfo.ProgressionTreeNodeUnlocks.find((u) => {
  const d = GameInfo.Units.lookup(u.TargetType);
  return u.TargetKind === "KIND_UNIT" && /^NODE_TECH_AQ_/.test(u.ProgressionTreeNodeType) && d && d.CanTrain && !d.TraitType
    && d.Domain === "DOMAIN_SEA" && d.CoreClass === "CORE_CLASS_MILITARY";
});
const shipType = shipRow ? (caLive.canTrain(shipRow.TargetType).buildUnit ?? shipRow.TargetType) : null;
const ship = shipType ? await order(shipType) : { type: null };
expect("control: the civ's Antiquity warship enters the capital's build queue", !!ship.queued, ship);
await settle();
const fcOrder = await order(FC);
expect("test: the Fleet Commander enters the capital's build queue", fcOrder.queued, fcOrder);
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks };
