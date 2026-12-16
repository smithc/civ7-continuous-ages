// Scenario test of the commander promotions: a unique commander that the load removes comes back with its level, XP and
// promotions. Build: build_mod.py --install --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json;
// --set Player0Civ=CIVILIZATION_ROME --set CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE (Rome keeps Rome: the
// game removes the Legatus of a civ that keeps its civ at almost every load, 63 of 64 in the records of 2026-12-06; but in
// this scenario it kept it: 20261207-021218-w1 and its control 021719-w1 had it level 8 with 60 XP before the load and
// level 9 with 15 XP after it, with both promotions, so the real check also passes in the control and is a continuity
// check, not proof of the restore; the hook case below is that proof).
// Phase 1 (Antiquity world): slot 0 gets the Legatus's unlock node and a Legatus; XP from the UI (Units.changeExperience,
// logged: the UI context may not have it, and then the setup fails); two promotions (Mobility, then Harassment). Slot 0
// ends its turns to the age end; the UI records the commander at GameAgeEnded.
// Phase 2 (Exploration world): if the civ changed, or the game kept the Legatus (its id's low 16 bits), the run does not
// apply (the whole-game Persistence suite is then the evidence, as for the Legatus of army_transition.js). Else: the
// commander made again (a Legatus) has the recorded level and the two promotions (the UI step runs on the local player's
// turn; phase 2 also calls it and waits). The transition script's CMDRESTORE record is the probe of
// Units.changeExperience there (before, after, calls); the UI's CMDPROMO record lists applied and refused promotions.
// Second case, always applicable (the engine kept the Legatus in 20261207-010701-w1 and 011116-w1): a test hook of
// ui/ca-civ-age.js (globalThis.caCommanderTestExtra) records one more commander for slot 0, a Legatus at level 2 with
// 20 XP and the same two promotions, with an id no unit has and a free plot near the capital. The load "loses" it; the
// transition script makes it again on that plot with its level and XP, and the UI applies the two promotions. Phase 2
// checks level, XP and promotions on the commander on that plot.
// Negative control: --disable-rule cmdpromo (the commander comes back at level 0 with no promotions: the test fails).
// With --set CAExpect=none the scenario expects exactly that, so the control build PASSES that form and a broken rule
// (which also gives level 0) is told apart from the control. The hook case always applies; the real path is a note
// when it does not apply (never a pass).
const me = GameContext.localPlayerID;
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "commander_promos", phase: 1, name, ok, detail }); };
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
Visibility.revealAllPlots(me);
await settle();
const TYPE = "UNIT_LEGATUS";
const PROMOS = [["DISCIPLINE_ARMY_MANEUVER", "PROMOTION_ARMY_MOBILITY"], ["DISCIPLINE_ARMY_MANEUVER", "PROMOTION_ARMY_HARASSMENT"]];
const nodes = Array.from(GameInfo.ProgressionTreeNodeUnlocks).filter((u) => u.TargetKind === "KIND_UNIT" && u.TargetType === TYPE).map((u) => u.ProgressionTreeNodeType);
let node = nodes.find((n) => caLive.hasNode(n, me)) ?? null;
for (const n of nodes) { if (node) break; if (await caLive.grantNodeAndWait(n, me)) node = n; }
expect("setup: slot 0 has the Legatus's unlock node", node != null, { nodes, node });
const home = Players.get(me).Cities.getCityIds().map((id) => Cities.get(id)).find((c) => c?.isCapital).location;
let spot = null;
for (let r = 1; r < 6 && !spot; r++) {
  for (const i of GameplayMap.getPlotIndicesInRadius(home.x, home.y, r)) {
    const p = GameplayMap.getLocationFromIndex(i);
    if (!GameplayMap.isWater(p.x, p.y) && !GameplayMap.isImpassable(p.x, p.y) && (MapUnits.getUnits(p.x, p.y)?.length ?? 0) === 0) { spot = p; break; }
  }
}
const made = spot ? await caLive.createUnitAndWait(TYPE, spot.x, spot.y) : null;
const unit = () => (made ? Units.get(made.id) : null);
expect("setup: a Legatus for slot 0", !!unit() && GameInfo.Units.lookup(unit().type)?.UnitType === TYPE, { spot, made: !!made });
// XP from the UI.
const xpApi = typeof Units.changeExperience;
const lvl0 = unit()?.Experience?.getLevel ?? null;
try { if (xpApi === "function" && unit()) Units.changeExperience(unit().id, 600); } catch (e) { /* logged below */ }
await settle();
const lvl1 = unit()?.Experience?.getLevel ?? null;
// The real path's setup is a note, not a check: the hook case does not need it.
caLive.log({ scenario: "commander_promos", phase: 1, name: "note: XP from Units.changeExperience in the UI (the real path's setup)", ok: true,
  detail: { api: xpApi, levelBefore: lvl0, levelAfter: lvl1, points: unit()?.Experience?.getStoredPromotionPoints ?? null } });
for (const [d, p] of PROMOS) {
  const args = { PromotionType: Database.makeHash(p), PromotionDisciplineType: Database.makeHash(d) };
  const can = unit() ? Game.UnitCommands.canStart(unit().id, UnitCommandTypes.PROMOTE, args, false) : null;
  if (can?.Success) Game.UnitCommands.sendRequest(unit().id, UnitCommandTypes.PROMOTE, args);
  for (let i = 0; i < 15 && !unit()?.Experience?.hasPromotion?.(d, p); i++) await settle(200);
}
const has = PROMOS.filter(([d, p]) => unit()?.Experience?.hasPromotion?.(d, p)).map(([, p]) => p);
caLive.log({ scenario: "commander_promos", phase: 1, name: "note: the real Legatus's promotions (the real path's setup)", ok: true, detail: { has } });
// The hook case: one more recorded Legatus (level 2, 20 XP, the two promotions), an id no unit has, a free plot.
let hookSpot = null;
for (let r = 2; r < 7 && !hookSpot; r++) {
  for (const i of GameplayMap.getPlotIndicesInRadius(home.x, home.y, r)) {
    const p = GameplayMap.getLocationFromIndex(i);
    if (!GameplayMap.isWater(p.x, p.y) && !GameplayMap.isImpassable(p.x, p.y) && (MapUnits.getUnits(p.x, p.y)?.length ?? 0) === 0
      && !(spot && p.x === spot.x && p.y === spot.y)) { hookSpot = p; break; }
  }
}
const ids = new Set(Players.get(me).Units.getUnitIds().map((id) => id.id & 0xFFFF));
let hookId = 0xFFFE;
while (ids.has(hookId)) hookId--;
const HOOK = { type: TYPE, id16: hookId, level: 2, xp: 20, promotions: PROMOS, x: hookSpot?.x, y: hookSpot?.y };
globalThis.caCommanderTestExtra = { [me]: [HOOK] };
expect("setup: the hook records one more Legatus (level 2, 20 XP, two promotions) on a free plot", !!hookSpot, { hook: HOOK });
// To the age end (slot 0 only ends its turns); the game then makes the transition itself.
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
const u = unit();
const before = { world: GameInfo.Ages.lookup(Game.age)?.AgeType, civ: GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType,
  id16: u ? u.id.id & 0xFFFF : null, level: u?.Experience?.getLevel ?? null, xp: u?.Experience?.experiencePoints ?? null,
  points: u?.Experience?.getStoredPromotionPoints ?? null, promotions: PROMOS.filter(([d, p]) => u?.Experience?.hasPromotion?.(d, p)), hook: HOOK,
  expectNone: (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}` === "none"; } catch (e) { return false; } })(),
  promoRetry: (() => { try { return `${Automation.getParameter("CurrentTest", "CAPromoRetry") ?? ""}` === "1"; } catch (e) { return false; } })(),
  expectCleared: (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}` === "cleared"; } catch (e) { return false; } })() };
expect("the age is at its end", left() <= 0, { turn: Game.turn, left: left() });
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((x) => x.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the next world
const me = GameContext.localPlayerID;
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok, detail }); caLive.log({ scenario: "commander_promos", phase: 2, name, ok, detail }); };
const civ = GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType;
const cmds = Players.get(me).Units.getUnitIds().map((id) => Units.get(id)).filter((x) => x?.isCommanderUnit);
const info = (x) => ({ id: x.id.id, type: GameInfo.Units.lookup(x.type)?.UnitType, level: x.Experience?.getLevel ?? null, xp: x.Experience?.experiencePoints ?? null,
  points: x.Experience?.getStoredPromotionPoints ?? null });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const hook = prev.hook ?? {};
const promosOf = (x, list) => (list ?? []).filter(([d, p]) => Units.get(x.id)?.Experience?.hasPromotion?.(d, p)).map(([, p]) => p);
const param2 = (k) => { try { return `${Automation.getParameter("CurrentTest", k) ?? ""}`; } catch (e) { return ""; } };
// CAPromoRetry=1: the first call of the session acts as if the game refused every request with no reason (the test hook
// in ui/ca-civ-age.js reads the suite parameter), as before the UI's startup (20261216-150406-w1). That call is the
// local turn's when it came first (20261216-152224-w1: the turn applied both promotions before phase 2), else the
// scenario's. The slot must stay for the next call. CAExpect=cleared (the --disable-rule promoretry build): the old
// behavior, the slot is cleared and the promotions stay lost.
const retryTest = !!prev.promoRetry || param2("CAPromoRetry") === "1";
const expectCleared = !!prev.expectCleared || param2("CAExpect") === "cleared";
if (retryTest) {
  for (let i = 0; i < 10 && !globalThis.caCmdPromoTestRefused; i++) await wait(500);
  if (!globalThis.caCmdPromoTestRefused) await globalThis.caCommanderPromotionsApply?.("scenario-first");
  const h = Players.get(me).Units.getUnitIds().map((id) => Units.get(id)).find((x) => x?.isCommanderUnit && x.location.x === hook.x && x.location.y === hook.y);
  expect("setup (CAPromoRetry): the first call was refused with no reason (test hook) and applied no promotion",
    !!globalThis.caCmdPromoTestRefused && !!h && promosOf(h, hook.promotions).length === 0,
    { hook, refusedCall: globalThis.caCmdPromoTestRefused ?? null, has: h ? promosOf(h, hook.promotions) : null });
}
// The UI step (it also runs on the local player's turn); then wait for the promotions.
await globalThis.caCommanderPromotionsApply?.("scenario");
// Case 1, the hook: the commander made again on the hook's plot.
const fromHook = cmds.find((x) => x.location.x === hook.x && x.location.y === hook.y);
expect("test (hook): a commander came back on the recorded plot", !!fromHook, { hook, commanders: cmds.map(info) });
if (fromHook && prev.expectNone) {
  // CAExpect=none (the --disable-rule cmdpromo build): the commander comes back, but without its level and promotions.
  await wait(3000);
  const r = Units.get(fromHook.id);
  expect("control (CAExpect=none): the hook's commander came back below the recorded level and without its promotions",
    (r?.Experience?.getLevel ?? 0) < hook.level && promosOf(r, hook.promotions).length === 0, { recorded: { level: hook.level }, now: info(r), has: promosOf(r, hook.promotions) });
} else if (fromHook && expectCleared) {
  await wait(3000);
  const r = Units.get(fromHook.id);
  expect("control (CAExpect=cleared): after the refused first call the second call applied nothing (the slot was cleared)",
    promosOf(r, hook.promotions).length === 0, { recorded: (hook.promotions ?? []).map(([, p]) => p), has: promosOf(r, hook.promotions) });
} else if (fromHook) {
  for (let i = 0; i < 20 && promosOf(fromHook, hook.promotions).length < (hook.promotions ?? []).length; i++) await wait(300);
  const r = Units.get(fromHook.id);
  expect("test (hook): it has the recorded level and at least the recorded XP", (r?.Experience?.getLevel ?? 0) >= hook.level
    && ((r?.Experience?.getLevel ?? 0) > hook.level || (r?.Experience?.experiencePoints ?? 0) >= hook.xp), { recorded: { level: hook.level, xp: hook.xp }, now: info(r) });
  expect("test (hook): it has the two recorded promotions (applied by the UI on the local player's turn)",
    promosOf(r, hook.promotions).length === (hook.promotions ?? []).length, { recorded: (hook.promotions ?? []).map(([, p]) => p), has: promosOf(r, hook.promotions) });
}
// Case 2, the real path, when the civ kept its civ and the real Legatus had levels: a Legatus (not the hook's) with the
// recorded level and promotions exists, kept by the game or made again. Unit ids do not survive the load
// (20261207-013548-w1: the setup Legatus had id16 3 before it and 4 after it), so it is found by its level and promotions.
// The kept Legatus's level can rise at the load (8 -> 9 in 021218-w1), hence "at least the recorded level".
if (civ !== prev.civ || !(prev.level > 0) || prev.expectNone) {
  caLive.log({ scenario: "commander_promos", phase: 2, name: "note: the real path does not apply (the civ changed, or the real Legatus had no level)", ok: true,
    detail: { civBefore: prev.civ, civ, level: prev.level } });
} else {
  for (let i = 0; i < 20 && !cmds.some((x) => x !== fromHook && promosOf(x, prev.promotions).length === (prev.promotions ?? []).length); i++) await wait(300);
  const real = cmds.filter((x) => x !== fromHook && GameInfo.Units.lookup(x.type)?.UnitType === "UNIT_LEGATUS")
    .find((x) => (Units.get(x.id)?.Experience?.getLevel ?? 0) >= prev.level && promosOf(x, prev.promotions).length === (prev.promotions ?? []).length);
  expect("test (real): a Legatus has the real one's recorded level and promotions (kept by the game or made again)", !!real,
    { recorded: { level: prev.level, promotions: (prev.promotions ?? []).map(([, p]) => p) }, commanders: cmds.map(info) });
}
return { ok: checks.every((x) => x.ok), failed: checks.filter((x) => !x.ok), checks,
  note: "Scripting.log: records.py <run> --tag CMDRESTORE; UI.log: --tag CMDPROMO" };
