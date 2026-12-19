// Makes the save CA_UPD0100_EX for update_0100.js (its entry in scenarios.json comes just before update_0100.js; a build
// with the rules of 0.10.0 for the Modern commanders: build_mod.py --install --checks --disable-rule worlddelete; suite ContinuousAgesLive.json
// --set Player0Civ=CIVILIZATION_TONGA --set StartAge=AGE_EXPLORATION; see docs/reference/scenarios.md). Slot 0 (Tonga, a
// coastal capital) has its Modern Breakthrough, Flight and Mobilization in the Exploration world and has bought an
// Airfield; the three commander types do not exist, so the Airfield gave no Aerodrome Commander, as in 0.10.0
// (modern_commanders.js with CAExpect=blocked). update_0100.js loads the save with the current build.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "make_save_0100", name, ok: !!ok, detail }); };
const SQ = "UNIT_SQUADRON_COMMANDER", CA = "UNIT_CARRIER_COMMANDER", AE = "UNIT_AERODROME_COMMANDER", AIRFIELD = "BUILDING_AIRFIELD";
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const types = Object.fromEntries([SQ, CA, AE].map((t) => [t, !!GameInfo.Units.lookup(t)]));
expect("setup: the Exploration world, and the three commander types do not exist (the rules of 0.10.0)",
  world === "AGE_EXPLORATION" && !types[SQ] && !types[CA] && !types[AE], { world, types });
const grants = {};
for (const n of ["NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_TECH_MO_FLIGHT", "NODE_TECH_MO_MOBILIZATION"]) grants[n] = await caLive.grantNodeAndWait(n);
expect("setup: the Modern Breakthrough, Flight and Mobilization granted", Object.values(grants).every((v) => v === true), grants);
for (let i = 0; i < 10; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle(1500);
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital);
const city = Cities.get(cityId);
const onPlot = (loc) => (MapConstructibles.getConstructibles(loc.x, loc.y) ?? [])
  .map((c) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(c)?.type)?.ConstructibleType).filter(Boolean);
const buyArgs = (loc) => ({ ConstructibleType: GameInfo.Constructibles.lookup(AIRFIELD).$index, X: loc.x, Y: loc.y });
const buy = { tile: null, tried: 0 };
for (const loc of [city.location, ...(city.getPurchasedPlots() ?? []).map((idx) => GameplayMap.getLocationFromIndex(idx))]) {
  buy.tried++;
  if (!Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, buyArgs(loc), false)?.Success) continue;
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, buyArgs(loc));
  if (await caLive.waitFor(() => onPlot(loc).includes(AIRFIELD), 10000)) { buy.tile = { x: loc.x, y: loc.y }; break; }
}
expect("setup: an Airfield bought in the capital", !!buy.tile, buy);
await caLive.endTurn();
await settle();
const units = (P.Units.getUnitIds() ?? []).map((id) => GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType).filter(Boolean);
expect("setup: no Aerodrome Commander after a turn (the 0.10.0 state)", !units.includes(AE), { units, turn: Game.turn });
const saved = Network.saveGame({ Location: SaveLocations.LOCAL_STORAGE, LocationCategories: SaveLocationCategories.NORMAL,
  Type: GameStateStorage.getGameConfigurationSaveType(), ContentType: SaveFileTypes.GAME_STATE, FileName: "CA_UPD0100_EX", Overwrite: true });
await settle(6000);
expect("the game saved (CA_UPD0100_EX)", saved !== false, { saved, turn: Game.turn, airfield: buy.tile });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks };
