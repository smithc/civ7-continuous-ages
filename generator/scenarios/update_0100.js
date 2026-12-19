// Scenario test of rule 2r in a game updated from 0.10.0 (build: build_mod.py --install --checks; suite:
// ContinuousAgesLiveLoad.json --set SaveName=CA_UPD0100_EX). The save comes from make_save_0100.js with the rules of
// 0.10.0: slot 0 (Tonga) got its Modern Breakthrough, Flight and Mobilization in the Exploration world BEFORE the update
// and bought an Airfield, which gave no Aerodrome Commander (the type did not exist). Nothing is granted after the load.
//   controls: the save loaded (the Exploration world, Tonga, the nodes from before the update, the Airfield)
//   rule loaded: the three commander types exist in this world
//   test: the Squadron and Carrier Commanders can be trained
//   known case: the Airfield from before the update gets no Aerodrome Commander, also after a turn (its grant runs
//   once, when the building is done; it ran when the type did not exist; 20261218-191625-w1). A repair would flip this
//   check. A new Airfield after the update gives its commander (modern_commanders.js).
// No suite parameter: a --set key of the load suite goes into its LoadGame test, which this scenario cannot read.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "update_0100", name, ok: !!ok, detail }); };
const SQ = "UNIT_SQUADRON_COMMANDER", CA = "UNIT_CARRIER_COMMANDER", AE = "UNIT_AERODROME_COMMANDER", AIRFIELD = "BUILDING_AIRFIELD";
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType ?? null;
const nodes = Object.fromEntries(["NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_TECH_MO_FLIGHT", "NODE_TECH_MO_MOBILIZATION"].map((n) => [n, caLive.hasNode(n)]));
expect("control: the save loaded (the Exploration world, Tonga, turn > 1)", world === "AGE_EXPLORATION" && civ === "CIVILIZATION_TONGA" && Game.turn > 1,
  { world, civ, turn: Game.turn });
expect("control: slot 0 has the Modern Breakthrough, Flight and Mobilization from before the update", Object.values(nodes).every(Boolean), nodes);
const city = P.Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital);
const airfields = [city.location, ...(city.getPurchasedPlots() ?? []).map((idx) => GameplayMap.getLocationFromIndex(idx))]
  .filter((l) => (MapConstructibles.getConstructibles(l.x, l.y) ?? []).some((c) =>
    GameInfo.Constructibles.lookup(Constructibles.getByComponentID(c)?.type)?.ConstructibleType === AIRFIELD)).map((l) => ({ x: l.x, y: l.y }));
expect("control: the Airfield from before the update is there", airfields.length === 1, { airfields });
const types = Object.fromEntries([SQ, CA, AE].map((t) => [t, !!GameInfo.Units.lookup(t)]));
expect("rule 2r loaded: the three commander types exist in this world", types[SQ] && types[CA] && types[AE], types);
const sq = caLive.canTrain(SQ), ca = caLive.canTrain(CA);
expect("test: the Squadron Commander can be trained", sq.ok && sq.queryOk, sq);
expect("test: the Carrier Commander can be trained", ca.ok && ca.queryOk, ca);
const aero = () => (P.Units.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u && GameInfo.Units.lookup(u.type)?.UnitType === AE)
  .map((u) => ({ x: u.location.x, y: u.location.y }));
const atLoad = aero();
await caLive.endTurn();
await settle(3000);
const afterTurn = aero();
const info = { atLoad, afterTurn, turn: Game.turn, airfields };
expect("known case: the Airfield from before the update has no Aerodrome Commander, also after a turn", afterTurn.length === 0, info);
return { ok: checks.every((c) => c.ok), info, failed: checks.filter((c) => !c.ok), checks };
