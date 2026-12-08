// Probe of the unit inventory's store. The question a game must decide: can the UI write narrative tag points
// (Identity.changeNarrativeTagPoints) for every player, do they survive the world transition, and does the transition
// script read and clear them at the load?
// Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json.
// Phase 1 (Antiquity world): the build has the tag rows; the UI has both Identity calls; the writer (ui/ca-civ-age.js,
// globalThis.caInventoryRecord) writes, and slot 0's tags read back (stamp 1, one count per unit type). Then the record
// of every player is cleared again (stamp 0, counts 0), so that only the age-end write can make phase 2 pass. Slot 0
// ends its turns to the age end.
// Phase 2 (Exploration world): for every major player the stamp reads 1. The writer sets the stamp only when every count
// read back (INVREC written:true), and phase 1 cleared every record, so stamp 1 is that player's age-end write that
// survived the load. (The INVREC lines are in UI.log, records.py <run> --tag INVREC; this scenario cannot read them:
// a console.warn wrapper with localStorage got none in 20261206-220452-w1, while UI.log had all 6.) Every count reads 0
// (the transition script read the record and cleared it); slot 0's military units by class are the counts of the age end.
// Controls: --set CANoWrite=1 (the writer writes nothing; passes by construction: stamp 0, no INVREC written). The real
// negative control: the same scenario on a --disable-rule inventory build must FAIL (the counts are not cleared).
// The transition script's own record: records.py <run> --tag INVENTORY (mode inventory for each major player).
// With the human's own screens (the age-end and civ-selection screens, GameAgeEnded in ui/ca-civ-age.js): run it with
// live.py scenario ... --manual; someone must click through the screens at the age end.
const me = GameContext.localPlayerID;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "inventory_store", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const noWrite = (() => { try { return Number(Automation.getParameter("CurrentTest", "CANoWrite") ?? 0) === 1; } catch (e) { return false; } })();
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
await settle();
const PREFIX = "NARRATIVE_TAG_CA_INV_";
const STAMP = "NARRATIVE_TAG_CA_INVSTAMP";
const rows = Array.from(GameInfo.NarrativeTags).map((r) => r.NarrativeTagType).filter((t) => t.startsWith(PREFIX));
expect("setup: the build has the inventory's narrative tag rows and the stamp row", rows.length > 100
  && Array.from(GameInfo.NarrativeTags).some((r) => r.NarrativeTagType === STAMP), { rows: rows.length });
const identity = Players.get(me).Identity;
expect("the UI has Identity.getNarrativeTagPoints and Identity.changeNarrativeTagPoints",
  typeof identity?.getNarrativeTagPoints === "function" && typeof identity?.changeNarrativeTagPoints === "function",
  { get: typeof identity?.getNarrativeTagPoints, change: typeof identity?.changeNarrativeTagPoints, writer: typeof globalThis.caInventoryRecord });
const readOf = (pid, t) => { try { return Players.get(pid).Identity.getNarrativeTagPoints(Database.makeHash(t)); } catch (e) { return `error ${e}`; } };
const unitCounts = () => {
  const out = {};
  for (const id of Players.get(me).Units.getUnitIds()) {
    const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
    if (t) out[t] = (out[t] ?? 0) + 1;
  }
  return out;
};
// A mid-age write and its readback (the UI can write).
try { globalThis.caInventoryRecord?.("probe"); } catch (e) { expect("the writer ran", false, { error: `${e}` }); }
await settle();
const counts = unitCounts();
const readBack = Object.fromEntries(Object.keys(counts).map((t) => [t, readOf(me, `${PREFIX}${t.replace(/^UNIT_/, "")}`)]));
const stamp = readOf(me, STAMP);
if (noWrite) {
  expect("control: with the writer off, the stamp reads 0", stamp === 0, { stamp, readBack });
} else {
  // A great person or a type this world does not keep is not recorded (it reads 0).
  const recorded = Object.entries(counts).filter(([t]) => readBack[t] !== 0);
  expect("test: the UI write reads back: stamp 1 and the count of each recorded unit type", stamp === 1
    && recorded.length > 0 && recorded.every(([t, n]) => readBack[t] === n), { stamp, counts, readBack });
}
// Clear every player's record again: only the age-end write can make phase 2 pass.
const majors = Players.getAlive().filter((p) => p.isMajor).map((p) => p.id);
let notCleared = 0;
for (const p of Players.getAlive()) {
  if (p.isIndependent || typeof p.Identity?.changeNarrativeTagPoints !== "function") continue;
  for (const t of [...rows, STAMP]) {
    const h = Database.makeHash(t);
    const v = p.Identity.getNarrativeTagPoints(h);
    if (v) p.Identity.changeNarrativeTagPoints(h, -v);
    if (p.Identity.getNarrativeTagPoints(h)) notCleared++;
  }
}
expect("setup: the mid-age record of every player is cleared again", notCleared === 0, { notCleared });
globalThis.caInventoryOff = noWrite;
// To the age end, slot 0 only ending its turns (as army_transition.js); the game then makes the transition itself.
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
// The counts of the age end: slot 0's settlements train no unit more (a city still trains when this last turn ends,
// before the age ends: 20261207-033618-w1, a Warrior then, in the age-end record but not in the snapshot).
const due = caLive.unitsDueAtTurnEnd();  // a logged cross-check only
const noUnits = await caLive.trainNoUnits();
expect("setup: slot 0's settlements train no unit before the age end (no unit left in a queue)", Array.isArray(noUnits.left) && noUnits.left.length === 0,
  { ...noUnits, dueBefore: due });
const before = { noWrite, majors, world: GameInfo.Ages.lookup(Game.age)?.AgeType, counts: unitCounts() };
expect("the age is at its end", left() <= 0, { turn: Game.turn, left: left() });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((x) => x.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "inventory_store", phase: 2, name, ok, detail }); };
const PREFIX = "NARRATIVE_TAG_CA_INV_";
const readOf = (pid, t) => { try { return Players.get(pid).Identity.getNarrativeTagPoints(Database.makeHash(t)); } catch (e) { return `error ${e}`; } };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
expect("the world is the next age", world === "AGE_EXPLORATION" && prev.world === "AGE_ANTIQUITY", { world, from: prev.world });
const rows = Array.from(GameInfo.NarrativeTags).map((r) => r.NarrativeTagType).filter((t) => t.startsWith(PREFIX));
const majors = prev.majors ?? [];
if (prev.noWrite) {
  expect("control: no record, every major player's stamp reads 0", majors.every((p) => readOf(p, "NARRATIVE_TAG_CA_INVSTAMP") === 0),
    { stamps: majors.map((p) => [p, readOf(p, "NARRATIVE_TAG_CA_INVSTAMP")]) });
} else {
  const stamps = majors.map((p) => [p, readOf(p, "NARRATIVE_TAG_CA_INVSTAMP")]);
  expect("test: every major player's stamp reads 1: its age-end record was written with every count read back (INVREC written:true) and survived the load",
    majors.length > 0 && stamps.every(([, s]) => s === 1), { stamps });
  const notCleared = majors.map((p) => [p, rows.filter((t) => readOf(p, t) !== 0).length]).filter(([, n]) => n > 0);
  expect("test: every count of every major player reads 0 (the transition script read the record and cleared it)", notCleared.length === 0, { notCleared });
}
// Slot 0's military units by class against the age end (the inventory class, as the transition script computes it).
const shadowRows = Array.from(GameInfo.Unit_TransitionShadows);
const classOfType = (t) => {
  const base = Array.from(GameInfo.UnitReplaces).find((r) => r.CivUniqueUnitType === t)?.ReplacesUnitType ?? t;
  const info = GameInfo.Units.lookup(base);
  if (!info) return `?${t}`;
  const tags = new Set(Array.from(GameInfo.TypeTags).filter((r) => r.Type === base).map((r) => r.Tag));
  const row = shadowRows.find((r) => r.Domain === info.Domain && r.CoreClass === info.CoreClass && tags.has(r.Tag));
  return `${info.Domain}/${info.CoreClass}/${row ? row.Tag : "none"}`;
};
const military = (counts) => {
  const out = {};
  for (const [t, n] of Object.entries(counts)) if (GameInfo.Units.lookup(t)?.CoreClass === "CORE_CLASS_MILITARY") out[classOfType(t)] = (out[classOfType(t)] ?? 0) + n;
  return out;
};
const nowCounts = {};
for (const id of Players.get(me).Units.getUnitIds()) {
  const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
  if (t) nowCounts[t] = (nowCounts[t] ?? 0) + 1;
}
const b = military(prev.counts ?? {}), a = military(nowCounts);
expect("test: slot 0's military units by class are the counts of the age end", JSON.stringify(Object.entries(b).sort()) === JSON.stringify(Object.entries(a).sort()), { before: b, now: a });
return { ok: checks.every((x) => x.ok), failed: checks.filter((x) => !x.ok), checks,
  note: "Scripting.log: records.py <run> --tag INVENTORY (mode inventory for each major player in the test)" };
