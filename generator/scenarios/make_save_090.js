// Makes the save CA_UPD090_AQ for update_090.js (manual: run it with a build that has the rules of 0.9.0 for the Fleet
// Commander, that is build_mod.py --install --checks --disable-rule traitlock, or the v0.9.0 test build; suite
// ContinuousAgesLive.json --set Player0Civ=CIVILIZATION_TONGA; see docs/reference/scenarios.md). Slot 0 (Tonga, a coastal
// capital) has its Exploration Breakthrough and Astronomy in the Antiquity world, and the Fleet Commander stays locked by
// the trait of the Antiquity data, as in 0.9.0 (20261215-101623-w1). update_090.js loads the save with the current build.
const me = GameContext.localPlayerID;
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", ASTRONOMY = "NODE_TECH_EX_ASTRONOMY", FC = "UNIT_FLEET_COMMANDER";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "make_save_090", name, ok, detail }); };
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const trait = GameInfo.Units.lookup(FC)?.TraitType ?? null;
expect("setup: the Antiquity world, and the Fleet Commander has the trait lock (the rules of 0.9.0)",
  world === "AGE_ANTIQUITY" && trait === "TRAIT_UNLOCK_FLEET_COMMANDER", { world, trait });
// The control of fleet_commander.js: an Antiquity warship can be trained (a coastal capital).
const shipRow = GameInfo.ProgressionTreeNodeUnlocks.find((u) => {
  const d = GameInfo.Units.lookup(u.TargetType);
  return u.TargetKind === "KIND_UNIT" && /^NODE_TECH_AQ_/.test(u.ProgressionTreeNodeType) && d && d.CanTrain && !d.TraitType
    && d.Domain === "DOMAIN_SEA" && d.CoreClass === "CORE_CLASS_MILITARY";
});
const shipNode = shipRow ? await caLive.grantNodeAndWait(shipRow.ProgressionTreeNodeType) : false;
await settle();
const shipType = shipRow ? (caLive.canTrain(shipRow.TargetType).buildUnit ?? shipRow.TargetType) : null;
const ship = shipType ? caLive.canTrain(shipType) : null;
expect("setup: an Antiquity warship can be trained (a coastal capital)", !!shipNode && !!ship?.ok, { node: shipRow?.ProgressionTreeNodeType, shipType, ship });
expect("setup: the Exploration Breakthrough granted", await caLive.grantNodeAndWait(GATE));
expect("setup: Astronomy granted", await caLive.grantNodeAndWait(ASTRONOMY));
await settle();
const fc = caLive.canTrain(FC);
expect("setup: the Fleet Commander cannot be trained (the 0.9.0 state)", !fc.ok && !fc.queryOk, fc);
const saved = Network.saveGame({ Location: SaveLocations.LOCAL_STORAGE, LocationCategories: SaveLocationCategories.NORMAL,
  Type: GameStateStorage.getGameConfigurationSaveType(), ContentType: SaveFileTypes.GAME_STATE, FileName: "CA_UPD090_AQ", Overwrite: true });
await settle(6000);
expect("the game saved (CA_UPD090_AQ)", saved !== false, { saved, turn: Game.turn });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks };
