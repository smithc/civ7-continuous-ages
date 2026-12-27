// Continuous Ages: shows the local civ's own age (set by its Breakthrough techs) next to the world age.
// Each civ has its own age in this mod; the game's own UI shows only the world age.
import { Options, OptionType, CategoryType } from '/core/ui/options/model-options.js';
import { InterfaceMode } from '/core/ui/interface-modes/interface-modes.js';
const GATES = [
  ["NODE_TECH_CA_MODERN_BREAKTHROUGH", "AGE_MODERN"],
  ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "AGE_EXPLORATION"],
];

function ageName(ageType) {
  const age = GameInfo.Ages.lookup(ageType);
  return age ? Locale.compose(age.Name) : ageType;
}

function civAgeType(playerId) {
  for (const [node, age] of GATES) {
    const info = GameInfo.ProgressionTreeNodes.lookup(node);
    if (info && Game.ProgressionTrees.getNodeState(playerId, info.$hash) >= ProgressionTreeNodeState.NODE_STATE_FULLY_UNLOCKED) {
      return age;
    }
  }
  return "AGE_ANTIQUITY";
}

// The civ choice at a world transition is the game's: the AI follows the game option
// AgeTransitionCivSelectionMode (set at game creation; Mirroring by default, Persistence keeps every AI
// civ), and the human chooses on the transition screen (keeping the civ is a valid choice). Tests showed
// that the AI ignores the per-player value AgeTransitionPlayerCivilization; that with every other civ
// locked it still switches, to a locked civ or a civ of another age; and that GameSetup refuses a mode
// change during a game. This logs, at the age end, each civ's age against the next age's gate and the
// choices the game offers it, for the report (a civ behind the gate that takes a new civ: the half swap).
const AGE_RANK = { AGE_ANTIQUITY: 0, AGE_EXPLORATION: 1, AGE_MODERN: 2 };
const NEXT_AGE = { AGE_ANTIQUITY: "AGE_EXPLORATION", AGE_EXPLORATION: "AGE_MODERN" };
function caTransitionCivs(source) {
  const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
  const next = NEXT_AGE[world];
  if (!next) return;
  caInventoryRecord(source);
  const mode = GameSetup.findGameParameter("AgeTransitionCivSelectionMode")?.value?.value?.toString() ?? null;
  console.warn(`[CA-CHECK][CIVMODE] ${JSON.stringify({ source, world, mode })}`);
  for (const player of Players.getAlive()) {
    if (!player.isMajor) continue;
    try {
      const own = civAgeType(player.id);
      const civ = GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType;
      // The choices the game offers (invalidReason 0: unlocked for this civ; the civ itself is valid too).
      const values = GameSetup.findPlayerParameter(player.id, "AgeTransitionPlayerCivilization")?.domain?.possibleValues ?? [];
      const valid = values.filter((v) => (v.invalidReason ?? 0) == 0).map((v) => v.value?.toString())
        .filter((v) => v && v !== "RANDOM").map((v) => v.replace("CIVILIZATION_", ""));
      console.warn(`[CA-CHECK][CIVCHOICE] ${JSON.stringify({ source, world, next, id: player.id, human: player.isHuman,
        civ, own, behind: AGE_RANK[own] < AGE_RANK[next], valid })}`);
    } catch (e) {
      console.warn(`[CA-CHECK][ERROR] civ choice, player ${player.id}: ${e}`);
    }
  }
}
globalThis.caTransitionCivs = caTransitionCivs;

// The unit inventory: at the age end, each player's units per type go into hidden narrative tags
// (NARRATIVE_TAG_CA_INV_<unit type without UNIT_>, rows that build_mod.py adds in every world; the engine carries
// narrative tag points across the load). The transition script reads them and makes the units that the load lost, also
// a unit that left no shadow. Left out, as the game removes them by design: types that this world does not keep (not in
// Unit_TransitionRetains: rule 2m's religious units before the Modern world), great people (U-GREAT-PERSON) and Plague
// Physicians (U-CRISIS-UNIT). Single player only: the write changes the game state from this UI, which in a multiplayer
// game each client would do on its own (a desync); there the transition script uses its shadow plan. A scenario turns
// the write off with globalThis.caInventoryOff (the probe's control). caInventoryRecord is the one entry point (called
// from caTransitionCivs: at GameAgeEnded, and in automation before the transition starts), so that the writer can be
// replaced by another (for example a gameplay script) without other changes.
const CA_INV_PREFIX = "NARRATIVE_TAG_CA_INV_";
const CA_INV_STAMP = "NARRATIVE_TAG_CA_INVSTAMP";
const CA_INV_SKIP_TAGS = { UNIT_CLASS_GREATPERSON: "greatPerson", UNIT_CLASS_PHYSICIAN: "crisis" };
function caInventoryRecord(source) {
  let world = null, ctx = null;
  try {
    world = GameInfo.Ages.lookup(Game.age)?.AgeType;
    const why = globalThis.caInventoryOff === true ? "off (scenario control)"
      : Configuration.getGame()?.isAnyMultiplayer ? "multiplayer" : null;
    if (why) {
      console.warn(`[CA-CHECK][INVREC] ${JSON.stringify({ source, world, written: false, why })}`);
      return;
    }
    const skipTag = new Map();
    for (const t of GameInfo.TypeTags) if (CA_INV_SKIP_TAGS[t.Tag]) skipTag.set(t.Type, CA_INV_SKIP_TAGS[t.Tag]);
    ctx = { source, world, stampValue: AGE_RANK[world] + 1, skipTag,
      rows: new Set(Array.from(GameInfo.NarrativeTags).map((r) => r.NarrativeTagType).filter((t) => t.startsWith(CA_INV_PREFIX))),
      retained: new Set(Array.from(GameInfo.Unit_TransitionRetains).map((r) => r.UnitType)),
      cmdRows: Array.from(GameInfo.NarrativeTags).some((r) => r.NarrativeTagType === caCmdTag(0, "A")) };
    // Without the tag rows (the base-game control build loads this script but not the mod's data) nothing is written:
    // a change to a narrative tag that the database does not have crashed the game at the age end (20261215-123843-w1,
    // 124339-w1 and 125151-w1: an access violation in the engine, no record after GameAgeEnded).
    if (ctx.rows.size === 0 || !Array.from(GameInfo.NarrativeTags).some((r) => r.NarrativeTagType === CA_INV_STAMP)) {
      console.warn(`[CA-CHECK][INVREC] ${JSON.stringify({ source, world, written: false, why: "no tag rows in the database" })}`);
      return;
    }
  } catch (e) {
    console.warn(`[CA-CHECK][ERROR] unit inventory: ${e}`);
    return;
  }
  // One player's error does not stop the record of the others.
  for (const player of Players.getAlive()) {
    if (player.isIndependent) continue;
    try {
      caInventoryWritePlayer(player, ctx);
    } catch (e) {
      console.warn(`[CA-CHECK][INVREC] ${JSON.stringify({ source, world, id: player.id, major: !!player.isMajor, written: false, why: `error ${e}` })}`);
    }
  }
}
function caInventoryWritePlayer(player, ctx) {
  const { source, world, stampValue, rows, retained, skipTag } = ctx;
  const identity = player.Identity;
  if (typeof identity?.changeNarrativeTagPoints != "function" || typeof identity?.getNarrativeTagPoints != "function") {
    console.warn(`[CA-CHECK][INVREC] ${JSON.stringify({ source, world, id: player.id, major: !!player.isMajor, written: false, why: "no Identity tag calls" })}`);
    return;
  }
  const counts = new Map();
  const skipped = {};
  let units = 0;
  for (const id of player.Units?.getUnitIds() ?? []) {
    const type = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;
    if (!type) continue;
    units++;
    const tag = `${CA_INV_PREFIX}${type.replace(/^UNIT_/, "")}`;
    const skip = !retained.has(type) ? "notRetained" : skipTag.get(type) ?? (rows.has(tag) ? null : "noTagRow");
    if (skip) { skipped[skip] = (skipped[skip] ?? 0) + 1; continue; }
    counts.set(tag, (counts.get(tag) ?? 0) + 1);
  }
  // CA_TEST_HOOK_BEGIN (build_mod.py removes this block from a build without --checks: the player's build has no hook)
  // Test hook (scenarios/inventory_restore.js): units added to the record that the player does not have, as if the load
  // had lost them with no shadow.
  const extra = globalThis.caInventoryTestExtra?.[player.id] ?? {};
  for (const [type, n] of Object.entries(extra)) {
    const tag = `${CA_INV_PREFIX}${`${type}`.replace(/^UNIT_/, "")}`;
    if (rows.has(tag)) counts.set(tag, (counts.get(tag) ?? 0) + n);
  }
  // Test hook (scenarios/commander_promos.js): commanders added to the record (caCommanderSlotValues adds their slots).
  for (const c of globalThis.caCommanderTestExtra?.[player.id] ?? []) {
    const tag = `${CA_INV_PREFIX}${`${c.type}`.replace(/^UNIT_/, "")}`;
    if (rows.has(tag)) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  }
  // CA_TEST_HOOK_END
  // Every row is set (also to 0), so no count of an earlier record stays.
  let wrong = 0;
  const set = (tag, want) => {
    const h = Database.makeHash(tag);
    const now = identity.getNarrativeTagPoints(h) ?? 0;
    if (now != want) identity.changeNarrativeTagPoints(h, want - now);
    if ((identity.getNarrativeTagPoints(h) ?? 0) != want) wrong++;
  };
  for (const tag of rows) set(tag, counts.get(tag) ?? 0);
  // The unique commanders' level, XP and promotions (caCommanderSlotValues), so that a commander the load loses comes
  // back with them.
  let commanders = 0;
  if (ctx.cmdRows) for (const [tag, v, used] of caCommanderSlotValues(player)) { set(tag, v); if (used && tag.endsWith("_A")) commanders++; }
  // The stamp makes the record valid for the next load; a record with a wrong count gets stamp 0 (not used: the shadow
  // plan decides for this player).
  set(CA_INV_STAMP, wrong == 0 ? stampValue : 0);
  const recorded = [...counts.values()].reduce((a, b) => a + b, 0);
  console.warn(`[CA-CHECK][INVREC] ${JSON.stringify({ source, world, id: player.id, major: !!player.isMajor, written: wrong == 0, wrong,
    why: wrong == 0 ? null : "counts did not read back: stamp 0", stamp: wrong == 0 ? stampValue : 0, units, recorded, types: counts.size,
    commanders, skipped })}`);
}
globalThis.caInventoryRecord = caInventoryRecord;

// Commander promotions: a unique commander that the load removes (U-UNIQUE-COMMANDER; for a civ that keeps its civ at
// almost every load) comes back with its level, XP and promotions. Record (here, at the age end, with the inventory):
// up to 8 slots per player, 5 narrative tags each (NARRATIVE_TAG_CA_CMD<k>_<A..E>; a tag holds 0 to 8,388,607):
// A = unit id low 16 bits | naval << 16 | valid << 17 | ("to promote" << 18, set by the transition script) | type << 19
// (CA_CMD_TYPES index + 1; unit ids do not survive the load, so the transition script matches kept commanders to slots
// by type, level, promotions, XP and plot, not by the id; the id is used only after the load, for "to promote");
// B = promotion bits 0-22; C = promotion bits 23-34 (bits 0-11) | level << 12 | stored points << 18 | commendations << 21;
// D = XP inside the level; E = plot index + 1. The bit of a promotion is its place in caPromoList (the promotion tables
// are the same in every world). The transition script gives a restored commander its level and XP back
// (Units.changeExperience); on the local player's turn caCommanderPromotionsApply spends the points on the recorded
// promotions (prerequisites first); an AI spends them itself. Single player only, as the inventory.
const CA_CMD_SLOTS = 8;
// The same list as CA_CMD_TYPES in the transition script (build_test1.py); a new type goes at the end of both.
const CA_CMD_TYPES = ["UNIT_HAZARAPATIS", "UNIT_LEGATUS", "UNIT_TURTANU", "UNIT_BALIK", "UNIT_NOYAN", "UNIT_BUCCANEER", "UNIT_OTTRU",
  "UNIT_BYEONGSA", "UNIT_MWAMI", "UNIT_SOLTAN"];
function caCmdTag(k, c) { return `NARRATIVE_TAG_CA_CMD${k}_${c}`; }
// The ordered (discipline, promotion) list of a promotion class: the record's bit order.
const caPromoLists = new Map();
function caPromoList(promotionClass) {
  if (!caPromoLists.has(promotionClass)) {
    const disc = new Set(Array.from(GameInfo.UnitPromotionClassSets).filter((r) => r.PromotionClassType === promotionClass).map((r) => r.UnitPromotionDisciplineType));
    const seen = new Set(), out = [];
    for (const r of GameInfo.UnitPromotionDisciplineDetails) {
      const k = `${r.UnitPromotionDisciplineType}|${r.UnitPromotionType}`;
      if (disc.has(r.UnitPromotionDisciplineType) && !seen.has(k)) { seen.add(k); out.push({ d: r.UnitPromotionDisciplineType, p: r.UnitPromotionType }); }
    }
    caPromoLists.set(promotionClass, out);
  }
  return caPromoLists.get(promotionClass);
}
// A unique commander: a commander type with a UnitReplaces row (to the Army or Fleet Commander). Base commanders were
// never lost (0 of 2,722 player transitions in the records of 2026-12-06).
function caUniqueCommander(unit) {
  const type = GameInfo.Units.lookup(unit?.type)?.UnitType;
  return !!unit?.isCommanderUnit && Array.from(GameInfo.UnitReplaces).some((r) => r.CivUniqueUnitType === type);
}
// [tag, value, used] for the 40 tags of a player (unused slots 0).
function caCommanderSlotValues(player) {
  const width = GameplayMap.getGridWidth();
  const slot = (id16, info, has, level, points, comm, xp, loc) => {
    let lo = 0, hi = 0;
    caPromoList(info?.PromotionClass).forEach((e, i) => {
      if (!has(e)) return;
      if (i < 23) lo += 2 ** i; else if (i < 35) hi += 2 ** (i - 23);
    });
    const naval = info?.Domain === "DOMAIN_SEA" ? 1 : 0;
    const plot = loc && loc.x >= 0 ? loc.y * width + loc.x + 1 : 0;
    const typeIndex = CA_CMD_TYPES.indexOf(info?.UnitType) + 1;
    return [id16 + naval * 2 ** 16 + 2 ** 17 + typeIndex * 2 ** 19, lo, hi + Math.min(63, level) * 2 ** 12 + Math.min(7, points) * 2 ** 18 + Math.min(3, comm) * 2 ** 21,
      Math.min(8388607, Math.max(0, xp)), plot];
  };
  const slots = (player.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter(caUniqueCommander)
    .sort((a, b) => (a.id.id & 0xFFFF) - (b.id.id & 0xFFFF))
    .map((u) => slot(u.id.id & 0xFFFF, GameInfo.Units.lookup(u.type), (e) => !!u.Experience?.hasPromotion?.(e.d, e.p), u.Experience?.getLevel ?? 0,
      u.Experience?.getStoredPromotionPoints ?? 0, u.Experience?.getStoredCommendations ?? 0, u.Experience?.experiencePoints ?? 0, u.location));
  // CA_TEST_HOOK_BEGIN (removed from a build without --checks)
  // Test hook (scenarios/commander_promos.js): a commander the player does not have, so that the load "loses" it:
  // {type, id16, level, xp, promotions: [[discipline, promotion], ...], x, y}.
  for (const c of globalThis.caCommanderTestExtra?.[player.id] ?? []) {
    slots.push(slot(c.id16 ?? 0xFFFE, GameInfo.Units.lookup(c.type), (e) => (c.promotions ?? []).some(([d, p]) => d === e.d && p === e.p),
      c.level ?? 0, c.points ?? 0, 0, c.xp ?? 0, { x: c.x, y: c.y }));
  }
  // CA_TEST_HOOK_END
  const out = [];
  for (let k = 0; k < CA_CMD_SLOTS; k++) {
    const vals = slots[k] ?? [0, 0, 0, 0, 0];
    "ABCDE".split("").forEach((c, i) => out.push([caCmdTag(k, c), vals[i], !!slots[k]]));
  }
  return out;
}
// On the local player's turn after a load: the recorded promotions of each commander that the transition script made
// again (slot flag "to promote"), prerequisites first, commendations last; one request at a time (the game applies it a
// moment later). A promotion the unit already has (a free one: Hazarapatis's Initiative) is skipped; one the game refuses
// (a prerequisite, no point left: the player spent them first) is logged with its reasons. The slot is then cleared.
// Not before the game UI's startup: the game refused every request with no reason before it, and the slot was cleared,
// so the promotions were lost for good (regression 20261216-135323, run 150406-w1: the call came 1 s before the
// startup). The call waits for the startup (up to 2 minutes), and a request refused with no reason keeps its slot for
// the next local turn (g_caCmdPromoRetry; false only in the negative-control build --disable-rule promoretry). A slot
// is kept at most CA_CMD_KEEP_MAX times in a session, then cleared: a refusal that lasted would otherwise try the
// recorded promotions again on every turn, with points that the player earned later (review of 0.10.0).
var g_caCmdPromoRetry = true; // CA_CMD_PROMO_RETRY
const CA_CMD_KEEP_MAX = 3;
const caCmdKept = new Map(); // slot -> times kept in this session
let caCmdBusy = false;
async function caCommanderPromotionsApply(source, tries = 0) {
  if (caCmdBusy) return;
  if (g_caCmdPromoRetry && InterfaceMode.getCurrent() === "INTERFACEMODE_UNSET") {
    if (tries < 120) setTimeout(() => caCommanderPromotionsApply(source, tries + 1), 1000);
    return;
  }
  caCmdBusy = true;
  let refuseAll = false;
  // CA_TEST_HOOK_BEGIN (build_mod.py removes this block from a build without --checks)
  // Test hook (scenarios/commander_promos.js, suite parameter CAPromoRetry=1): the first call of the session, from the
  // local turn or from the scenario, acts as if the game refused every request with no reason, as before the UI's
  // startup. globalThis.caCmdPromoTestRefused names the source of that call.
  const retryTest = (() => { try { return `${Automation.getParameter("CurrentTest", "CAPromoRetry") ?? ""}` === "1"; } catch (e) { return false; } })();
  if (retryTest && !globalThis.caCmdPromoTestRefused) { refuseAll = true; globalThis.caCmdPromoTestRefused = source; }
  // CA_TEST_HOOK_END
  try {
    if (Configuration.getGame()?.isAnyMultiplayer) return;
    const me = GameContext.localPlayerID;
    const player = Players.get(me);
    const identity = player?.Identity;
    if (typeof identity?.getNarrativeTagPoints !== "function" || typeof identity?.changeNarrativeTagPoints !== "function") return;
    const get = (t) => identity.getNarrativeTagPoints(Database.makeHash(t)) ?? 0;
    const clear = (k) => { for (const c of "ABCDE") { const h = Database.makeHash(caCmdTag(k, c)); const v = identity.getNarrativeTagPoints(h); if (v) identity.changeNarrativeTagPoints(h, -v); } };
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    for (let k = 0; k < CA_CMD_SLOTS; k++) {
      const a = get(caCmdTag(k, "A"));
      if (!(Math.floor(a / 2 ** 17) & 1) || !(Math.floor(a / 2 ** 18) & 1)) continue;
      const id16 = a % 2 ** 16, b = get(caCmdTag(k, "B")), c = get(caCmdTag(k, "C"));
      const rec = { source, id: me, slot: k, unit: id16, applied: [], had: [], refused: [] };
      const unit = (player.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).find((u) => u?.isCommanderUnit && (u.id.id & 0xFFFF) === id16);
      if (!unit) {
        rec.why = "no commander with that id";
        console.warn(`[CA-CHECK][CMDPROMO] ${JSON.stringify(rec)}`);
        clear(k);
        continue;
      }
      rec.type = GameInfo.Units.lookup(unit.type)?.UnitType;
      const list = caPromoList(GameInfo.Units.lookup(unit.type)?.PromotionClass);
      const want = list.filter((e, i) => (i < 23 ? Math.floor(b / 2 ** i) & 1 : i < 35 ? Math.floor((c % 2 ** 12) / 2 ** (i - 23)) & 1 : 0));
      // Prerequisites first (a promotion with several prerequisite rows needs one of them), commendations last.
      const prereqs = (e) => Array.from(GameInfo.UnitPromotionDisciplineDetails)
        .filter((r) => r.UnitPromotionDisciplineType === e.d && r.UnitPromotionType === e.p && r.PrereqUnitPromotion).map((r) => r.PrereqUnitPromotion);
      const order = [], done = new Set(list.filter((e) => unit.Experience?.hasPromotion?.(e.d, e.p)).map((e) => e.p));
      let left = want.filter((e) => !/COMMENDATION/.test(e.d));
      while (left.length) {
        const next = left.filter((e) => { const p = prereqs(e); return p.length === 0 || p.some((x) => done.has(x) || order.some((o) => o.p === x)); });
        if (next.length === 0) { order.push(...left); break; }
        order.push(...next);
        left = left.filter((e) => !next.includes(e));
      }
      order.push(...want.filter((e) => /COMMENDATION/.test(e.d)));
      for (const e of order) {
        if (unit.Experience?.hasPromotion?.(e.d, e.p)) { rec.had.push(e.p.replace("PROMOTION_", "")); continue; }
        const args = { PromotionType: Database.makeHash(e.p), PromotionDisciplineType: Database.makeHash(e.d) };
        const can = refuseAll ? { Success: false, FailureReasons: [] } : Game.UnitCommands.canStart(unit.id, UnitCommandTypes.PROMOTE, args, false);
        if (!can?.Success) { rec.refused.push({ p: e.p.replace("PROMOTION_", ""), why: (can?.FailureReasons ?? []).slice(0, 2), noReason: (can?.FailureReasons ?? []).length === 0 }); continue; }
        Game.UnitCommands.sendRequest(unit.id, UnitCommandTypes.PROMOTE, args);
        for (let i = 0; i < 15 && !Units.get(unit.id)?.Experience?.hasPromotion?.(e.d, e.p); i++) await wait(200);
        if (Units.get(unit.id)?.Experience?.hasPromotion?.(e.d, e.p)) rec.applied.push(e.p.replace("PROMOTION_", ""));
        else rec.refused.push({ p: e.p.replace("PROMOTION_", ""), why: ["no effect after the request"] });
      }
      rec.recordedLevel = Math.floor(c / 2 ** 12) % 64;
      rec.level = Units.get(unit.id)?.Experience?.getLevel ?? null;
      rec.pointsLeft = Units.get(unit.id)?.Experience?.getStoredPromotionPoints ?? null;
      rec.kept = g_caCmdPromoRetry && rec.refused.some((r) => r.noReason) && (caCmdKept.get(k) ?? 0) < CA_CMD_KEEP_MAX;
      if (rec.kept) { caCmdKept.set(k, (caCmdKept.get(k) ?? 0) + 1); rec.keptTimes = caCmdKept.get(k); }
      rec.tries = tries;
      console.warn(`[CA-CHECK][CMDPROMO] ${JSON.stringify(rec)}`);
      if (!rec.kept) clear(k);
    }
  } catch (e) {
    console.warn(`[CA-CHECK][ERROR] commander promotions: ${e}`);
  } finally {
    caCmdBusy = false;
  }
}
globalThis.caCommanderPromotionsApply = caCommanderPromotionsApply;

// Rule 2t for the Squadron Commander: it takes aircraft only after its order "establish base", and a world load ends that
// state. The transition script leaves its aircraft on its plot. On the local player's first turn, the commander gets the
// game's own order to establish its base on the nearest free plot (the game refuses the commander's own plot and one with
// units), in the player's territory if possible, and then each aircraft the order to rebase into it. Not before the game
// UI's startup (as the promotions above). A base that did not happen (a screen of the new age can be open) is tried again
// every 5 s of the first turn: at the end of the turn the game moves aircraft on a plot into another commander, or removes
// them when none has room (20261227-135912-w1).
let caSquadronBusy = false;
var g_caSquadronRebase = true; // CA_SQUADRON_REBASE
async function caSquadronRebase(source, tries = 0, attempt = 1) {
  if (!g_caSquadronRebase || caSquadronBusy || Game.turn !== 1) return;
  if (InterfaceMode.getCurrent() === "INTERFACEMODE_UNSET") {
    if (tries < 120) setTimeout(() => caSquadronRebase(source, tries + 1), 1000);
    return;
  }
  caSquadronBusy = true;
  try {
    const me = GameContext.localPlayerID;
    const units = () => (Players.get(me)?.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter(Boolean);
    const isAir = (u) => GameInfo.Units.lookup(u.type)?.Domain === "DOMAIN_AIR";
    const looseAt = (p) => units().filter((u) => !u.isCommanderUnit && isAir(u) && u.location.x === p.x && u.location.y === p.y);
    const until = async (test) => { for (let i = 0; i < 25 && !test(); i++) await new Promise((r) => setTimeout(r, 200)); return test(); };
    const rec = { source, id: me, tries, attempt, bases: [], moved: [], refused: [] };
    for (const cmd of units().filter((u) => u.isSquadronCommander && isAir(u))) {
      const from = { x: cmd.location.x, y: cmd.location.y };
      const planes = looseAt(from);
      if (!planes.length) continue;
      const base = Game.UnitOperations.canStart(cmd.id, "UNITOPERATION_ESTABLISH_BASE", {}, false);
      const nearest = g_caSquadronRebase === "far" ? 2 : 1;
      const rank = (p) => GameplayMap.getPlotDistance(p.x, p.y, from.x, from.y) + (GameplayMap.getOwner(p.x, p.y) === me ? 0 : 0.5);
      const plot = (base?.Plots ?? []).map((i) => GameplayMap.getLocationFromIndex(i))
        .filter((p) => rank(p) >= nearest && !(MapUnits.getUnits(p.x, p.y)?.length)).sort((a, b) => rank(a) - rank(b))[0];
      const to = plot ? { X: plot.x, Y: plot.y } : null;
      if (to) Game.UnitOperations.sendRequest(cmd.id, "UNITOPERATION_ESTABLISH_BASE", to);
      const there = to && await until(() => { const c = Units.get(cmd.id); return c?.location.x === to.X && c?.location.y === to.Y; });
      rec.bases.push({ from, to, ok: !!there, why: (base?.FailureReasons ?? []).slice(0, 2) });
      if (!there) continue;
      for (const u of planes) {
        const army = Armies.get(cmd.armyId);
        if (!army || army.unitCount >= army.combatUnitCapacity) break;
        const type = GameInfo.Units.lookup(u.type)?.UnitType;
        const can = Game.UnitOperations.canStart(u.id, "UNITOPERATION_REBASE", to, false);
        if (can?.Success) Game.UnitOperations.sendRequest(u.id, "UNITOPERATION_REBASE", to);
        // A unit in an army is on no plot (its x is below 0).
        if (can?.Success && await until(() => (Units.get(u.id)?.location.x ?? 0) < 0)) rec.moved.push(type);
        else rec.refused.push({ type, can: !!can?.Success, why: (can?.FailureReasons ?? []).slice(0, 2) });
      }
    }
    const again = rec.bases.some((b) => !b.ok && looseAt(b.from).length > 0);
    if (rec.bases.length && (attempt === 1 || !again)) console.warn(`[CA-CHECK][SQUADRON] ${JSON.stringify(rec)}`);
    if (again) setTimeout(() => caSquadronRebase("again", 0, attempt + 1), 5000);
  } catch (e) {
    console.warn(`[CA-CHECK][ERROR] squadron rebase: ${e}`);
  } finally {
    caSquadronBusy = false;
  }
}

// The banner's position: an option in Options > Interface (a player report of 2026-11-19: the banner covered the
// banner of another mod). The choice is kept in the UI's local storage, which the game keeps across sessions.
const BANNER_KEY = "continuous-ages.banner-position";
const BANNER_POSITIONS = [
  { key: "top-center", label: "LOC_CA_BANNER_TOP_CENTER", css: { top: "0.4rem", left: "50%", transform: "translateX(-50%)" } },
  { key: "top-center-lower", label: "LOC_CA_BANNER_TOP_CENTER_LOWER", css: { top: "4.5rem", left: "50%", transform: "translateX(-50%)" } },
  { key: "top-left", label: "LOC_CA_BANNER_TOP_LEFT", css: { top: "4.5rem", left: "0.6rem" } },
  { key: "top-right", label: "LOC_CA_BANNER_TOP_RIGHT", css: { top: "4.5rem", right: "0.6rem" } },
  { key: "bottom-left", label: "LOC_CA_BANNER_BOTTOM_LEFT", css: { bottom: "0.4rem", left: "0.6rem" } },
  { key: "bottom-center", label: "LOC_CA_BANNER_BOTTOM_CENTER", css: { bottom: "0.4rem", left: "50%", transform: "translateX(-50%)" } },
  { key: "bottom-right", label: "LOC_CA_BANNER_BOTTOM_RIGHT", css: { bottom: "0.4rem", right: "0.6rem" } },
  { key: "hidden", label: "LOC_CA_BANNER_HIDDEN", css: null },
];
function bannerPosition() {
  let key = null;
  try { key = localStorage.getItem(BANNER_KEY); } catch (e) { /* no storage: the default */ }
  return BANNER_POSITIONS.find((p) => p.key === key) ?? BANNER_POSITIONS[0];
}
function setBannerPosition(key) {
  try { localStorage.setItem(BANNER_KEY, key); } catch (e) { console.warn(`[CA-CHECK][ERROR] banner position not stored: ${e}`); }
  console.warn(`[CA-CHECK][UI] age banner position: ${key}`);
  update();
}
function placeBanner() {
  const pos = bannerPosition();
  if (!banner) return pos;
  for (const side of ["top", "bottom", "left", "right", "transform"]) banner.style[side] = "";
  if (pos.css) for (const [k, v] of Object.entries(pos.css)) banner.style[k] = v;
  return pos;
}
globalThis.caBanner = { positions: BANNER_POSITIONS.map((p) => p.key), get: () => bannerPosition().key, set: setBannerPosition,
  element: () => banner };
try {
  Options.addInitCallback(() => {
    Options.addOption({
      category: CategoryType.Interface,
      group: "continuous_ages",
      type: OptionType.Dropdown,
      id: "option-ca-banner-position",
      label: "LOC_CA_OPTION_BANNER_POSITION",
      description: "LOC_CA_OPTION_BANNER_POSITION_DESCRIPTION",
      dropdownItems: BANNER_POSITIONS.map((p) => ({ label: p.label })),
      initListener: (info) => {
        info.currentValue = info.originalValue = BANNER_POSITIONS.indexOf(bannerPosition());
        info.selectedItemIndex = info.currentValue;
      },
      // The banner moves at once (a preview). Cancel calls restoreListener, which puts back the value the screen opened
      // with; Options.restore() calls initListener after it.
      updateListener: (info, value) => {
        info.currentValue = value;
        setBannerPosition(BANNER_POSITIONS[value]?.key ?? BANNER_POSITIONS[0].key);
      },
      restoreListener: (info) => {
        setBannerPosition(BANNER_POSITIONS[info.originalValue]?.key ?? BANNER_POSITIONS[0].key);
      },
    });
  });
} catch (e) {
  console.warn(`[CA-CHECK][ERROR] banner position option not added: ${e}`);
}

let banner = null;
let lastText = null;
function update() {
  try {
    const id = GameContext.localPlayerID;
    if (id == null || id < 0 || !Players.get(id)?.isMajor) {
      if (banner) banner.style.display = "none";
      if (lastText !== "hidden") console.warn(`[CA-CHECK][UI] civ age banner hidden (local player ${id})`);
      lastText = "hidden";
      return;
    }
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "ca-civ-age";
      banner.style.cssText = "position:absolute; z-index:10;" +
        "padding:0.15rem 0.8rem; font-size:0.9rem; color:#f0e6c8; background-color:rgba(20,16,10,0.75);" +
        "border:1px solid rgba(200,170,110,0.6); border-radius:0.3rem; pointer-events:none;";
      document.body.appendChild(banner);
    }
    const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
    const own = civAgeType(id);
    banner.textContent = `${Locale.compose("LOC_CA_YOUR_AGE")}: ${ageName(own)} · ${Locale.compose("LOC_CA_WORLD_AGE")}: ${ageName(world)}`;
    const pos = placeBanner();
    banner.style.display = pos.css ? "block" : "none";
    if (banner.textContent !== lastText) console.warn(`[CA-CHECK][UI] civ age banner, player ${id}: ${banner.textContent}`);
    lastText = banner.textContent;
  } catch (e) {
    console.warn(`[CA-CHECK][ERROR] civ age banner: ${e}`);
  }
}

engine.whenReady.then(() => {
  engine.on("TurnBegin", update);
  engine.on("LocalPlayerChanged", update);
  engine.on("GameAgeEnded", () => caTransitionCivs("age-ended"));
  engine.on("PlayerTurnActivated", (data) => {
    if (data?.player != GameContext.localPlayerID) return;
    caCommanderPromotionsApply("turn");
    caSquadronRebase("turn");
  });
  setInterval(update, 3000);
  update();
});
