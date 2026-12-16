// Scenario test of the unit inventory's type choice after a civ change (Time-Tested item of regression
// 20261216-135323, run 20261216-141459-w5: Mongolia -> Qing lost a Keshig and a tier-2 Keshig at the load; both came
// back as Heavy Archers, so a Crossbowman came back one tier lower).
// Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json with
// StartAge=AGE_EXPLORATION Player0Civ=CIVILIZATION_MONGOLIA.
// Phase 1 (Exploration world): slot 0 has a Keshig and a tier-2 Keshig (same inventory class: ranged), and the record
// gets one more of each (globalThis.caInventoryTestExtra, the test hook of ui/ca-civ-age.js: units the load lost with
// no shadow). Slot 0 ends its turns to the age end.
// Phase 2 (Modern world, a new civ: Mongolia has no Modern civ): the game converts the kept units to their base types
// (Heavy Archer, Crossbowman). The test: one unit more of each base type than at the age end, so each missing unit came
// back as its own base type. Before the fix the restore took the first recorded type of the class two times: +2 Heavy
// Archers, +0 Crossbowmen. CAExpect=first expects that old result (the negative control, --disable-rule invconvert).
const me = GameContext.localPlayerID;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "inventory_convert", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
await settle();
const TYPES = ["UNIT_KESHIG", "UNIT_KESHIG_2"];
// The base type of each type (UnitReplaces of this world; phase 2 uses this map).
const baseMap = {};
for (const r of Array.from(GameInfo.UnitReplaces)) if (TYPES.includes(r.CivUniqueUnitType)) baseMap[r.CivUniqueUnitType] = r.ReplacesUnitType;
const civ = GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType ?? null;
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
expect("setup: Mongolia in the Exploration world; both Keshig types replace a base type", civ === "CIVILIZATION_MONGOLIA"
  && world === "AGE_EXPLORATION" && TYPES.every((t) => !!baseMap[t]) && baseMap[TYPES[0]] !== baseMap[TYPES[1]], { civ, world, baseMap });
// The restore makes a type only when the civ can have it (caCanHaveUnit: one of its unlock nodes).
const unlocks = {};
for (const type of [...TYPES, ...Object.values(baseMap)]) {
  const nodes = Array.from(GameInfo.ProgressionTreeNodeUnlocks).filter((u) => u.TargetKind === "KIND_UNIT" && u.TargetType === type)
    .map((u) => u.ProgressionTreeNodeType);
  let got = nodes.find((n) => caLive.hasNode(n, me)) ?? null;
  for (const n of nodes) {
    if (got) break;
    if (await caLive.grantNodeAndWait(n, me)) got = n;
  }
  unlocks[type] = { nodes: [...new Set(nodes)].slice(0, 4), granted: got };
}
expect("setup: slot 0 has an unlock node of each type (so the restore may make it)", Object.values(unlocks).every((u) => u.granted != null), { unlocks });
Visibility.revealAllPlots(me);
const home = Players.get(me).Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital).location;
const made = [];
for (const t of TYPES) made.push(await caLive.createUnitAndWait(t, home.x, home.y));
expect("setup: a Keshig and a tier-2 Keshig made", made.every((u) => u != null), { made: made.map((u) => u ? `${u.location.x},${u.location.y}` : null) });
globalThis.caInventoryTestExtra = { [me]: Object.fromEntries(TYPES.map((t) => [t, 1])) };
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const noUnits = await caLive.trainNoUnits();
expect("setup: slot 0's settlements train no unit before the age end", Array.isArray(noUnits.left) && noUnits.left.length === 0, noUnits);
const byBase = {};
for (const id of Players.get(me).Units.getUnitIds()) {
  const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
  if (t) byBase[baseMap[t] ?? t] = (byBase[baseMap[t] ?? t] ?? 0) + 1;
}
const before = { world, civ, baseMap, byBase };
expect("the age is at its end; both Keshig types are still there", left() <= 0
  && TYPES.every((t) => Players.get(me).Units.getUnitIds().some((id) => GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType === t)),
  { turn: Game.turn, left: left(), byBase });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((x) => x.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "inventory_convert", phase: 2, name, ok, detail }); };
const baseMap = prev.baseMap ?? {};
const byBase = {};
for (const id of Players.get(me).Units.getUnitIds()) {
  const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
  if (t) byBase[baseMap[t] ?? t] = (byBase[baseMap[t] ?? t] ?? 0) + 1;
}
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType ?? null;
expect("setup: the Modern world, and slot 0 changed its civ", world === "AGE_MODERN" && prev.world === "AGE_EXPLORATION"
  && civ != null && civ !== prev.civ, { world, from: prev.world, civ, prevCiv: prev.civ });
const bases = [...new Set(Object.values(baseMap))];
const diff = Object.fromEntries(bases.map((b) => [b, (byBase[b] ?? 0) - (prev.byBase?.[b] ?? 0)]));
const expectFirst = (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}` === "first"; } catch (e) { return false; } })();
const first = baseMap["UNIT_KESHIG"];
if (expectFirst) expect("negative control: both lost units came back as the first recorded type's base (+2 of it, +0 of the other)",
  bases.length === 2 && bases.every((b) => diff[b] === (b === first ? 2 : 0)), { diff, first, before: prev.byBase, now: byBase });
else expect("test: each lost unit came back as its own base type (one more of each base type than at the age end)",
  bases.length === 2 && bases.every((b) => diff[b] === 1), { diff, before: prev.byBase, now: byBase });
return { ok: checks.every((x) => x.ok), failed: checks.filter((x) => !x.ok), checks, before: prev.byBase, now: byBase,
  note: "Scripting.log: records.py <run> --tag INVRESTORE (from, type)" };
