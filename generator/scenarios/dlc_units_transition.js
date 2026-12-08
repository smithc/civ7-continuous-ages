// Scenario test of a DLC civ's unique units of an earlier age across a world transition (U-DLC-EARLIER; the DLC copies,
// rule 2o). Up to 0.8.0 the later worlds had no data for such a unit (for example Bulgaria's Boyars in the Modern
// world): at the transition the game converted or removed it, the shadow step did not see it as a unique unit, and
// extra units came back (runs 20261204-015847-w2: Bulgaria to Prussia, 7 Boyars, 6 cavalry and 1 siege extra;
// 20261204-021008-w5: Assyria to Inca, 1 siege extra).
// Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json with
//   --set StartAge=AGE_EXPLORATION --set Player0Civ=CIVILIZATION_BULGARIA   (Boyars into the Modern world)
//   --set StartAge=AGE_ANTIQUITY --set Player0Civ=CIVILIZATION_ASSYRIA      (Magarru into the Exploration world)
// The automation game makes the transition and chooses slot 0's next civ itself (as army_transition.js). Phase 2 tests
// the case that happened: a civ change (U-DLC-EARLIER) or the civ kept (Time-Tested: the units keep their types). A
// first form ran in a normal game (live.py --manual, to choose the civ); the page unloaded at the age end before the
// phase returned (runs 20261206-225401-w1, 225524-w1, 225633-w1: ConnectionError after ageEnded).
// Needs the civ's DLC (the setup fails without it). Unique units: slot 0's civ's unique land military units with a
// shadow class (commanders and civilians are left out: the engine converts a commander itself, run data of
// 1c-commander-promotions: Balik converted 20 times, lost 3 on main; that is not what this tests).
// Phase 1: slot 0 gets the next Breakthrough (past the gate: a civ change is what the design expects); one unit of
// each unique type next to the capital; slot 0 ends its own turns until the age's points are used up, then the phase
// returns and the game makes the transition (no AI play of slot 0).
// Phase 2 (the next world): which case happened (a setup line). Tests: slot 0 has as many land military units as at the
// age end, of the same classes (no extra unit made from a shadow, none lost); the unit types are in this world's data
// (the copies); if the civ was kept, the units are still there with their own types.
// The keep-civ case: --set CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE (the game's civ choice mode; the
// result and the phase 2 case record name the mode and the case). --set CAExpectCase=kept (or changed) makes the case a
// test: a row that is meant to prove the kept civ fails when the game changed the civ, instead of passing on the other case.
// Negative control: --disable-rule dlccopy (as 0.8.0: the types are not in the data; extra units come back at a civ
// change, the units lose their types when the civ is kept): the tests fail. With the unit inventory (0.9.0), build the
// control with --disable-rule dlccopy --disable-rule shadowplot --disable-rule inventory, or the count test cannot
// fail (the inventory restores units by class).
const me = GameContext.localPlayerID;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "dlc_units_transition", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const player = () => Players.get(me);
const civOf = () => GameInfo.Civilizations.lookup(player().civilizationType)?.CivilizationType;
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const NEXT = { AGE_ANTIQUITY: "AGE_EXPLORATION", AGE_EXPLORATION: "AGE_MODERN" };
const GATE = { AGE_EXPLORATION: "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", AGE_MODERN: "NODE_TECH_CA_MODERN_BREAKTHROUGH" };
const next = NEXT[world];
if (!next) return { ok: false, error: `no next world after ${world}` };
if (player().Cities.getCityIds().length === 0) await caLive.advance(2);
const home = player().Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital)?.location;
if (!home) return { ok: false, error: "slot 0 has no capital" };
Visibility.revealAllPlots(me);
await settle();
const shadowTags = new Set(Array.from(GameInfo.Unit_ShadowReplacements).map((r) => r.Tag));
const classOfType = (t) => Array.from(GameInfo.TypeTags).find((r) => r.Type === t && shadowTags.has(r.Tag))?.Tag ?? null;
const civ = civOf();
const traits = new Set(Array.from(GameInfo.CivilizationTraits).filter((r) => r.CivilizationType === civ).map((r) => r.TraitType));
const uniques = Array.from(GameInfo.Units).filter((u) => u.TraitType && traits.has(u.TraitType) && u.Domain === "DOMAIN_LAND"
  && u.CoreClass === "CORE_CLASS_MILITARY" && classOfType(u.UnitType)).map((u) => u.UnitType).slice(0, 4);
expect(`setup: ${civ} has unique land military units in the ${world} world`, uniques.length > 0, { civ, uniques });
const free = (p) => !GameplayMap.isWater(p.x, p.y) && !GameplayMap.isImpassable(p.x, p.y) && !MapCities.getCity(p.x, p.y)
  && (MapUnits.getUnits(p.x, p.y)?.length ?? 0) === 0;
const plots = [];
for (let r = 1; r < 8 && plots.length < uniques.length; r++) {
  for (const i of GameplayMap.getPlotIndicesInRadius(home.x, home.y, r)) {
    const p = GameplayMap.getLocationFromIndex(i);
    if (plots.length < uniques.length && free(p) && !plots.some((q) => q.x === p.x && q.y === p.y)) plots.push(p);
  }
}
const made = [];
for (const [i, t] of uniques.entries()) made.push(plots[i] ? await caLive.createUnitAndWait(t, plots[i].x, plots[i].y) : null);
expect("setup: one unit of each unique type made", made.every(Boolean), { made: made.map((u, i) => ({ type: uniques[i], made: !!u })) });
const granted = await caLive.grantNodeAndWait(GATE[next]);
expect(`setup: slot 0 has ${GATE[next]}`, granted === true, {});
// To the age end with slot 0 only ending its turns; the phase returns before the transition (army_transition.js).
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
// The land military units of the age end: slot 0's settlements train no unit more (a city still trains when this last
// turn ends, before the age ends: 20261207-033618-w1 in inventory_store.js, a Warrior then).
const due = caLive.unitsDueAtTurnEnd();  // a logged cross-check only
const noUnits = await caLive.trainNoUnits();
expect("setup: slot 0's settlements train no unit before the age end (no unit left in a queue)", Array.isArray(noUnits.left) && noUnits.left.length === 0,
  { ...noUnits, dueBefore: due });
const landMilitary = player().Units.getUnitIds().map((id) => Units.get(id)).filter((u) => u && !u.isCommanderUnit
  && GameInfo.Units.lookup(u.type)?.Domain === "DOMAIN_LAND" && GameInfo.Units.lookup(u.type)?.CoreClass === "CORE_CLASS_MILITARY");
const before = { civ, world, uniques,
  mode: (() => { try { return GameSetup.findGameParameter("AgeTransitionCivSelectionMode")?.value?.value?.toString() ?? null; } catch (e) { return `error ${e}`; } })(),
  expectCase: (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpectCase") ?? ""}` || null; } catch (e) { return null; } })(),
  landMilitary: landMilitary.length,
  classes: landMilitary.map((u) => classOfType(GameInfo.Units.lookup(u.type)?.UnitType) ?? "none").sort(),
  types: landMilitary.map((u) => GameInfo.Units.lookup(u.type)?.UnitType).sort() };
before.uniquesHeld = before.types.filter((t) => uniques.includes(t)).length;
expect("the age is at its end", left() <= 0, { turn: Game.turn, left: left() });
expect("before the transition: slot 0 holds its unique units", before.uniquesHeld === uniques.length, { types: before.types });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((c) => c.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "dlc_units_transition", phase: 2, name, ok, detail }); };
const NEXT = { AGE_ANTIQUITY: "AGE_EXPLORATION", AGE_EXPLORATION: "AGE_MODERN" };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType;
const shadowTags = new Set(Array.from(GameInfo.Unit_ShadowReplacements).map((r) => r.Tag));
const classOfType = (t) => Array.from(GameInfo.TypeTags).find((r) => r.Type === t && shadowTags.has(r.Tag))?.Tag ?? null;
const kept = civ === prev.civ;
expect("the world is the next age and slot 0 is human", world === NEXT[prev.world] && Players.get(me).isHuman, { world, from: prev.world, turn: Game.turn });
// Which case the game chose (information; both cases test the copies).
caLive.log({ scenario: "dlc_units_transition", phase: 2, case: kept ? "civ kept (Time-Tested)" : "civ changed (U-DLC-EARLIER)", from: prev.civ, to: civ,
  mode: prev.mode, expectCase: prev.expectCase });
// A row meant for one case (CAExpectCase) fails on the other case: it did not test what it claims.
if (prev.expectCase) expect(`setup: the case is ${prev.expectCase} (CAExpectCase; mode ${prev.mode})`, (kept ? "kept" : "changed") === prev.expectCase,
  { case: kept ? "kept" : "changed", from: prev.civ, to: civ, mode: prev.mode });
const landMilitary = Players.get(me).Units.getUnitIds().map((id) => Units.get(id)).filter((u) => u && !u.isCommanderUnit
  && GameInfo.Units.lookup(u.type)?.Domain === "DOMAIN_LAND" && GameInfo.Units.lookup(u.type)?.CoreClass === "CORE_CLASS_MILITARY");
const types = landMilitary.map((u) => GameInfo.Units.lookup(u.type)?.UnitType).sort();
const classes = landMilitary.map((u) => classOfType(GameInfo.Units.lookup(u.type)?.UnitType) ?? "none").sort();
const missing = (prev.uniques ?? []).filter((t) => !GameInfo.Units.lookup(t));
expect("test: the unique unit types of the previous civ are in this world's data (the DLC copies)", missing.length === 0, { missing });
expect("test: slot 0 has as many land military units as at the age end (no extra unit, none lost)", landMilitary.length === prev.landMilitary,
  { case: kept ? "kept" : "changed", civ, before: prev.landMilitary, now: landMilitary.length, beforeTypes: prev.types, nowTypes: types });
expect("test: the land military units have the same classes as at the age end", JSON.stringify(classes) === JSON.stringify(prev.classes),
  { before: prev.classes, now: classes });
if (kept) {
  const held = types.filter((t) => (prev.uniques ?? []).includes(t)).length;
  expect("test: the kept civ still has its unique units with their own types", held === prev.uniquesHeld, { before: prev.uniquesHeld, now: held, types });
}
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, case: kept ? "kept" : "changed", civ, from: prev.civ, types,
  mode: prev.mode };
