// Scenario test of rule 2t: aircraft stay with their commander across a world transition (a player report of 2026-12-23:
// "aircraft go back to the Capital"). Build: build_mod.py --install --checks --age-points 5 --fast-test 0.01; suite:
// ContinuousAgesLive.json with Player0Civ=CIVILIZATION_TONGA (a coastal start), Antiquity world or StartAge=AGE_EXPLORATION.
// The base game has aircraft only in its last age, so its shadow tables have no air class: up to 0.11.0 the game took the
// aircraft out of their commanders at the load, put them in the capital, and left no shadow for the repack.
// Phase 1: slot 0 (Breakthroughs, Flight and Mobilization by debug grants) buys an Airfield, which gives an Aerodrome
// Commander; a Squadron Commander sets its base on a plot of its own; a Carrier Commander is on the coast. Each gets
// aircraft with the game's own rebase operation. CAStack=1: an empty Squadron Commander stays on the Airfield's plot with a
// full Aerodrome Commander (the game lets no Squadron Commander set its base there, so two loaded ones cannot share it:
// 20261227-124811-w4). Slot 0 then only ends its turns; the game makes the transition. The age is short (5 points): on
// turn 7 of the Exploration game the Airfield is damaged, and the base game moves its aircraft to the Carrier Commander
// (20261227-125118-w1).
// Phase 2 (the next world): each commander is on its plot and holds the aircraft types as before (a civ change can make a
// Biplane the new civ's own type), no aircraft is outside a commander, and slot 0 has as many aircraft as before. The
// Squadron Commander gets its aircraft on slot 0's first turn, on a plot next to its old one (caSquadronRebase).
// Negative control: --disable-rule aircraft with CAExpect=capital (the 0.11.0 behavior: every aircraft on the capital's
// plot, the commanders empty); without CAExpect phase 2 fails there.
// CASquadron: the Aerodrome Commander is full and there is no Carrier Commander, so no other commander has room for the
// squadron's two aircraft. Slot 0 ends three turns after the load.
// CASquadron=1 with the build --disable-rule squadronbase: what an AI has (no order from the UI). Known limit: the two are
// on the commander's plot, and the game removes them at the end of the turn (20261227-135912-w1; the same in the capital,
// 140836-w1); the full commander keeps its four.
// CASquadron=2 with --disable-rule squadronplot: the plots next to the commander count as not free. It sets its base farther
// away, takes its two aircraft, and none is lost.
const me = GameContext.localPlayerID;
const P = Players.get(me);
const param = (k) => { try { return Automation.getParameter("CurrentTest", k) ?? null; } catch (e) { return null; } };
const stack = Number(param("CAStack") ?? 0) === 1;
const alone = Number(param("CASquadron") ?? 0);
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "aircraft_transition", phase: 1, name, ok: !!ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
Visibility.revealAllPlots(me);
await settle();
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const typeOf = (u) => GameInfo.Units.lookup(u?.type)?.UnitType ?? null;
const mine = () => P.Units.getUnitIds().map((id) => Units.get(id)).filter(Boolean);
const isAir = (u) => !u.isCommanderUnit && GameInfo.Units.lookup(u.type)?.Domain === "DOMAIN_AIR";
const held = (c) => (Armies.get(c.armyId)?.getUnitIds?.() ?? []).map((id) => typeOf(Units.get(id))).filter((t) => t !== typeOf(c)).sort();
const granted = {};
for (const n of ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_TECH_MO_FLIGHT", "NODE_TECH_MO_MOBILIZATION"])
  granted[n] = await caLive.grantNodeAndWait(n);
expect("setup: the Breakthroughs, Flight and Mobilization are granted", Object.values(granted).every(Boolean), { world, granted });
for (let i = 0; i < 20; i++) P.Treasury.changeGoldBalance(1000, -1);
await settle();
// The Airfield (its Aerodrome Commander comes with it).
const cityId = P.Cities.getCityIds().find((id) => Cities.get(id)?.isCapital), home = Cities.get(cityId).location;
const field = GameInfo.Constructibles.lookup("BUILDING_AIRFIELD");
const aerodrome = () => mine().find((u) => typeOf(u) === "UNIT_AERODROME_COMMANDER") ?? null;
for (const i of Cities.get(cityId).getPurchasedPlots() ?? []) {
  const p = GameplayMap.getLocationFromIndex(i);
  const args = { ConstructibleType: field.$index, X: p.x, Y: p.y };
  if ((p.x === home.x && p.y === home.y) || !Game.CityCommands.canStart(cityId, CityCommandTypes.PURCHASE, args, false)?.Success) continue;
  Game.CityCommands.sendRequest(cityId, CityCommandTypes.PURCHASE, args);
  if (await caLive.waitFor(() => aerodrome() != null, 10000)) break;
}
const ae = aerodrome();
const COAST = GameInfo.Terrains.lookup("TERRAIN_COAST").$index;
let sea = null;
for (let r = 1; r < 10 && !sea; r++) for (const i of GameplayMap.getPlotIndicesInRadius(home.x, home.y, r)) {
  const p = GameplayMap.getLocationFromIndex(i);
  if (GameplayMap.getTerrainType(p.x, p.y) === COAST && !(MapUnits.getUnits(p.x, p.y)?.length)) { sea = p; break; }
}
const ca = sea && !alone ? await caLive.createUnitAndWait("UNIT_CARRIER_COMMANDER", sea.x, sea.y) : null;
const sq = ae ? await caLive.createUnitAndWait("UNIT_SQUADRON_COMMANDER", ae.location.x, ae.location.y) : null;
const tanks = [];
for (const p of ae ? [home, home, ae.location, ae.location, ae.location] : []) { const u = await caLive.createUnitAndWait("UNIT_TANK", p.x, p.y); tanks.push(u ? `${u.location.x},${u.location.y}` : null); }
expect("setup: tanks defend the capital and the Airfield", tanks.length === 5 && tanks.every(Boolean), { tanks });
if (sq && !stack) {
  const can = Game.UnitOperations.canStart(sq.id, "UNITOPERATION_ESTABLISH_BASE", {}, false);
  const to = (can?.Plots ?? []).map((i) => GameplayMap.getLocationFromIndex(i)).find((p) => GameplayMap.getPlotDistance(p.x, p.y, ae.location.x, ae.location.y) >= 2
    && GameplayMap.getPlotDistance(p.x, p.y, home.x, home.y) >= 2 && !(MapUnits.getUnits(p.x, p.y)?.length));
  if (to) Game.UnitOperations.sendRequest(sq.id, "UNITOPERATION_ESTABLISH_BASE", { X: to.x, Y: to.y });
  await caLive.waitFor(() => to && Units.get(sq.id)?.location.x === to.x && Units.get(sq.id)?.location.y === to.y, 10000);
}
const at = (u) => { const v = u ? Units.get(u.id) : null; return v ? { x: v.location.x, y: v.location.y } : null; };
const cmds = alone ? [ae, sq] : [ae, sq, ca];
expect(`setup: ${alone ? "an Aerodrome and a Squadron Commander" : "an Aerodrome, a Squadron and a Carrier Commander"}, none on the capital's plot`, cmds.every((u) => at(u) && !(at(u).x === home.x && at(u).y === home.y))
  && (at(sq).x === at(ae).x && at(sq).y === at(ae).y) === stack, { aerodrome: at(ae), squadron: at(sq), carrier: at(ca), capital: home, stack });
if (!cmds.every(Boolean)) return { ok: false, error: "a commander is missing", checks };
// Aircraft: made on the commander's plot, then the game's own rebase operation puts them into it.
const load = async (c, type) => {
  const p = at(c), n = mine().filter((u) => isAir(u) && u.location.x < 0).length;
  const u = await caLive.createUnitAndWait(type, p.x, p.y);
  const args = { X: p.x, Y: p.y };
  if (u && Game.UnitOperations.canStart(u.id, "UNITOPERATION_REBASE", args, false)?.Success) Game.UnitOperations.sendRequest(u.id, "UNITOPERATION_REBASE", args);
  return caLive.waitFor(() => mine().filter((v) => isAir(v) && v.location.x < 0).length > n, 8000);
};
const PLAN = [[ae, stack || alone ? ["UNIT_BIPLANE", "UNIT_BIPLANE", "UNIT_BOMBER", "UNIT_BOMBER"] : ["UNIT_BIPLANE", "UNIT_BOMBER"]], [sq, stack ? [] : ["UNIT_BOMBER", "UNIT_TRENCH_FIGHTER"]],
  ...(alone ? [] : [[ca, ["UNIT_BIPLANE", "UNIT_TRENCH_FIGHTER"]]])];
for (const [c, types] of PLAN) for (const t of types) await load(c, t);
const asPlanned = () => PLAN.every(([c, types]) => JSON.stringify(held(Units.get(c.id))) === JSON.stringify(types));
expect("setup: each commander holds the aircraft of the plan", asPlanned(), { held: PLAN.map(([c]) => [typeOf(c), held(Units.get(c.id))]) });
const total = PLAN.reduce((n, [, types]) => n + types.length, 0);
// The state per plot: the commanders there and the aircraft types they hold together.
const plots = () => { const out = {}; for (const u of cmds.map((c) => Units.get(c.id)).filter(Boolean)) {
  const k = `${u.location.x},${u.location.y}`; (out[k] ??= { commanders: [], air: [] }).commanders.push(typeOf(u)); out[k].air = [...out[k].air, ...held(u)].sort(); out[k].commanders.sort(); } return out; };
const airList = () => mine().filter(isAir).map((u) => `${typeOf(u).slice(5)}@${u.location.x},${u.location.y}/a${u.armyId?.id}`);
expect(`setup: the commanders hold all ${total} aircraft`, Object.values(plots()).reduce((n, p) => n + p.air.length, 0) === total && mine().filter(isAir).length === total,
  { plots: plots(), aircraft: airList() });
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const noUnits = await caLive.trainNoUnits();
expect("setup: slot 0's settlements train no unit before the age end", Array.isArray(noUnits.left) && noUnits.left.length === 0, noUnits);
const before = { world, capital: home, plots: plots(), aircraft: mine().filter(isAir).map(typeOf).sort(), stack, alone, capitalWanted:`${param("CAExpect") ?? ""}` === "capital" };
expect("the age is at its end, and each commander still holds its aircraft", left() <= 0 && before.aircraft.length === total && asPlanned()
  && Object.values(before.plots).reduce((n, p) => n + p.air.length, 0) === total, { turn: Game.turn, left: left(), before });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "aircraft_transition", phase: 2, name, ok: !!ok, detail }); };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const NEXT = { AGE_ANTIQUITY: "AGE_EXPLORATION", AGE_EXPLORATION: "AGE_MODERN" };
expect("the world is the next age and slot 0 is human", world === NEXT[prev.world] && Players.get(me).isHuman, { world, from: prev.world, turn: Game.turn });
const typeOf = (u) => GameInfo.Units.lookup(u?.type)?.UnitType ?? null;
const mine = () => Players.get(me).Units.getUnitIds().map((id) => Units.get(id)).filter(Boolean);
const planes = () => mine().filter((u) => !u.isCommanderUnit && GameInfo.Units.lookup(u.type)?.Domain === "DOMAIN_AIR");
// The Squadron Commander's aircraft go in on slot 0's first turn: up to 30 s. The control waits 15 s, so that it would see it too.
await caLive.waitFor(() => planes().length > 0 && planes().every((u) => u.location.x < 0), prev.capitalWanted || prev.alone ? 15000 : 30000);
const units = mine(), air = planes();
// A civ change can replace a type by the new civ's own (Biplane -> Zero for Meiji).
const civ = GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType;
const traits = new Set(Array.from(GameInfo.CivilizationTraits).filter((r) => r.CivilizationType === civ).map((r) => r.TraitType));
const wanted = (list) => (list ?? []).map((t) => Array.from(GameInfo.UnitReplaces).find((r) => r.ReplacesUnitType === t && traits.has(GameInfo.Units.lookup(r.CivUniqueUnitType)?.TraitType))?.CivUniqueUnitType ?? t).sort();
const show = (u) => `${typeOf(u).slice(5)}@${u.location.x},${u.location.y}/a${u.armyId?.id}`;
const COMMANDERS = ["UNIT_AERODROME_COMMANDER", "UNIT_SQUADRON_COMMANDER", "UNIT_CARRIER_COMMANDER"];
const now = {};
for (const c of units.filter((u) => COMMANDERS.includes(typeOf(u)))) {
  const k = `${c.location.x},${c.location.y}`;
  (now[k] ??= { commanders: [], air: [] }).commanders.push(typeOf(c));
  now[k].commanders.sort();
  now[k].air = [...now[k].air, ...air.filter((u) => u.armyId?.id === c.armyId?.id).map(typeOf)].sort();
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
if (prev.alone) {
  const [k, p] = Object.entries(prev.plots ?? {}).find(([, q]) => same(q.commanders, ["UNIT_SQUADRON_COMMANDER"])) ?? [];
  const q = Object.entries(now).find(([, v]) => same(v.commanders, ["UNIT_SQUADRON_COMMANDER"])) ?? [];
  const [x, y] = (k ?? "-1,-1").split(",").map(Number);
  const dist = q[0] ? GameplayMap.getPlotDistance(...q[0].split(",").map(Number), x, y) : -1;
  if (prev.alone === 1) expect("control: with no order the Squadron Commander is empty on its plot, with its aircraft", !!p && dist === 0 && q[1].air.length === 0
    && same(air.filter((u) => `${u.location.x},${u.location.y}` === k).map(typeOf).sort(), wanted(p.air)), { plot: k, now, aircraft: air.map(show) });
  else expect("test: the Squadron Commander has its base 2 or more plots away and holds its two aircraft", !!p && dist >= 2 && same(q[1].air, wanted(p.air)), { was: k, dist, now });
  const full = Object.values(now).find((q) => same(q.commanders, ["UNIT_AERODROME_COMMANDER"]));
  expect("control: the Aerodrome Commander is full (4 aircraft)", full?.air.length === 4, { full });
  const turns = [];
  for (let i = 0; i < 3; i++) { await caLive.endTurn(60000); turns.push({ turn: Game.turn, aircraft: planes().map(show) }); }
  if (prev.alone === 1) expect("known limit: the game removed the two aircraft outside a commander; the full commander kept its four", planes().length === 4
    && same(planes().map(typeOf).sort(), full?.air), { full, turns });
  else expect("test: after three turns slot 0 still has every aircraft", same(planes().map(typeOf).sort(), wanted(prev.aircraft)), { civ, want: wanted(prev.aircraft), turns });
  return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, turns };
}
for (const [was, p] of Object.entries(prev.plots ?? {})) {
  // A Squadron Commander with aircraft sets a new base next to its old plot; every other commander stays.
  const [x, y] = was.split(",").map(Number);
  const moved = !prev.capitalWanted && same(p.commanders, ["UNIT_SQUADRON_COMMANDER"]) && p.air.length > 0
    ? Object.keys(now).find((n) => same(now[n].commanders, p.commanders) && GameplayMap.getPlotDistance(...n.split(",").map(Number), x, y) === 1) : null;
  const k = moved ?? was;
  expect(`control: ${p.commanders.join(" and ")} kept on ${k}${moved ? ` (next to ${was})` : ""}`, same(now[k]?.commanders, p.commanders), { before: p.commanders, now: now[k]?.commanders ?? null });
  if (prev.capitalWanted) expect(`negative control: ${p.commanders.join(" and ")} on ${k} is empty`, p.air.length > 0 && (now[k]?.air ?? []).length === 0, { before: p.air, now: now[k]?.air ?? null });
  else expect(`test: ${p.commanders.join(" and ")} on ${k} still holds its ${p.air.length} aircraft`, p.air.length > 0 && same(now[k]?.air, wanted(p.air)), { before: p.air, want: wanted(p.air), now: now[k]?.air ?? null });
}
const loose = air.filter((u) => u.location.x >= 0);
if (prev.capitalWanted) expect("negative control: every aircraft is on the capital's plot", loose.length === (prev.aircraft ?? []).length && loose.length > 0
  && loose.every((u) => u.location.x === prev.capital.x && u.location.y === prev.capital.y), { loose: loose.map(show), capital: prev.capital });
else expect("test: no aircraft is outside a commander (up to 0.11.0: all in the capital)", Object.keys(prev.plots ?? {}).length > 0 && loose.length === 0, { loose: loose.map(show), capital: prev.capital });
expect("test: slot 0 has the same aircraft as at the age end (none lost, none extra)", air.length > 0 && same(air.map(typeOf).sort(), wanted(prev.aircraft)), { civ, before: prev.aircraft, want: wanted(prev.aircraft), now: air.map(typeOf).sort() });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, now, aircraft: air.map(show) };
