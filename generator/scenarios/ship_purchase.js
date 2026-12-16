// Scenario test: slot 0 buys its Antiquity warship with gold in its capital (suite ContinuousAgesLive.json --set
// Player0Civ=CIVILIZATION_TONGA; a mod build, or --control for the base game). Why: in update_090.js the game refused to
// buy any ship in the capital of the test save, also Tonga's Kalia, with "No suitable location to spawn this Unit."
// (20261215-174052-w1), while a build order was accepted. This compares the same purchase on the mod and the base game.
//   control: the capital can train the warship (a coastal capital)
//   test: a purchase makes the warship; on the turn the city is founded and after 3 more turns
// CAExpect=refused: the purchase is expected to be refused (the form for a build where the refusal is the known state).
const me = GameContext.localPlayerID;
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const refused = `${param("CAExpect", "")}` === "refused";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "ship_purchase", name, ok, detail }); };
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
const P = Players.get(me);
const city = () => P.Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital);
const shipRow = GameInfo.ProgressionTreeNodeUnlocks.find((u) => {
  const d = GameInfo.Units.lookup(u.TargetType);
  return u.TargetKind === "KIND_UNIT" && /^NODE_TECH_AQ_/.test(u.ProgressionTreeNodeType) && d && d.CanTrain && !d.TraitType
    && d.Domain === "DOMAIN_SEA" && d.CoreClass === "CORE_CLASS_MILITARY";
});
if (!shipRow) return { ok: false, error: "no Antiquity warship found", checks };
expect(`setup: ${shipRow.ProgressionTreeNodeType} granted`, await caLive.grantNodeAndWait(shipRow.ProgressionTreeNodeType));
await settle();
const shipType = caLive.canTrain(shipRow.TargetType).buildUnit ?? shipRow.TargetType;
const train = caLive.canTrain(shipType);
const dirs = Object.entries(DirectionTypes).filter(([k]) => k !== "NO_DIRECTION").map(([, v]) => v);
const water = () => dirs.map((d) => GameplayMap.getAdjacentPlotLocation(city().location, d)).filter((q) => q && GameplayMap.isWater(q.x, q.y))
  .map((q) => ({ x: q.x, y: q.y, terrain: GameInfo.Terrains.lookup(GameplayMap.getTerrainType(q.x, q.y))?.TerrainType,
                 owner: GameplayMap.getOwner(q.x, q.y), units: MapUnits.getUnits(q.x, q.y)?.length ?? 0 }));
expect(`control: the capital can train ${shipType} (a coastal capital)`, train.ok, { train, water: water() });
for (let i = 0; i < 4; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle();
const count = () => P.Units.getUnitIds().map((id) => Units.get(id)).filter((u) => GameInfo.Units.lookup(u?.type)?.UnitType === shipType).length;
async function buy(when) {
  const before = count();
  const args = { UnitType: GameInfo.Units.lookup(shipType).$hash };
  const can = Game.CityCommands.canStart(city().id, CityCommandTypes.PURCHASE, args, false);
  if (can?.Success) Game.CityCommands.sendRequest(city().id, CityCommandTypes.PURCHASE, args);
  const made = can?.Success ? await caLive.waitFor(() => count() > before) : false;
  const r = { when, turn: Game.turn, canBuy: !!can?.Success, reasons: can?.FailureReasons ?? [], before, after: count(), made: !!made,
              gold: P.Treasury.goldBalance, water: water() };
  if (refused) expect(`${when}: the purchase of ${shipType} is refused`, !r.canBuy, r);
  else expect(`test (${when}): a purchase makes ${shipType}`, r.made, r);
}
await buy("first turn with a city");
for (let i = 0; i < 3; i++) await caLive.endTurn();
await buy("3 turns later");
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks };
