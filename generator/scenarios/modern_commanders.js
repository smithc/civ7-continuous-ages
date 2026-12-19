// Scenario test of the Modern commanders in an earlier world (a player report of 2026-12-18: "the Squadron Commander and
// Carrier Commander unable to build", "Aerodrome Commander is same"; build: build_mod.py --install --checks; suite:
// ContinuousAgesLive.json, StartAge=AGE_EXPLORATION or the Antiquity default).
// base-standard defines the three commanders for every world; the Antiquity and Exploration data delete them
// (age-*/data/units.xml:4-6). The joined tree keeps their Modern unlocks (Flight, Mobilization) and the Airfield, whose
// MOD_AERODROME_SETUP_COMMANDER grants an Aerodrome Commander. Rule 2r defines the types again in those worlds
// (negative control: --disable-rule worlddelete, with CAExpect=blocked). The Modern world is the reference.
//   behind the gate: no Squadron or Carrier Commander
//   control: past the gate the Battleship (Mobilization, no trait) can be trained: the capital is on the coast
//   past the gate (the Breakthroughs, Flight and Mobilization granted, an Airfield bought): the Squadron and Carrier
//   Commanders can be trained, the Airfield gives an Aerodrome Commander, and an aircraft (Biplane) can be trained
// CAExpect=blocked: the last steps want the 0.10.0 result instead (no type, nothing trained, no Aerodrome Commander).
const me = GameContext.localPlayerID;
const P = Players.get(me);
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const blocked = `${param("CAExpect", "")}` === "blocked";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => {
  checks.push({ name, ok: !!ok, detail });
  caLive.log({ scenario: "modern_commanders", name, ok: !!ok, detail });
};
const SQ = "UNIT_SQUADRON_COMMANDER", CA = "UNIT_CARRIER_COMMANDER", AE = "UNIT_AERODROME_COMMANDER";
const AIRFIELD = "BUILDING_AIRFIELD", SHIP = "UNIT_BATTLESHIP", PLANE = "UNIT_BIPLANE";
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const unlockOf = (t) => GameInfo.ProgressionTreeNodeUnlocks.filter((u) => u.TargetType === t).map((u) => u.ProgressionTreeNodeType);
const data = {
  world,
  civ: GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType ?? null,
  types: Object.fromEntries([SQ, CA, AE].map((t) => [t, !!GameInfo.Units.lookup(t)])),
  unlocks: Object.fromEntries([SQ, CA, AE, AIRFIELD].map((t) => [t, unlockOf(t)])),
  airfieldUnit: GameInfo.Units.lookup(AE)?.ConstructibleType ?? null,
};
caLive.log({ scenario: "modern_commanders", data });
if (blocked) expect("the three commander types do not exist in this world (build without the fix)", !data.types[SQ] && !data.types[CA] && !data.types[AE], data);
else expect("the three commander types exist in this world", data.types[SQ] && data.types[CA] && data.types[AE], data);

const sq0 = caLive.canTrain(SQ), ca0 = caLive.canTrain(CA);
const spawnRefusal = (r) => (r.reasons ?? []).some((x) => /spawn/i.test(`${x}`));
// The gate shows only on the Carrier Commander. The Squadron Commander needs an Airfield to spawn, and Flight unlocks
// both, so its refusal here is "No suitable location to spawn this Unit." (20261218-190629-w1), not its unlock.
expect("behind the gate: the Carrier Commander is refused, and not for a spawn location", !ca0.ok && !ca0.queryOk && !spawnRefusal(ca0), { ca0 });
expect("behind the gate: no Squadron Commander (no gate proof: its Airfield needs the same tech)", !sq0.ok && !sq0.queryOk, { sq0 });

// The gates and techs. In the Antiquity world the Exploration Breakthrough comes first (each Breakthrough needs the one before).
const grants = {};
for (const n of ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_TECH_MO_FLIGHT", "NODE_TECH_MO_MOBILIZATION"]) {
  grants[n] = GameInfo.ProgressionTreeNodes.lookup(n) ? await caLive.grantNodeAndWait(n) : "no node";
}
expect("setup: the Modern Breakthrough, Flight and Mobilization granted",
  grants.NODE_TECH_CA_MODERN_BREAKTHROUGH === true && grants.NODE_TECH_MO_FLIGHT === true && grants.NODE_TECH_MO_MOBILIZATION === true, grants);
await settle();
const ship = { type: caLive.canTrain(SHIP).buildUnit ?? SHIP };
Object.assign(ship, caLive.canTrain(ship.type));
expect(`control: ${ship.type} can be trained (coastal capital, Mobilization)`, ship.ok, ship);
const sq1 = caLive.canTrain(SQ), ca1 = caLive.canTrain(CA);

// The Airfield, bought on a tile of the capital (the player's way; the purchase completes the building at once).
for (let i = 0; i < 10; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle(1500);
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital);
const city = Cities.get(cityId);
const onPlot = (loc) => (MapConstructibles.getConstructibles(loc.x, loc.y) ?? [])
  .map((c) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(c)?.type)?.ConstructibleType).filter(Boolean);
const def = GameInfo.Constructibles.lookup(AIRFIELD);
const buyArgs = (loc) => ({ ConstructibleType: def.$index, X: loc.x, Y: loc.y });
const plots = [city.location, ...(city.getPurchasedPlots() ?? []).map((idx) => GameplayMap.getLocationFromIndex(idx))];
const unitsOf = (type) => (P.Units.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u && GameInfo.Units.lookup(u.type)?.UnitType === type);
const aero0 = unitsOf(AE).length;
const buy = { tile: null, tried: 0, refused: null };
for (const loc of plots) {
  const r = Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, buyArgs(loc), false);
  buy.tried++;
  if (!r?.Success) { buy.refused ??= { at: loc, reasons: r?.FailureReasons ?? null, unlock: r?.NeededUnlock ?? null }; continue; }
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, buyArgs(loc));
  if (await caLive.waitFor(() => onPlot(loc).includes(AIRFIELD), 10000)) { buy.tile = { x: loc.x, y: loc.y }; break; }
}
expect("setup: an Airfield bought in the capital", !!buy.tile, buy);
// The grant runs when the building is done; give it the rest of the turn and one more turn.
let aero = await caLive.waitFor(() => unitsOf(AE).length > aero0 ? unitsOf(AE) : null, 8000);
const turnBefore = Game.turn;
if (!aero) { await caLive.endTurn(); aero = await caLive.waitFor(() => unitsOf(AE).length > aero0 ? unitsOf(AE) : null, 8000); }
const aeroInfo = { before: aero0, after: unitsOf(AE).length, turns: Game.turn - turnBefore,
  at: unitsOf(AE).map((u) => ({ x: u.location.x, y: u.location.y })) };
const sq2 = caLive.canTrain(SQ), ca2 = caLive.canTrain(CA), plane = caLive.canTrain(PLANE);
const detail = { sq1, ca1, sq2, ca2 };
if (blocked) {
  expect("past the gate: still no Squadron or Carrier Commander (build without the fix)", !sq2.ok && !sq2.queryOk && !ca2.ok && !ca2.queryOk, detail);
  expect("the Airfield gives no Aerodrome Commander (build without the fix)", aeroInfo.after === aeroInfo.before, aeroInfo);
} else {
  expect("past the gate: the Squadron Commander can be trained", sq2.ok && sq2.queryOk, detail);
  expect("past the gate: the Carrier Commander can be trained", ca2.ok && ca2.queryOk, detail);
  expect("the Airfield gives an Aerodrome Commander", aeroInfo.after === aeroInfo.before + 1, aeroInfo);
}
// Aircraft: recorded for the question "do aircraft have a base in an earlier world"; a check only with the fix.
if (!blocked) expect(`an aircraft (${PLANE}) can be trained with the Airfield`, plane.ok && plane.queryOk, plane);
else caLive.log({ scenario: "modern_commanders", plane });
return { ok: checks.every((c) => c.ok), data, buy, aeroInfo, plane, failed: checks.filter((c) => !c.ok), checks };
