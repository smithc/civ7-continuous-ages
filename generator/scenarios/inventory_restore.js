// Scenario test of the unit inventory for a unit that the load loses with no shadow (the Mamluk case, 2026-11-07): no
// script call can remove a kept unit at the load (the gameplay Units library has no destroy), so the record gets one
// unit more than slot 0 has (globalThis.caInventoryTestExtra, a test hook of ui/ca-civ-age.js): for the transition
// script this is a recorded unit that the load did not keep and that left no shadow.
// Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json.
// Phase 1 (Antiquity world): the hook adds CAExtra (default WARRIOR) to slot 0's record; slot 0 ends its turns to the age
// end. Phase 2 (Exploration world): slot 0 has one unit more of that type's class than at the age end (made at a city);
// every other class the same.
// Negative control: --disable-rule inventory (no unit is made: the class count stays, the test fails).
const me = GameContext.localPlayerID;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "inventory_restore", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
await settle();
const extraType = (() => { try { const t = Automation.getParameter("CurrentTest", "CAExtra"); return t ? `UNIT_${`${t}`.trim().replace(/^UNIT_/, "")}` : "UNIT_WARRIOR"; } catch (e) { return "UNIT_WARRIOR"; } })();
globalThis.caInventoryTestExtra = { [me]: { [extraType]: 1 } };
expect("setup: the writer is loaded and the extra type is a unit type", typeof globalThis.caInventoryRecord === "function" && !!GameInfo.Units.lookup(extraType),
  { writer: typeof globalThis.caInventoryRecord, extraType });
// The inventory class, as the transition script computes it (caInvClass): the base type's class for a unique unit.
const shadowRows = Array.from(GameInfo.Unit_TransitionShadows);
const classOfType = (t) => {
  const base = Array.from(GameInfo.UnitReplaces).find((r) => r.CivUniqueUnitType === t)?.ReplacesUnitType ?? t;
  const info = GameInfo.Units.lookup(base);
  if (!info) return `?${t}`;
  const tags = new Set(Array.from(GameInfo.TypeTags).filter((r) => r.Type === base).map((r) => r.Tag));
  if (tags.has("UNIT_CLASS_COMMAND")) return `${info.Domain}/COMMANDER`;
  const row = shadowRows.find((r) => r.Domain === info.Domain && r.CoreClass === info.CoreClass && tags.has(r.Tag));
  return `${info.Domain}/${info.CoreClass}/${row ? row.Tag : "none"}`;
};
const byClass = () => {
  const out = {};
  for (const id of Players.get(me).Units.getUnitIds()) {
    const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
    if (t) out[classOfType(t)] = (out[classOfType(t)] ?? 0) + 1;
  }
  return out;
};
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
// The classes of the age end: slot 0's settlements train no unit more (a city still trains when this last turn ends,
// before the age ends: 20261207-033618-w1 in inventory_store.js, a Warrior then).
const due = caLive.unitsDueAtTurnEnd();  // a logged cross-check only
const noUnits = await caLive.trainNoUnits();
expect("setup: slot 0's settlements train no unit before the age end (no unit left in a queue)", Array.isArray(noUnits.left) && noUnits.left.length === 0,
  { ...noUnits, dueBefore: due });
const before = { world: GameInfo.Ages.lookup(Game.age)?.AgeType, byClass: byClass(), extraType, extraClass: classOfType(extraType) };
expect("the age is at its end", left() <= 0, { turn: Game.turn, left: left() });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((x) => x.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "inventory_restore", phase: 2, name, ok, detail }); };
const shadowRows = Array.from(GameInfo.Unit_TransitionShadows);
const classOfType = (t) => {
  const base = Array.from(GameInfo.UnitReplaces).find((r) => r.CivUniqueUnitType === t)?.ReplacesUnitType ?? t;
  const info = GameInfo.Units.lookup(base);
  if (!info) return `?${t}`;
  const tags = new Set(Array.from(GameInfo.TypeTags).filter((r) => r.Type === base).map((r) => r.Tag));
  if (tags.has("UNIT_CLASS_COMMAND")) return `${info.Domain}/COMMANDER`;
  const row = shadowRows.find((r) => r.Domain === info.Domain && r.CoreClass === info.CoreClass && tags.has(r.Tag));
  return `${info.Domain}/${info.CoreClass}/${row ? row.Tag : "none"}`;
};
const now = {};
for (const id of Players.get(me).Units.getUnitIds()) {
  const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
  if (t) now[classOfType(t)] = (now[classOfType(t)] ?? 0) + 1;
}
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
expect("the world is the next age", world === "AGE_EXPLORATION" && prev.world === "AGE_ANTIQUITY", { world, from: prev.world });
const cls = prev.extraClass;
expect(`test: one unit more of the recorded extra's class (${cls}) than at the age end: the inventory made it with no shadow`,
  (now[cls] ?? 0) === (prev.byClass?.[cls] ?? 0) + 1, { before: prev.byClass?.[cls] ?? 0, now: now[cls] ?? 0 });
// Military classes only: the new world can give free civilian units (Settlers) at its start.
const others = Object.keys({ ...prev.byClass, ...now }).filter((k) => k !== cls && k.includes("CORE_CLASS_MILITARY")
  && (now[k] ?? 0) !== (prev.byClass?.[k] ?? 0));
expect("control: every other military class has as many units as at the age end", others.length === 0,
  { differ: Object.fromEntries(others.map((k) => [k, [prev.byClass?.[k] ?? 0, now[k] ?? 0]])) });
return { ok: checks.every((x) => x.ok), failed: checks.filter((x) => !x.ok), checks, before: prev.byClass, now,
  note: "Scripting.log: records.py <run> --tag INVRESTORE (from the extra type, how capital or city)" };
