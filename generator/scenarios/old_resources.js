// Scenario test of rule 2j (build: build_mod.py --install --checks; suite: ContinuousAgesLive.json --set
// StartAge=AGE_EXPLORATION). A resource of an earlier age that stays on the map, not valid in this world, keeps the
// effects of its last valid age (a player report of 2026-11-01: such resources did nothing).
// The game counts these effects only for a resource ASSIGNED to a settlement, with its matching improvement. In these test
// games resources can be assigned only on turn 1, so the scenario runs on turn 1 and does not end a turn.
//   setup: an assigned resource R of the capital whose improvement also takes K. Found on the map, or else made: R (valid
//         in this world, Ivory first) and the improvement put on a plot of the capital. A setup that fails fails the test.
//   control: the capital's assigned resource R is unassigned (its yields go), then put back and assigned (they return)
//   test: a kept resource K that the same improvement takes (Hides on a Camp) is put on R's plot and assigned:
//         the capital's yields rise (K's effect). Without the rule (--disable-rule oldres) they do not: this check fails.
const me = GameContext.localPlayerID;
const settle = (ms = 3000) => new Promise((r) => setTimeout(r, ms));
// Wait for a state, not a fixed time: with five other games on the PC, 3 s was too short once (20261107-231233-w6).
const until = async (f, ms = 15000) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await settle(500); return f(); };
const checks = [];
const expect = (name, ok, detail = {}) => {
  checks.push({ name, ok, detail });
  caLive.log({ scenario: "old_resources", name, ok, detail });
};
const age = GameInfo.Ages.lookup(Game.age)?.AgeType;
const pr = Players.get(me).Resources;
if (age === "AGE_ANTIQUITY") return { ok: false, error: "run it in a later world: --set StartAge=AGE_EXPLORATION" };
if (pr.isResourceAssignmentLocked()) return { ok: false, error: `resource assignment is locked (turn ${Game.turn}); run on turn 1` };
const cap = Players.get(me).Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital);
const tid = cap.id;
const city = () => Cities.get(tid);
const Y = ["YIELD_FOOD", "YIELD_PRODUCTION", "YIELD_GOLD", "YIELD_HAPPINESS", "YIELD_SCIENCE", "YIELD_CULTURE"];
const yields = () => Object.fromEntries(Y.map((y) => [y, Math.round(city().Yields.getYield(YieldTypes[y]) * 10) / 10]));
const diff = (a, b) => Object.fromEntries(Y.map((y) => [y, Math.round((a[y] - b[y]) * 10) / 10]).filter(([, v]) => v !== 0));
const gain = (d) => Object.values(d).some((v) => v > 0);
const typeAt = (v) => GameInfo.Resources.lookup(Game.Resources.getResourceOnPlot(v)?.resource)?.ResourceType ?? null;
const assigned = () => city().Resources.getAssignedResources().map((v) => typeAt(v.value));
const cons = (p) => (MapConstructibles.getConstructibles(p.x, p.y) ?? [])
  .map((c) => GameInfo.Constructibles.lookup(Constructibles.getByComponentID(c)?.type)?.ConstructibleType);
const op = (a) => {
  const c = Game.PlayerOperations.canStart(me, PlayerOperationTypes.ASSIGN_RESOURCE, a, false);
  if (c?.Success) Game.PlayerOperations.sendRequest(me, PlayerOperationTypes.ASSIGN_RESOURCE, a);
  return !!c?.Success;
};
const on = (p) => ({ Location: p, City: tid.id, Flags: false, ID: -1 });
const off = (p) => ({ Location: p, City: tid.id, ID: -1, Action: PlayerOperationParameters.Deactivate });
// setResource does not replace a resource: clear the plot first.
// Game 1.5.1: clearing the plot takes its resource out of the player's pool (Resources.getResources()), and setResource
// does not put the new one in, so ASSIGN_RESOURCE does nothing (live probe 2026-11-10, worker 4). The pool takes it when
// the plot's improvement is built again (DESTROY_ELEMENT, then CREATE_ELEMENT of the same improvement); the game may
// then assign it to the city by itself.
const inPool = (p) => Players.get(me).Resources.getResources().some((x) => x.value === GameplayMap.getIndexFromLocation(p));
const isImp = (t) => GameInfo.Constructibles.lookup(t)?.ConstructibleClass === "IMPROVEMENT";
// Every improvement on p is destroyed (imp, or another one when the setup makes the case on a plot), then imp is built.
async function put(p, type, imp) {
  WorldBuilder.MapPlots.setResource(ResourceTypes.NO_RESOURCE, p, 0);
  await settle(1500);
  WorldBuilder.MapPlots.setResource(GameInfo.Resources.lookup(type).$index, p, 1);
  await until(() => typeAt(GameplayMap.getIndexFromLocation(p)) === type);
  for (const id of MapConstructibles.getConstructibles(p.x, p.y) ?? []) {
    if (isImp(GameInfo.Constructibles.lookup(Constructibles.getByComponentID(id)?.type)?.ConstructibleType))
      Game.PlayerOperations.sendRequest(me, "DESTROY_ELEMENT", { Kind: "CONSTRUCTIBLE", Owner: id.owner, LocalID: id.id });
  }
  await until(() => !cons(p).some(isImp));
  Game.PlayerOperations.sendRequest(me, "CREATE_ELEMENT", { Kind: "CONSTRUCTIBLE", Type: imp, Location: p, Owner: me });
  await until(() => cons(p).includes(imp) && inPool(p));
  await settle(1500);
  return { onPlot: typeAt(GameplayMap.getIndexFromLocation(p)), imp: cons(p).includes(imp), pool: inPool(p) };
}
// Assigns the resource on p unless the game already did (after put), and says if it is assigned.
const assign = (p, type) => assigned().includes(type) || op(on(p));
// Kept resources of this world: valid in an earlier age, not in this one.
const AGES = ["AGE_ANTIQUITY", "AGE_EXPLORATION", "AGE_MODERN"];
const earlier = new Set(AGES.slice(0, AGES.indexOf(age)));
// GameInfo tables can be iterated but are not arrays.
const validAges = Array.from(GameInfo.Resource_ValidAges);
const validIn = (r) => validAges.filter((v) => v.ResourceType === r).map((v) => v.AgeType);
const kept = new Set(Array.from(GameInfo.Resources).map((r) => r.ResourceType)
  .filter((r) => { const v = validIn(r); return !v.includes(age) && v.some((a) => earlier.has(a)); }));
// The case: an assigned resource R whose improvement also takes a kept resource K (Hides first: one effect, +3 Production).
// The map decides what the capital has. Since 2026-12-06 all DLC loads (12 more modules), and the same map seed gives
// another map: the capital had only Cotton on a Plantation (20261207-010301-w1; with Ivory on a Camp before,
// 20261204-005914-w1). So the scenario looks for the case first and else makes it on a plot of the capital.
const validResources = Array.from(GameInfo.Constructible_ValidResources);
const takes = (imp) => validResources.filter((v) => v.ConstructibleType === imp).map((v) => v.ResourceType);
const hidesFirst = (a, b) => (b === "RESOURCE_HIDES") - (a === "RESOURCE_HIDES");
// K must have an effect that the capital's yields show. Hides does (+3 Production); Salt does not: its Antiquity effect
// is unit production per resource (MOD_SALT_UNIT_PRODUCTION), and assigned Salt changed no yield, with or without the
// rule (20261207-015017-w1, 015119-w1). So K is Hides when Hides is a kept resource of this world.
const testK = kept.has("RESOURCE_HIDES") ? new Set(["RESOURCE_HIDES"]) : kept;
const keptFor = (imp) => takes(imp).filter((x) => testK.has(x)).sort(hidesFirst);
let pick = null;
for (const v of city().Resources.getAssignedResources()) {
  const q = GameplayMap.getLocationFromIndex(v.value);
  for (const imp of cons(q)) {
    const ks = keptFor(imp);
    if (ks.length) { pick = { p: q, r: typeAt(v.value), imp, k: ks[0], how: "found" }; break; }
  }
  if (pick) break;
}
let made = null;
if (!pick) {
  // R: a resource of this world that the same improvement takes (Ivory first: assigned in the passing runs), of a class
  // that a settlement takes in a slot (bonus or city; GameInfo has this world's class, which can change with the age).
  // Iron, an empire resource in the Exploration world, was put on a Mine and could not be assigned (20261207-014313-w1).
  const slotClass = new Set(["RESOURCECLASS_BONUS", "RESOURCECLASS_CITY"]);
  const nowFor = (imp) => takes(imp).filter((x) => validIn(x).includes(age) && !kept.has(x)
    && slotClass.has(GameInfo.Resources.lookup(x)?.ResourceClassType))
    .sort((a, b) => (b === "RESOURCE_IVORY") - (a === "RESOURCE_IVORY"));
  const imps = [...new Set(validResources.map((v) => v.ConstructibleType))]
    .filter((imp) => isImp(imp) && keptFor(imp).length && nowFor(imp).length)
    .sort((a, b) => hidesFirst(keptFor(a)[0], keptFor(b)[0]));
  // The capital's land plots without a building (not the city center).
  const center = GameplayMap.getIndexFromLocation(city().location);
  const plots = Array.from(city().getPurchasedPlots() ?? []).filter((i) => i !== center)
    .map((i) => GameplayMap.getLocationFromIndex(i))
    .filter((q) => !GameplayMap.isWater(q.x, q.y) && !GameplayMap.isImpassable(q.x, q.y) && cons(q).every(isImp));
  const assignedAt = new Set(city().Resources.getAssignedResources().map((v) => v.value));
  // 1. a plot that has one of these improvements (its terrain suits it); 2. the plot of an assigned resource (a slot
  // that the city uses; its improvement is replaced); 3. a plot without an improvement.
  // The improvements in their order (the Camp first), not the first plot that has any of them.
  let withImp = null, impAt = null;
  for (const t of imps) { withImp = plots.find((q) => cons(q).includes(t)) ?? null; if (withImp) { impAt = t; break; } }
  const slot = plots.find((q) => assignedAt.has(GameplayMap.getIndexFromLocation(q)));
  const empty = plots.find((q) => cons(q).length === 0);
  const where = withImp ?? slot ?? empty;
  const imp = impAt ?? imps[0];
  made = { imps, plots: plots.length, where, plotKind: withImp ? "improvement" : slot ? "assigned" : empty ? "empty" : null,
    before: where ? { resource: typeAt(GameplayMap.getIndexFromLocation(where)), cons: cons(where) } : null };
  if (where && imp) {
    const r0 = nowFor(imp)[0];
    made.put = await put(where, r0, imp);
    made.r = r0;
    // Assign R. When every slot is taken, another assigned resource gives its slot. The game's pre-check is in the detail.
    const pre = Game.PlayerOperations.canStart(me, PlayerOperationTypes.ASSIGN_RESOURCE, on(where), false);
    made.pre = { ok: !!pre?.Success, reasons: pre?.FailureReasons ?? null };
    if (!assigned().includes(r0) && op(on(where))) await until(() => assigned().includes(r0), 10000);
    if (!assigned().includes(r0)) {
      const other = city().Resources.getAssignedResources().find((v) => v.value !== GameplayMap.getIndexFromLocation(where));
      if (other) {
        made.freed = typeAt(other.value);
        op(off(GameplayMap.getLocationFromIndex(other.value)));
        await until(() => !city().Resources.getAssignedResources().some((v) => v.value === other.value), 10000);
        if (op(on(where))) await until(() => assigned().includes(r0), 10000);
      }
    }
    await settle(1500);
    if (assigned().includes(r0) && typeAt(GameplayMap.getIndexFromLocation(where)) === r0 && cons(where).includes(imp))
      pick = { p: where, r: r0, imp, k: keptFor(imp)[0], how: "made" };
  }
}
expect("setup: the capital has an assigned resource whose improvement also takes a kept resource", !!pick,
  { pick, made, assigned: assigned(), kept: [...kept] });
if (!pick) return { ok: false, error: "setup: no assigned resource of the capital with an improvement that takes a kept "
  + "resource, and none could be made", failed: checks.filter((c) => !c.ok), checks };
const { p, r, k } = pick;
// Control, step 1: unassign R.
let y = yields();
// With 6 games at once R stayed assigned in 2 runs (20261125-025320-w1, 035702-w1; alone it passed 4 times): the
// request is sent again, up to 3 times, and the game's pre-check answer is in the detail.
let r1 = false, tries = 0, pre = null;
for (; tries < 3 && assigned().includes(r); tries++) {
  pre = Game.PlayerOperations.canStart(me, PlayerOperationTypes.ASSIGN_RESOURCE, off(p), false);
  r1 = op(off(p)) || r1;
  await until(() => !assigned().includes(r), 10000);
}
await until(() => !assigned().includes(r) && Object.keys(diff(yields(), y)).length > 0, 15000);
const lossR = diff(yields(), y);
expect(`control: unassigning ${r} changes the capital's yields`, r1 && Object.keys(lossR).length > 0,
  { lossR, assigned: assigned(), sent: r1, tries, pre: { ok: !!pre?.Success, reasons: pre?.FailureReasons ?? null }, turn: Game.turn });
// Test: K on R's plot, assigned. The yields are read before put: the game can assign K when the Camp is built again.
y = yields();
const kPut = await put(p, k, pick.imp);
const onPlot = kPut.onPlot;
const kAssign = assign(p, k);
// Without the rule the yields do not change: then this waits its full time, and the test fails as it should.
await until(() => assigned().includes(k) && Object.keys(diff(yields(), y)).length > 0);
const gainK = diff(yields(), y);
expect(`${k} is on the ${pick.imp} plot and can be assigned`, onPlot === k && kAssign && assigned().includes(k), { ...kPut, kAssign, assigned: assigned() });
// The gain since put also has the rebuilt improvement's own change (2026-11-10: +4 Production with the rule, +1 without;
// 20261110-152214-w4, 152409-w4). So the test measures the assignment alone: K unassigned again loses K's effect
// (Hides: -3 Production). Without the rule nothing goes, this waits its full time, and the test fails.
await settle(1500);
const y1 = yields();
// The measure counts only when K was assigned before the step and is not after it (the assigned list, not the pre-check).
const kBefore = assigned().includes(k);
op(off(p));
await until(() => !assigned().includes(k) && Object.keys(diff(yields(), y1)).length > 0);
const lossK = diff(yields(), y1);
const kAfter = assigned().includes(k);
expect(`test: assigned ${k} (not valid in ${age}) gives its last valid age's effect (lost when unassigned)`,
  kBefore && !kAfter && Object.values(lossK).some((v) => v < 0), { lossK, gainK, kBefore, kAfter, assigned: assigned() });
// Control, step 2: R back on the plot and assigned again.
await settle(1500);
y = yields();
const rPut = await put(p, r, pick.imp);
const back = rPut.onPlot;
const rAssign = assign(p, r);
await until(() => assigned().includes(r) && Object.keys(diff(yields(), y)).length > 0);
const gainR = diff(yields(), y);
expect(`control: ${r} put back and assigned again gives its effect back`, back === r && rAssign && gain(gainR), { ...rPut, rAssign, gainR, assigned: assigned() });
return { ok: checks.every((c) => c.ok), failed: checks.filter((c) => !c.ok), checks, pick, made };
