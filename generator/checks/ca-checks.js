// Continuous Ages: in-game checks for test builds (generator --checks).
// Writes short "[CA-CHECK]" lines to UI.log (console.warn; console.log output is not kept,
// and UI.log cuts lines at about 1000 characters). iterate.py reads them after a run.
//   [CA-CHECK][SNAPSHOT] {"turn","age","ageProgress","ageMax"}      every SNAPSHOT_EVERY turns
//   [CA-CHECK][PLAYER] {"age","turn","id","civAge","civ","gate",...} one line per major civ
//   [CA-CHECK][STATE] {"age","turn","id","civAge","gold","techs",...} values a transition could reset
//   [CA-CHECK][BUILD] {"turn","id","ok","needUnlock","noPlot",...}   capital: can it build Exploration buildings?
//   [CA-CHECK][CIVICGATE] {"turn","id","gates","control","open","stuck","leak"} later-age civics: may the civ research them?
//   [CA-CHECK][TECHGATE] {"turn","id","gates","control","current","open","stuck","leak"} later-age techs: the same for techs
//   [CA-CHECK][REPLACE] {"turn","id","uu","base","gate","buildUnit",...} rule 2i: a locked unique unit does not block its base unit
//   [CA-CHECK][BANK] {"turn","id","culture","science"} hidden yield that no node takes (a growing bank = a dead end in a tree)
//   [CA-CHECK][FAIL] ...    a rule of the design was broken
//   [CA-CHECK][ERROR] ...   the check itself failed

const SNAPSHOT_EVERY = 5;
const BUILD_CHECK_EVERY = 20;
const GATE_CHECK_EVERY = 10;
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH";
const MO_GATE = "NODE_TECH_CA_MODERN_BREAKTHROUGH";
// The civic tree's own Breakthroughs (researched with culture): they open the later-age civics.
const CIVIC_GATE = { EX: "NODE_CIVIC_CA_EXPLORATION_BREAKTHROUGH", MO: "NODE_CIVIC_CA_MODERN_BREAKTHROUGH" };
const OCEAN_TECH = "NODE_TECH_EX_SHIPBUILDING"; // removes the deep-ocean obstacle (MOD_TECH_EX_NO_OCEAN_OBSTACLE)
// Ocean travel itself (MOD_TECH_OCEAN_TRAVEL) comes with the gate: the civ's own Exploration baseline.

let lastTurnChecked = -1;
let firstCheckAfterLoad = false;

// Rule 2i: [unique unit, base unit, trait, age] of each unique unit that waits for its Breakthrough but
// replaces a base unit of an earlier age. build_mod.py --checks writes the list into this line.
const CA_REPLACE_GAPS = []; // CA_REPLACE_GAPS (filled by build_mod.py)
// A probe build (build_mod.py --probe NAME): {name, items: [{id, unit, fromTurn}]}. Each turn the local player's
// capital answers for each probed unit ([CA-CHECK][PROBE]); observe the local player (iterate.py --observe 0),
// since the UI's queries answer reliably only for the observed player.
const CA_PROBE = null; // CA_PROBE (filled by build_mod.py --probe)
globalThis.caReplaceGaps = CA_REPLACE_GAPS; // for live scenarios (scenarios/rule_2i.js)
// Rule 2k: {project: [world ages whose own data defines it]} of the projects that feed a world system (victory points,
// a legacy path). build_mod.py --checks writes the map into this line.
const CA_WORLD_PROJECTS = {}; // CA_WORLD_PROJECTS (filled by build_mod.py)
globalThis.caWorldProjects = CA_WORLD_PROJECTS; // for live scenarios (scenarios/world_projects.js)
// Rule 2n: {world age: [{node, modifier, depth, top, effect, kind, low, high, amount, alone}]} of the modifier unlock rows
// below their node's highest depth. "high" is the copy of the hidden row one depth above. kind "switch": the row still
// names "modifier". kind "additive": the row names "low", a copy that stops at the next depth. Both are null in the
// negative control (--disable-rule mastery). kind "once" (a grant), "text" and "carried" (the settlement cap: the engine
// keeps the value) rows are left. "alone": no other modifier unlock of the node has the same effect. build_mod.py --checks
// writes the map into this line.
const CA_MASTERY_SPLIT = {}; // CA_MASTERY_SPLIT (filled by build_mod.py)
globalThis.caMasterySplit = CA_MASTERY_SPLIT; // for live scenarios (scenarios/mastery_census.js)

// Exploration constructibles, found by the Exploration tech or civic that unlocks them
// (their Age column is set to the world age by the generator, so Age cannot tell).
const EX_CONSTRUCTIBLES = new Set();
for (const u of GameInfo.ProgressionTreeNodeUnlocks) {
  if (u.TargetKind === "KIND_CONSTRUCTIBLE" &&
      (u.ProgressionTreeNodeType.startsWith("NODE_TECH_EX_") || u.ProgressionTreeNodeType.startsWith("NODE_CIVIC_EX_"))) {
    EX_CONSTRUCTIBLES.add(u.TargetType);
  }
}

function log(kind, text) {
  console.warn(`[CA-CHECK][${kind}] ${text}`);
}

// A node counts as done at depth 1, as its unlocks and its children need. NODE_STATE_UNLOCKED is depth 1
// with the mastery still open (the tree screen lets the civ go on), and a mastery in progress shows
// IN_PROGRESS. Counting only FULLY_UNLOCKED missed such nodes (gotcha review of 2026-10-29: Qajar's
// Natural History at depth 1 of 2 counted as not done).
function nodeDone(playerId, hash) {
  const S = ProgressionTreeNodeState;
  const s = Game.ProgressionTrees.getNodeState(playerId, hash);
  if (s >= S.NODE_STATE_FULLY_UNLOCKED || s === S.NODE_STATE_UNLOCKED) return true;
  return s === S.NODE_STATE_IN_PROGRESS && (Game.ProgressionTrees.getNode(playerId, hash)?.depthUnlocked ?? 0) >= 1;
}

function hasNode(playerId, type) {
  const hash = GameInfo.ProgressionTreeNodes.lookup(type)?.$hash;
  if (hash === undefined) return false;
  return nodeDone(playerId, hash);
}

function completedNodes(playerId, prefix) {
  const out = [];
  for (const node of GameInfo.ProgressionTreeNodes) {
    if (node.ProgressionTreeNodeType.startsWith(prefix) && nodeDone(playerId, node.$hash)) {
      out.push(node.ProgressionTreeNodeType.replace(/^NODE_(TECH|CIVIC)_/, ""));
    }
  }
  return out;
}
function explorationTechs(playerId, prefix = "NODE_TECH_EX_") {
  return completedNodes(playerId, prefix).length;
}

function explorationBuildings(player) {
  const found = [];
  for (const cityId of player.Cities?.getCityIds() ?? []) {
    for (const id of Cities.get(cityId)?.Constructibles?.getIds() ?? []) {
      const constructible = Constructibles.getByComponentID(id);
      const def = constructible ? GameInfo.Constructibles.lookup(constructible.type) : null;
      if (def && EX_CONSTRUCTIBLES.has(def.ConstructibleType)) found.push(def.ConstructibleType);
    }
  }
  return found;
}

// Units that the base game lets enter deep ocean in Antiquity: Tonga's Tehina (DLC tonga, the modifier
// AGE_ANTIQUITY_MOD_OCEAN_TERRAIN_INVALID_NOT_TEHINA). They are not a leak of a civ behind its gate.
const AQ_DEEP_OCEAN_UNITS = new Set(["UNIT_TEHINA"]);
function oceanUnits(player, oceanIndex) {
  const units = [];
  for (const unitId of player.Units?.getUnitIds() ?? []) {
    const unit = Units.get(unitId);
    const loc = unit?.location;
    if (AQ_DEEP_OCEAN_UNITS.has(GameInfo.Units.lookup(unit?.type)?.UnitType)) continue;
    if (loc && GameplayMap.getTerrainType(loc.x, loc.y) === oceanIndex) {
      units.push(GameInfo.Units.lookup(unit.type)?.UnitType ?? String(unit.type));
    }
  }
  return units;
}

// canStart(MOVE_TO) said Success for deep-ocean plots of a civ behind its gate (it answers only when
// the observed player is the unit's owner: ObserveAs=0; run 20261025-100334), but no unit ever ended a
// turn there. A plot counts as reachable only when the path finder (Units.getPathTo, as the game's
// move UI uses it) returns a path that ends on it. OCEANTEST logs one sample per age with both answers.
let oceanTestAge = null;
// The path finder treats plots the player has not seen as passable (run 20261025-103909: a 32-plot
// path to deep ocean 3 plots away), so a target counts only when it and every plot of the path are
// revealed to the unit's owner.
function pathEndsAt(unit, px, py, oceanIndex) {
  const path = Units.getPathTo(unit.id, { x: px, y: py });
  const plots = path?.plots ?? [];
  const loc = (p) => (typeof p === "object" ? p : GameplayMap.getLocationFromIndex(p));
  const end = plots.length ? loc(plots[plots.length - 1]) : null;
  const hidden = plots.filter((p) => { const l = loc(p); return GameplayMap.getRevealedState(unit.owner, l.x, l.y) == RevealedStates.HIDDEN; }).length;
  const ocean = plots.filter((p) => { const l = loc(p); return GameplayMap.getTerrainType(l.x, l.y) === oceanIndex; }).length;
  const targetSeen = GameplayMap.getRevealedState(unit.owner, px, py) != RevealedStates.HIDDEN;
  const ok = end != null && end.x === px && end.y === py && hidden === 0 && targetSeen;
  return { length: plots.length, hidden, ocean, targetSeen, ok };
}
function oceanSample(player, unit, px, py, result, path, turn) {
  const age = GameInfo.Ages.lookup(Game.age)?.AgeType;
  if (oceanTestAge === age) return;
  oceanTestAge = age;
  log("OCEANTEST", JSON.stringify({ turn, age, id: player.id, unit: GameInfo.Units.lookup(unit.type)?.UnitType,
    from: { x: unit.location.x, y: unit.location.y }, to: { x: px, y: py }, canStart: !!result?.Success, path }));
}

// Asks the engine whether the player's ships may move onto deep ocean near them.
// Only a civ past its gate may. Does not depend on the AI choosing to sail there.
function oceanProbe(player, oceanIndex, hasGate, turn) {
  const width = GameplayMap.getGridWidth();
  const height = GameplayMap.getGridHeight();
  let ships = 0, probed = 0, allowed = 0, first = null;
  for (const unitId of player.Units?.getUnitIds() ?? []) {
    const unit = Units.get(unitId);
    if (!unit || GameInfo.Units.lookup(unit.type)?.Domain !== "DOMAIN_SEA") continue;
    ships++;
    const { x, y } = unit.location;
    for (let dy = -3; dy <= 3 && probed < 12; dy++) {
      for (let dx = -3; dx <= 3 && probed < 12; dx++) {
        const px = (x + dx + width) % width, py = y + dy;
        if (py < 0 || py >= height || GameplayMap.getTerrainType(px, py) !== oceanIndex) continue;
        probed++;
        const result = Game.UnitOperations.canStart(unit.id, UnitOperationTypes.MOVE_TO,
          { X: px, Y: py, Modifiers: UnitOperationMoveModifiers.MOVE_IGNORE_UNEXPLORED_DESTINATION }, false);
        if (result?.Success) {
          const path = pathEndsAt(unit, px, py, oceanIndex);
          oceanSample(player, unit, px, py, result, path, turn);
          if (!path.ok) continue;
          allowed++;
          first ??= `${GameInfo.Units.lookup(unit.type)?.UnitType} at ${x},${y} to ${px},${py}, moves ${unit.Movement?.movementMovesRemaining}, path ${path.length}`;
        }
      }
    }
  }
  if (allowed > 0 && !hasGate) {
    log("FAIL", `turn ${turn}: player ${player.id} may move ships onto deep ocean without ${GATE} (${first})`);
  }
  return { ships, probed, allowed };
}

// Upgrades. UPGRADES_TO_EX: Antiquity unit type -> its Exploration successor.
const EX_UNITS = new Set();
for (const u of GameInfo.ProgressionTreeNodeUnlocks) {
  if (u.TargetKind === "KIND_UNIT" && u.ProgressionTreeNodeType.startsWith("NODE_TECH_EX_")) EX_UNITS.add(u.TargetType);
}
const UPGRADES_TO_EX = new Map();
for (const row of GameInfo.UnitUpgrades) {
  if (EX_UNITS.has(row.UpgradeUnit) && !EX_UNITS.has(row.Unit)) UPGRADES_TO_EX.set(row.Unit, row.UpgradeUnit);
}
const lastUnitType = new Map(); // unit id -> unit type seen at the last check

// Logs a unit that kept its id but changed into its successor (an upgrade), and asks the
// engine whether units with an Exploration successor may upgrade now.
function upgradeCheck(player, turn) {
  let eligible = 0, allowed = 0;
  for (const unitId of player.Units?.getUnitIds() ?? []) {
    const unit = Units.get(unitId);
    if (!unit) continue;
    const type = GameInfo.Units.lookup(unit.type)?.UnitType;
    const key = `${unitId.owner}:${unitId.id}`;
    const before = lastUnitType.get(key);
    if (before && before !== type) {
      log("UPGRADE", JSON.stringify({ turn, id: player.id, from: before, to: type, toExploration: EX_UNITS.has(type) }));
    }
    lastUnitType.set(key, type);
    if (UPGRADES_TO_EX.has(type)) {
      eligible++;
      const result = Game.UnitCommands.canStart(unitId, "UNITCOMMAND_UPGRADE", {}, false);
      if (result?.Success) allowed++;
    }
  }
  return { eligible, allowed };
}

// Values that an age transition could reset: gold, settlements, units, completed techs and civics.
const TREE_SYSTEM = new Map();
for (const tree of GameInfo.ProgressionTrees) TREE_SYSTEM.set(tree.ProgressionTreeType, tree.SystemType);
// Civic trees the player has (a tree a player does not have shows its nodes as not unlocked),
// and the traditions and policies unlocked (the effect of civics, kept across ages in the base game).
// Snowball measures: settlement cap, population, buildings, science and culture per turn.
// Constructible types in the civ's settlements, logged in chunks (UI.log cuts long lines).
function logConstructibles(kind, player, extra) {
  const types = [];
  for (const id of player.Cities?.getCityIds() ?? []) {
    for (const cid of Cities.get(id)?.Constructibles?.getIds() ?? []) {
      const c = Constructibles.getByComponentID(cid);
      const t = c ? GameInfo.Constructibles.lookup(c.type)?.ConstructibleType : null;
      if (t) types.push(t.replace(/^(BUILDING|IMPROVEMENT|WONDER)_/, ""));
    }
  }
  types.sort();
  for (let i = 0; i < types.length; i += 30) {
    console.warn(`[CA-CHECK][${kind}] ${JSON.stringify({ ...extra, id: player.id, part: i / 30, types: types.slice(i, i + 30) })}`);
  }
}
function logChunks(kind, extra, key, list) {
  for (let i = 0; i === 0 || i < list.length; i += 30) {
    console.warn(`[CA-CHECK][${kind}] ${JSON.stringify({ ...extra, part: i / 30, [key]: list.slice(i, i + 30) })}`);
  }
}
function unitTypes(player) {
  return (player.Units?.getUnitIds() ?? []).map((uid) => (GameInfo.Units.lookup(Units.get(uid)?.type)?.UnitType ?? "?")
    .replace(/^UNIT_/, "")).sort();
}
function growthState(player) {
  const st = player.Stats;
  let buildings = 0;
  for (const id of player.Cities?.getCityIds() ?? []) buildings += (Cities.get(id)?.Constructibles?.getIds() ?? []).length;
  // Unit experience (U5): promotions and levels summed over the civ's units.
  let promotions = 0, levels = 0;
  for (const uid of player.Units?.getUnitIds() ?? []) {
    const xp = Units.get(uid)?.Experience;
    promotions += Number(xp?.getNumPromotions ?? 0);
    levels += Number(xp?.getLevel ?? 0);
  }
  return {
    promotions, levels,
    cap: st?.settlementCap ?? -1, pop: st?.totalPopulation ?? -1, buildings,
    sci: Math.round(st?.getNetYield(YieldTypes.YIELD_SCIENCE) ?? -1),
    cul: Math.round(st?.getNetYield(YieldTypes.YIELD_CULTURE) ?? -1),
  };
}
// MINORS record: independents and city-states do not use the civ-age gates. Which tech nodes and
// unit types do they have (iteration 20261025-022511: an independent had Frigates in the Exploration
// world, and a major civ then held one before its Modern gate)?
// Game 1.5.1 runs the transition's city and unit steps for city-states (minor players), so the record also
// tells whether a minor goes on through a world transition: when ("turn", or "end" from the age-end handler
// in ca-automation.js), kind (cityState = isMinor, independent = isIndependent), civ, leader and city names
// (the same player after the load, or a new one in the same slot). The transition script writes RELOADMINOR.
function minorsRecord(turn, when = "turn") {
  try {
    const age = GameInfo.Ages.lookup(Game.age)?.AgeType;
    let n = 0;
    for (const player of Players.getAlive()) {
      if (player.isMajor || n >= 16) continue;
      n++;
      const nodes = { AQ: 0, EX: 0, MO: 0, gateEX: 0, gateMO: 0 };
      for (const node of GameInfo.ProgressionTreeNodes) {
        if (node.ProgressionTree !== "TREE_TECHS_AQ") continue;
        if (!nodeDone(player.id, node.$hash)) continue;
        const t = node.ProgressionTreeNodeType;
        if (t === "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH") nodes.gateEX++;
        else if (t === "NODE_TECH_CA_MODERN_BREAKTHROUGH") nodes.gateMO++;
        else if (t.startsWith("NODE_TECH_AQ_")) nodes.AQ++;
        else if (t.startsWith("NODE_TECH_EX_")) nodes.EX++;
        else if (t.startsWith("NODE_TECH_MO_")) nodes.MO++;
      }
      const all = unitTypes(player);
      const units = [...new Set(all)].slice(0, 12);
      const kind = player.isMinor ? "cityState" : player.isIndependent ? "independent" : "other";
      const civ = (GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType ?? `${player.civilizationType}`).replace(/^CIVILIZATION_/, "");
      const leader = (GameInfo.Leaders.lookup(player.leaderType)?.LeaderType ?? `${player.leaderType}`).replace(/^LEADER_/, "");
      const cityIds = player.Cities?.getCityIds() ?? [];
      const cities = cityIds.slice(0, 3).map((c) => `${Cities.get(c)?.name ?? "?"}`.replace(/^LOC_CITY_NAME_/, ""));
      log("MINORS", JSON.stringify({ age, turn, when, id: player.id, kind, civ, leader, nCities: cityIds.length, cities,
        nodes, nUnits: all.length, units }));
    }
  } catch (e) {
    log("ERROR", `minors record: ${e}`);
  }
}
globalThis.caMinorsRecord = minorsRecord; // ca-automation.js: the record at the age end

// Policy names (POLICIES record): the policy count fell by one at the Antiquity transition.
function policyNames(player) {
  return (player.Culture?.getUnlockedTraditions(CultureSlotTypes.POLICY_CULTURE_SLOT) ?? [])
    .map((t) => (GameInfo.Traditions.lookup(t)?.TraditionType ?? `${t}`).replace("TRADITION_", "")).sort();
}
function cultureState(player) {
  const c = player.Culture;
  const name = (t) => (GameInfo.ProgressionTrees.lookup(t)?.ProgressionTreeType ?? `${t}`).replace("TREE_CIVICS_", "");
  return {
    trees: (c?.getAvailableTrees() ?? []).map(name),
    traditions: (c?.getUnlockedTraditions(CultureSlotTypes.TRADITION_CULTURE_SLOT) ?? []).length,
    policies: (c?.getUnlockedTraditions(CultureSlotTypes.POLICY_CULTURE_SLOT) ?? []).length,
  };
}
function continuityState(player) {
  let techs = 0, civics = 0;
  const civicNodes = [], techNodes = [];
  for (const node of GameInfo.ProgressionTreeNodes) {
    if (!nodeDone(player.id, node.$hash)) continue;
    const system = TREE_SYSTEM.get(node.ProgressionTree);
    if (system === "SYSTEM_TECH") { techs++; techNodes.push(node.ProgressionTreeNodeType.replace("NODE_TECH_", "")); }
    else if (system === "SYSTEM_CULTURE") { civics++; civicNodes.push(node.ProgressionTreeNodeType.replace("NODE_CIVIC_", "")); }
  }
  let cities = 0, towns = 0;
  for (const id of player.Cities?.getCityIds() ?? []) {
    if (Cities.get(id)?.isTown) towns++; else cities++;
  }
  return {
    gold: Math.round(player.Treasury?.goldBalance ?? -1), cities, towns,
    units: (player.Units?.getUnitIds() ?? []).length, techs, civics, civicNodes, techNodes, ...cultureState(player), ...growthState(player),
  };
}

function short(type) {
  return type.replace(/^BUILDING_/, "");
}

// Asks the engine, as the production screen does, whether the capital may build each
// Exploration building. Separates "the engine blocks it" from "the AI does not choose it".
function buildCheck(player, turn) {
  const capitalId = (player.Cities?.getCityIds() ?? []).find((id) => Cities.get(id)?.isCapital);
  const city = capitalId !== undefined ? Cities.get(capitalId) : null;
  if (!city) return;
  const results = Game.CityOperations.canStartQuery(city.id, CityOperationTypes.BUILD, CityQueryType.Constructible) ?? [];
  const byIndex = new Map(results.map(({ index, result }) => [index, result]));
  const out = { turn, id: player.id, ok: [], needUnlock: [], noPlot: [], exists: [], other: [], notListed: 0 };
  for (const def of GameInfo.Constructibles) {
    if (!EX_CONSTRUCTIBLES.has(def.ConstructibleType) || def.ConstructibleClass !== "BUILDING") continue;
    const r = byIndex.get(def.$index);
    if (!r) { out.notListed++; continue; }
    const name = short(def.ConstructibleType);
    if (r.Success) out.ok.push(name);
    else if (r.AlreadyExists) out.exists.push(name);
    else if (r.NeededUnlock !== undefined && r.NeededUnlock != -1) out.needUnlock.push(name);
    else if (!r.Plots || r.Plots.length === 0) out.noPlot.push(name);
    else out.other.push(name);
  }
  // Space check: Antiquity buildings that the city has not built yet. If these have no
  // valid plot either, the city is full (no room left, not a missing tech).
  out.aq = { ok: 0, noPlot: 0, needUnlock: 0 };
  for (const def of GameInfo.Constructibles) {
    if (EX_CONSTRUCTIBLES.has(def.ConstructibleType) || def.ConstructibleClass !== "BUILDING") continue;
    const r = byIndex.get(def.$index);
    if (!r || r.AlreadyExists) continue;
    if (r.Success) out.aq.ok++;
    else if (r.NeededUnlock !== undefined && r.NeededUnlock != -1) out.aq.needUnlock++;
    else if (!r.Plots || r.Plots.length === 0) out.aq.noPlot++;
  }
  out.cityBuildings = (city.Constructibles?.getIds() ?? []).length;
  for (const key of ["ok", "needUnlock", "noPlot", "exists", "other"]) {
    out[key] = { n: out[key].length, sample: out[key].slice(0, 4) };
  }
  log("BUILD", JSON.stringify(out));
}

// Gate check: items unlocked by a later age's techs (or civics), for a civ that has not passed that
// age's tech (or civic) Breakthrough. The engine should refuse them (NeededUnlock). Asks the production
// screen's query.
const LATER_ITEMS = { TECH_EX: new Set(), TECH_MO: new Set(), CIVIC_EX: new Set(), CIVIC_MO: new Set() };
// The other nodes that unlock the same item (for example the Qajar tree's Sun Throne and the Modern main
// tree's Hegemony both unlock Eram Garden). A civ that completed such a node may start the item.
const OTHER_UNLOCKS = new Map();
for (const u of GameInfo.ProgressionTreeNodeUnlocks) {
  if (u.TargetKind !== "KIND_UNIT" && u.TargetKind !== "KIND_CONSTRUCTIBLE") continue;
  // Main trees only: a civ's unique tree (NODE_CIVIC_EX_ABBASID_...) is gated by the civ itself.
  const m = /^NODE_(TECH|CIVIC)_(EX|MO)_/.exec(u.ProgressionTreeNodeType);
  if (!m || (m[1] === "CIVIC" && !u.ProgressionTreeNodeType.includes("_MAIN_"))) {
    if (!OTHER_UNLOCKS.has(u.TargetType)) OTHER_UNLOCKS.set(u.TargetType, []);
    OTHER_UNLOCKS.get(u.TargetType).push(u.ProgressionTreeNodeType);
    continue;
  }
  LATER_ITEMS[`${m[1]}_${m[2]}`].add(u.TargetType);
}
function gateCheck(player, turn, civAge) {
  const capitalId = (player.Cities?.getCityIds() ?? []).find((id) => Cities.get(id)?.isCapital);
  if (capitalId === undefined) return;
  const locked = (civAge === "AQ" ? ["TECH_EX", "TECH_MO"] : civAge === "EX" ? ["TECH_MO"] : [])
    .concat(["EX", "MO"].filter((a) => !hasNode(player.id, CIVIC_GATE[a])).map((a) => `CIVIC_${a}`));
  if (locked.length === 0) return;
  const out = { age: GameInfo.Ages.lookup(Game.age)?.AgeType, turn, id: player.id, civAge, ok: [], needUnlock: 0, other: 0, notListed: 0 };
  for (const [query, table, key] of [[CityQueryType.Unit, GameInfo.Units, "UnitType"],
                                     [CityQueryType.Constructible, GameInfo.Constructibles, "ConstructibleType"]]) {
    const results = Game.CityOperations.canStartQuery(capitalId, CityOperationTypes.BUILD, query) ?? [];
    const byIndex = new Map(results.map(({ index, result }) => [index, result]));
    for (const def of table) {
      const type = def[key];
      if (!locked.some((a) => LATER_ITEMS[a].has(type))) continue;
      const r = byIndex.get(def.$index);
      if (!r) out.notListed++;
      else if (r.Success && (OTHER_UNLOCKS.get(type) ?? []).some((n) => hasNode(player.id, n))) {
        if (!out.ownUnlock) out.ownUnlock = [];
        out.ownUnlock.push(type.replace(/^(UNIT|BUILDING)_/, ""));
      }
      else if (r.Success) out.ok.push(type.replace(/^(UNIT|BUILDING)_/, ""));
      else if (r.NeededUnlock !== undefined && r.NeededUnlock != -1) out.needUnlock++;
      else {
        out.other++;
        if (!out.otherSample) out.otherSample = { type, keys: Object.keys(r).slice(0, 12), reasons: r.FailureReasons ?? null };
      }
    }
  }
  if (out.ok.length > 0) {
    log("FAIL", `turn ${turn}: player ${player.id} (civ age ${civAge}) may start later-age items: ${out.ok.slice(0, 8).join(",")}`);
  }
  out.ok = { n: out.ok.length, sample: out.ok.slice(0, 6) };
  log("GATE", JSON.stringify(out));
}

// Civic gate check: later-age civics (main tree, civic gates, later-age civ trees), with the engine's
// verdict as the civic screen asks it (SET_CULTURE_TREE_NODE). A player report (2026-10-29): Economics
// stayed locked after the Exploration Breakthrough, and no test civ ever had an Exploration civic.
// The gate of a later-age main-tree or Test of Time civic is the civic Breakthrough of its age (a civic
// node, researched with culture); a unique civ tree shows with the tech Breakthrough (rule 5e); branch
// trees keep their base-game conditions.
//   stuck: all prereqs complete and the gate of that age complete, but refused at two checks in a row (FAIL;
//          the first check after a load counts, so a 20-turn run from a save can show it)
//   leak:  allowed without the gate of that age, prereqs or not (FAIL); also a later-age tree shown early
// A control civic (no age gate, prereqs complete) shows that the verdict works for this player.
const CIVIC_PREREQS = new Map();
for (const p of GameInfo.ProgressionTreePrereqs) {
  if (!CIVIC_PREREQS.has(p.Node)) CIVIC_PREREQS.set(p.Node, []);
  CIVIC_PREREQS.get(p.Node).push(p.PrereqNode);
}
function civicAge(type, tree) {
  const m = /^NODE_CIVIC_(EX|MO)_MAIN_/.exec(type) ?? /^TREE_CIVICS?_(EX|MO)_/.exec(tree);
  if (m) return m[1];
  return type.startsWith("NODE_CIVIC_CA_EXPLORATION") ? "EX" : type.startsWith("NODE_CIVIC_CA_MODERN") ? "MO" : null;
}
let civicArgProbed = false;
function civicVerdict(id, node) {
  const ask = (v) => Game.PlayerOperations.canStart(id, PlayerOperationTypes.SET_CULTURE_TREE_NODE, { ProgressionTreeNodeType: v }, false);
  const byHash = safeCall(() => ask(node.$hash));
  if (byHash?.Success) return { ok: true, arg: "hash" };
  const byIndex = safeCall(() => ask(node.$index));
  if (byIndex?.Success) return { ok: true, arg: "index" };
  const why = byHash?.FailureReasons ?? byIndex?.FailureReasons ?? (typeof byHash === "string" ? byHash : null);
  return { ok: false, why: why ? JSON.stringify(why).slice(0, 80) : null };
}
// Civics for one civ only (the Test of Time tree's Renaissance civics): refused for other civs by design.
const TRAIT_CIVICS = new Set([...GameInfo.ProgressionTreeNodeTraits ?? []].map((r) => r.ProgressionTreeNodeType));
// Choose-one trees (the ideologies share a MultipleUnlockName): once a civ may research or has one of
// them, the engine refuses the others by design (iteration 20261029-144431).
const CHOICE_GROUP = new Map();
for (const t of GameInfo.ProgressionTrees) if (t.MultipleUnlockName) CHOICE_GROUP.set(t.ProgressionTreeType, t.MultipleUnlockName);
const civicStuckSince = new Map();
function civicGateCheck(player, turn) {
  const id = player.id;
  // Later-age civics need the civic Breakthrough of their age; the civic Breakthrough itself only its prereqs.
  const gates = { EX: hasNode(id, CIVIC_GATE.EX), MO: hasNode(id, CIVIC_GATE.MO) };
  const trees = new Set((player.Culture?.getAvailableTrees() ?? []).map((t) => GameInfo.ProgressionTrees.lookup(t)?.ProgressionTreeType));
  const techGates = { EX: hasNode(id, GATE), MO: hasNode(id, MO_GATE) };
  const out = { turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType, id, gates, control: null, open: [], waiting: 0, stuck: [], leak: [] };
  // The gate a later-age civic needs: none for the civic gate itself and for branch trees (Theology,
  // ideologies: their own base-game conditions); the civic gate of its age for main-tree and Test of Time
  // civics (rule 5i); the tech gate for a unique civ tree (its reveal, rule 5e).
  const passedFor = (type, tree, age) => type === CIVIC_GATE[age] || /_BRANCH_/.test(tree) ? true
    : /^NODE_CIVIC_(EX|MO)_MAIN_/.test(type) || tree.endsWith("_TEST_OF_TIME") ? gates[age] : techGates[age];
  // Choose-one trees: the trees of a group that the civ has started or may start (the others are refused).
  const taken = new Map();
  const take = (group, tree) => { if (!taken.has(group)) taken.set(group, new Set()); taken.get(group).add(tree); };
  for (const node of GameInfo.ProgressionTreeNodes) {
    const group = CHOICE_GROUP.get(node.ProgressionTree);
    if (group && hasNode(id, node.ProgressionTreeNodeType)) take(group, node.ProgressionTree);
  }
  for (const node of GameInfo.ProgressionTreeNodes) {
    const type = node.ProgressionTreeNodeType, tree = node.ProgressionTree;
    if (TREE_SYSTEM.get(tree) !== "SYSTEM_CULTURE" || !trees.has(tree) || hasNode(id, type)) continue;
    const age = civicAge(type, tree);
    // Control from the main tree only: an old civ tree's civic can be refused for other reasons.
    if (!age && (out.control || !/^NODE_CIVIC_(AQ|EX|MO)_MAIN_/.test(type))) continue;
    const passed = !age || passedFor(type, tree, age);
    const missing = (CIVIC_PREREQS.get(type) ?? []).filter((p) => !hasNode(id, p));
    // Without its gate a civic is asked even with prereqs missing: a grant or a hole in the chain is a leak.
    if (missing.length > 0 && passed) { if (age) out.waiting++; continue; }
    const v = civicVerdict(id, node);
    const n = type.replace(/^NODE_CIVIC_/, "");
    if (!age) {
      out.control = { n, ...v };
      if (!civicArgProbed) { civicArgProbed = true; log("CIVICPROBE", JSON.stringify({ id, n, ...v })); }
      continue;
    }
    const group = CHOICE_GROUP.get(tree);
    if (v.ok && group) take(group, tree);
    if (v.ok && !passed) out.leak.push(n);
    else if (v.ok) out.open.push(n);
    else if (passed && missing.length === 0 && !TRAIT_CIVICS.has(type)) out.stuck.push({ n, why: v.why, group, tree });
  }
  // A refused civic of a choice group is by design only when the civ took another tree of that group.
  out.stuck = out.stuck.filter((s) => !(s.group && taken.has(s.group) && !taken.get(s.group).has(s.tree)))
    .map(({ n, why }) => ({ n, why }));
  // A later-age tree shown before its gate (Test of Time: civic gate, rule 5i; unique tree: tech gate, rule 5e).
  for (const tree of trees) {
    const m = tree ? /^TREE_CIVICS?_(EX|MO)_(.*)$/.exec(tree) : null;
    if (!m || m[2] === "MAIN" || m[2].startsWith("BRANCH_")) continue;
    const ok = m[2] === "TEST_OF_TIME" ? gates[m[1]] : techGates[m[1]];
    if (!ok) log("FAIL", `turn ${turn}: player ${id} has the later-age civic tree ${tree} before its gate`);
  }
  // The verdict counts only if the control civic is allowed (no control: every civic without a gate is done).
  const trusted = !out.control || out.control.ok;
  if (trusted && out.leak.length > 0) {
    log("FAIL", `turn ${turn}: player ${id} may research later-age civics without its gate: ${out.leak.slice(0, 6).join(",")}`);
  }
  for (const s of out.stuck) {
    const key = `${id}:${s.n}`;
    if (!civicStuckSince.has(key)) civicStuckSince.set(key, turn);
    if (trusted && civicStuckSince.get(key) < turn) {
      log("FAIL", `turn ${turn}: player ${id} cannot research ${s.n} (prereqs and gate complete since turn ${civicStuckSince.get(key)}): ${s.why}`);
    }
  }
  for (const key of [...civicStuckSince.keys()]) {
    if (key.startsWith(`${id}:`) && !out.stuck.some((s) => key === `${id}:${s.n}`)) civicStuckSince.delete(key);
  }
  out.trusted = trusted;
  out.laterTrees = [...trees].filter((t) => t && /^TREE_CIVICS?_(EX|MO)_/.test(t) && !t.endsWith("_MAIN"))
    .map((t) => t.replace(/^TREE_CIVICS?_/, ""));
  out.open = out.open.slice(0, 8);
  out.stuck = out.stuck.slice(0, 4);
  log("CIVICGATE", JSON.stringify(out));
}

// Tech gate check, the positive side of the tech gates (as civicGateCheck for civics): later-age techs of the
// joined main tree (TREE_TECHS_AQ: NODE_TECH_EX_*, NODE_TECH_MO_* and the Breakthrough techs), with the engine's
// verdict as the tech screen asks it (SET_TECH_TREE_NODE, base-standard/ui/tech-tree/screen-tech-tree.js). The gate
// of an Exploration or Modern tech is the Breakthrough tech of its age; a Breakthrough needs only its prereqs.
//   stuck: prereqs and gate complete, but refused at two checks in a row (FAIL)
//   leak:  allowed without the gate of its age, prereqs or not (FAIL); researching such a tech fails too
// A control tech (an Antiquity tech with its prereqs complete) shows that the verdict works for this player.
// PlayerOperations answer for AI players too (CIVICGATE: the control civic allowed in 2049 of 2051 records).
// The tech being researched is not asked: a refusal of it would not mean stuck (its turns can run past two checks).
// Repeatable nodes (Future Tech) are left out: their state cycles.
const TECH_GATE = { EX: GATE, MO: MO_GATE };
function techAge(type) {
  const m = /^NODE_TECH_(EX|MO)_/.exec(type);
  return m ? m[1] : type === GATE ? "EX" : type === MO_GATE ? "MO" : null;
}
function techVerdict(id, node) {
  const ask = (v) => Game.PlayerOperations.canStart(id, PlayerOperationTypes.SET_TECH_TREE_NODE, { ProgressionTreeNodeType: v }, false);
  const byHash = safeCall(() => ask(node.$hash));
  if (byHash?.Success) return { ok: true, arg: "hash" };
  const byIndex = safeCall(() => ask(node.$index));
  if (byIndex?.Success) return { ok: true, arg: "index" };
  const why = byHash?.FailureReasons ?? byIndex?.FailureReasons ?? (typeof byHash === "string" ? byHash : null);
  return { ok: false, why: why ? JSON.stringify(why).slice(0, 80) : null };
}
const techStuckSince = new Map();
function techGateCheck(player, turn) {
  const id = player.id;
  const gates = { EX: hasNode(id, GATE), MO: hasNode(id, MO_GATE) };
  const current = safeCall(() => player.Techs?.getResearching()?.type);
  const out = { turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType, id, gates, control: null, current: null,
                open: [], waiting: 0, stuck: [], leak: [] };
  for (const node of GameInfo.ProgressionTreeNodes) {
    const type = node.ProgressionTreeNodeType;
    if (node.ProgressionTree !== "TREE_TECHS_AQ" || node.Repeatable || hasNode(id, type)) continue;
    const age = techAge(type), n = type.replace(/^NODE_TECH_/, "");
    const passed = !age || type === TECH_GATE[age] || gates[age];
    if (current != null && (current === node.$hash || current === node.$index)) {
      out.current = n;
      if (!passed) out.researching = n;
      continue;
    }
    // Control from the Antiquity techs only.
    if (!age && (out.control || !type.startsWith("NODE_TECH_AQ_"))) continue;
    // CIVIC_PREREQS holds the prereqs of every node, techs too.
    const missing = (CIVIC_PREREQS.get(type) ?? []).filter((p) => !hasNode(id, p));
    // Without its gate a tech is asked even with prereqs missing: a grant or a hole in the chain is a leak.
    if (missing.length > 0 && passed) { if (age) out.waiting++; continue; }
    const v = techVerdict(id, node);
    if (!age) { out.control = { n, ...v }; continue; }
    if (v.ok && !passed) out.leak.push(n);
    else if (v.ok) out.open.push(n);
    else if (passed) out.stuck.push({ n, why: v.why });
  }
  // The verdict counts only if the control tech is allowed (no control: every Antiquity tech is done).
  const trusted = !out.control || out.control.ok;
  if (out.researching) log("FAIL", `turn ${turn}: player ${id} is researching the later-age tech ${out.researching} without its gate`);
  if (trusted && out.leak.length > 0) {
    log("FAIL", `turn ${turn}: player ${id} may research later-age techs without its gate: ${out.leak.slice(0, 6).join(",")}`);
  }
  for (const s of out.stuck) {
    const key = `${id}:${s.n}`;
    if (!techStuckSince.has(key)) techStuckSince.set(key, turn);
    if (trusted && techStuckSince.get(key) < turn) {
      log("FAIL", `turn ${turn}: player ${id} cannot research ${s.n} (prereqs and gate complete since turn ${techStuckSince.get(key)}): ${s.why}`);
    }
  }
  for (const key of [...techStuckSince.keys()]) {
    if (key.startsWith(`${id}:`) && !out.stuck.some((s) => key === `${id}:${s.n}`)) techStuckSince.delete(key);
  }
  out.trusted = trusted;
  // Short lists: UI.log cuts a line at about 1000 characters.
  out.nOpen = out.open.length;
  out.open = out.open.slice(0, 6);
  out.stuck = out.stuck.slice(0, 3);
  out.leak = out.leak.slice(0, 6);
  log("TECHGATE", JSON.stringify(out));
}

// The world snapshot runs once per checked turn. Each civ is checked during its own turn:
// the engine answers placement and upgrade queries only for the player whose turn is active
// (checking all civs at once gave "no valid plot" for every civ but the active one).
function worldSnapshot(turn) {
  const ageType = GameInfo.Ages.lookup(Game.age)?.AgeType;
  log("SNAPSHOT", JSON.stringify({
    turn, age: ageType,
    // Rule 6d: the world's hemisphere block (Ages.NoVictoriesSecondaryHemisphere) as the game has it; false in the
    // Antiquity world when the rule is loaded (also after a save of an older version loads).
    dlBlock: !!GameInfo.Ages.lookup(Game.age)?.NoVictoriesSecondaryHemisphere,
    ageProgress: Game.AgeProgressManager.getCurrentAgeProgressionPoints(),
    ageMax: Game.AgeProgressManager.getMaxAgeProgressionPoints(),
  }));
  if (lastAge !== null && ageType !== lastAge) {
    log("AGECHANGE", JSON.stringify({ turn, from: lastAge, to: ageType }));
  }
  lastAge = ageType;
}
let lastAge = null;

function playerCheck(player, turn) {
  const oceanIndex = GameInfo.Terrains.lookup("TERRAIN_OCEAN")?.$index;
  const id = player.id;
  const worldAge = GameInfo.Ages.lookup(Game.age)?.AgeType;
  const gate = hasNode(id, GATE);
  const moGate = hasNode(id, MO_GATE);
  const ocean = hasNode(id, OCEAN_TECH);
  const exTechs = explorationTechs(id);
  const moTechs = explorationTechs(id, "NODE_TECH_MO_");
  const civAge = moGate ? "MO" : gate ? "EX" : "AQ";
  const onOcean = oceanUnits(player, oceanIndex);
  // In an Antiquity world, deep ocean is open only to civs past their Exploration Breakthrough.
  // From the Exploration world on, the world baseline opens it to every civ.
  if (worldAge === "AGE_ANTIQUITY" && onOcean.length > 0 && !gate) {
    log("FAIL", `turn ${turn}: player ${id} has units on deep ocean without ${GATE}: ${onOcean.slice(0, 5).join(",")}`);
  }
  if (exTechs > 0 && !gate) {
    log("FAIL", `turn ${turn}: player ${id} has Exploration techs without the gate: ${completedNodes(id, "NODE_TECH_EX_").join(",")}`);
  }
  const exCivics = explorationTechs(id, "NODE_CIVIC_EX_MAIN_");
  const moCivics = explorationTechs(id, "NODE_CIVIC_MO_MAIN_");
  const civicGate = hasNode(id, CIVIC_GATE.EX), moCivicGate = hasNode(id, CIVIC_GATE.MO);
  const civicAgeNow = moCivicGate ? "MO" : civicGate ? "EX" : "AQ";
  if ((exCivics > 0 && !civicGate) || (moCivics > 0 && !moCivicGate)) {
    log("FAIL", `turn ${turn}: player ${id} has main-tree civics without the civic Breakthrough of their age (EX ${exCivics}, MO ${moCivics})`);
  }
  if (moTechs > 0 && !moGate) {
    log("FAIL", `turn ${turn}: player ${id} has Modern techs without ${MO_GATE}: ${completedNodes(id, "NODE_TECH_MO_").join(",")}`);
  }
  const buildings = explorationBuildings(player);
  log("PLAYER", JSON.stringify({
    age: worldAge, turn, id, civAge, civicAge: civicAgeNow,
    civ: (GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType ?? "").replace("CIVILIZATION_", ""),
    gate, oceanTech: ocean, exTechs, moTechs, exCivics, moCivics,
    exBuildings: buildings.length, exBuildingTypes: [...new Set(buildings)].slice(0, 4).map(short),
    unitsOnOcean: onOcean.length,
    // Rule 6d: the civ's settlements in its own Distant Lands (the hemisphere without its capital).
    distantCities: (player.Cities?.getCityIds() ?? []).map((cid) => Cities.get(cid)).filter((c) => c && player.isDistantLands?.(c.location)).length,
    oceanProbe:oceanProbe(player, oceanIndex, gate || worldAge !== "AGE_ANTIQUITY", turn),
    upgrade: upgradeCheck(player, turn),
      gov: (GameInfo.Governments.lookup(player.Culture?.getGovernmentType())?.GovernmentType ?? "").replace("GOVERNMENT_", ""),
  }));
  const { civicNodes, techNodes, ...state } = continuityState(player);
  log("STATE", JSON.stringify({ age: worldAge, turn, id, civAge, civicAge: civicAgeNow, ...state }));
  if (firstCheckAfterLoad) logChunks("CIVICS", { when: "start", age: worldAge, id }, "nodes", civicNodes);
  if (firstCheckAfterLoad) logChunks("TECHS", { when: "start", age: worldAge, id }, "nodes", techNodes);
  if (firstCheckAfterLoad) logChunks("UNITS", { when: "start", age: worldAge, id }, "types", unitTypes(player));
  if (firstCheckAfterLoad) logChunks("POLICIES", { when: "start", age: worldAge, id }, "types", policyNames(player));
  // Engine state of each node in the civ's own unique trees (any age) and in the Test of Time
  // trees: a civ that kept its civ lost its unique civics at the load (Egypt, iteration 20261024-214035).
  if (firstCheckAfterLoad) {
    const civ = (GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType ?? "").replace("CIVILIZATION_", "");
    const states = [];
    for (const node of GameInfo.ProgressionTreeNodes) {
      const tree = node.ProgressionTree;
      if (!/^TREE_CIVICS_(AQ|EX|MO)_/.test(tree) || !(tree.endsWith(`_${civ}`) || tree.endsWith("_TEST_OF_TIME"))) continue;
      states.push(`${node.ProgressionTreeNodeType.replace("NODE_CIVIC_", "")}=${Game.ProgressionTrees.getNodeState(id, node.$hash)}`);
    }
    logChunks("TREESTATE", { age: worldAge, id, civ, fully: ProgressionTreeNodeState.NODE_STATE_FULLY_UNLOCKED,
      trees: (player.Culture?.getAvailableTrees() ?? []).map((t) => GameInfo.ProgressionTrees.lookup(t)?.ProgressionTreeType ?? `${t}`) },
      "nodes", states);
  }
  if (firstCheckAfterLoad) logConstructibles("CONS", player, { when: "start", age: worldAge });
  if (turn % BUILD_CHECK_EVERY === 0) buildCheck(player, turn);
  if (turn % GATE_CHECK_EVERY === 0) gateCheck(player, turn, civAge);
  if (firstCheckAfterLoad || turn % GATE_CHECK_EVERY === 0) civicGateCheck(player, turn);
  if (firstCheckAfterLoad || turn % GATE_CHECK_EVERY === 0) techGateCheck(player, turn);
  if (firstCheckAfterLoad || turn % GATE_CHECK_EVERY === 0) catchupCheck(player, turn);
  if (firstCheckAfterLoad || turn % GATE_CHECK_EVERY === 0) replaceCheck(player, turn);
  if (firstCheckAfterLoad || turn % GATE_CHECK_EVERY === 0) bankCheck(player, turn);
}

// Rule 2i: a locked unique unit must not block the base unit it replaces. For each gap pair whose trait the
// civ has (civ or leader trait): the engine's mapping of the base unit (getBuildUnit; the unique unit means
// the UnitReplaces row is still there: FAIL), and the capital's answer for both units (UI queries answer
// reliably only for the observed player; the production log is the ground truth, see iterate.py).
const REPLACE_GATE = { AGE_EXPLORATION: GATE, AGE_MODERN: MO_GATE };
function playerTraits(player) {
  const civ = GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType;
  const leader = GameInfo.Leaders.lookup(player.leaderType)?.LeaderType;
  const out = new Set();
  for (const r of GameInfo.CivilizationTraits) if (r.CivilizationType === civ) out.add(r.TraitType);
  for (const r of GameInfo.LeaderTraits ?? []) if (r.LeaderType === leader) out.add(r.TraitType);
  return out;
}
function replaceCheck(player, turn) {
  if (CA_REPLACE_GAPS.length === 0) return;
  const traits = playerTraits(player);
  const mine = CA_REPLACE_GAPS.filter(([, , trait]) => traits.has(trait));
  if (mine.length === 0) return;
  const capitalId = (player.Cities?.getCityIds() ?? []).find((id) => Cities.get(id)?.isCapital);
  const results = capitalId === undefined ? [] : safeCall(() => Game.CityOperations.canStartQuery(capitalId, CityOperationTypes.BUILD, CityQueryType.Unit)) ?? [];
  const byIndex = new Map(Array.isArray(results) ? results.map(({ index, result }) => [index, result]) : []);
  const verdict = (type) => {
    const def = GameInfo.Units.lookup(type);
    if (!def) return "absent";
    const r = byIndex.get(def.$index);
    if (!r) return "notListed";
    if (r.Success) return "ok";
    if (r.NeededUnlock !== undefined && r.NeededUnlock != -1) return "unlock";
    return `other:${(r.FailureReasons ?? []).slice(0, 2).join("|")}`.slice(0, 80);
  };
  const typeName = (t) => (t == null ? null : GameInfo.Units.lookup(t)?.UnitType ?? `${t}`);
  for (const [uu, base, trait, age] of mine) {
    const gate = hasNode(player.id, REPLACE_GATE[age]);
    const buildUnit = safeCall(() => typeName(player.Units?.getBuildUnit(base)));
    const disabled = safeCall(() => player.Units?.isBuildDisabled?.(GameInfo.Units.lookup(base)?.$hash));
    log("REPLACE", JSON.stringify({ age: GameInfo.Ages.lookup(Game.age)?.AgeType, turn, id: player.id, uu, base, trait, gate,
      observed: player.id === GameContext.localObserverID || player.id === GameContext.localPlayerID,
      buildUnit, disabled, baseQ: verdict(base), uuQ: verdict(uu) }));
    if (buildUnit === uu) {
      log("FAIL", `turn ${turn}: player ${player.id} (gate ${gate}): the engine still maps ${base} to ${uu} (rule 2i: the UnitReplaces row blocks the base unit)`);
    }
  }
}

// Catch-up Research (setup option CaCatchUp): for open nodes of each age (Breakthroughs included), the
// cost, progress, mastery depth and research turns, with the civ's science and culture. The analysis
// compares the implied rate ((cost - progress) / turns) with the yield: about 1x for nodes of the world
// age, and 1.5x or 2x for nodes of earlier ages with the option on.
const AGE_PREFIX = { AGE_ANTIQUITY: "AQ", AGE_EXPLORATION: "EX", AGE_MODERN: "MO" };
function nodeSample(player, sys, type) {
  const hash = GameInfo.ProgressionTreeNodes.lookup(type)?.$hash;
  const lib = sys === "tech" ? player.Techs : player.Culture;
  const node = safeCall(() => Game.ProgressionTrees.getNode(player.id, hash));
  return { n: type.replace(/^NODE_(TECH|CIVIC)_/, ""), d: node?.depthUnlocked, max: node?.maxDepth,
           prog: node?.progress, cost: safeCall(() => lib?.getNodeCost(hash)), turns: safeCall(() => lib?.getTurnsForNode(hash)) };
}
function catchupCheck(player, turn) {
  const id = player.id;
  const worldAge = GameInfo.Ages.lookup(Game.age)?.AgeType;
  const out = { turn, age: worldAge, id, setting: safeCall(() => String(Configuration.getGame().getValue("CaCatchUp"))),
                science: player.Stats?.getNetYield(YieldTypes.YIELD_SCIENCE) ?? -1,
                culture: player.Stats?.getNetYield(YieldTypes.YIELD_CULTURE) ?? -1, nodes: {} };
  for (const g of [GATE, MO_GATE]) if (!hasNode(id, g)) (out.nodes["tech gate"] ??= []).push(nodeSample(player, "tech", g));
  // The civic Breakthroughs too (new in 0.3.0; their catch-up cost was not measured, docs/settings.md).
  for (const g of Object.values(CIVIC_GATE)) if (!hasNode(id, g)) (out.nodes["civic gate"] ??= []).push(nodeSample(player, "civic", g));
  for (const [sys, prefix] of [["tech", "NODE_TECH_"], ["civic", "NODE_CIVIC_"]]) {
    for (const age of Object.values(AGE_PREFIX)) {
      const open = [];
      for (const node of GameInfo.ProgressionTreeNodes) {
        const t = node.ProgressionTreeNodeType;
        if (open.length >= 3 || !t.startsWith(`${prefix}${age}_`) || hasNode(id, t)) continue;
        if (sys === "civic" && !t.startsWith(`${prefix}${age}_MAIN_`)) continue;
        const sample = nodeSample(player, sys, t);
        if (typeof sample.turns === "number" && sample.turns > 0) open.push(sample);
      }
      if (open.length) out.nodes[`${sys} ${age}`] = open;
    }
  }
  // Civ trees (a civ's own civics, of its current or an earlier civ; copied DLC trees from 0.9.0, rule 2o): up to 3 open
  // nodes per age that the civ can research (turns > 0; another civ's tree has none).
  for (const age of Object.values(AGE_PREFIX)) {
    const open = [];
    for (const node of GameInfo.ProgressionTreeNodes) {
      const t = node.ProgressionTreeNodeType;
      if (open.length >= 3 || !t.startsWith(`NODE_CIVIC_${age}_`) || t.startsWith(`NODE_CIVIC_${age}_MAIN_`) || hasNode(id, t)) continue;
      const sample = nodeSample(player, "civic", t);
      if (typeof sample.turns === "number" && sample.turns > 0) open.push(sample);
    }
    if (open.length) out.nodes[`civic civ ${age}`] = open;
  }
  // One line per node group: the game's log cuts a line at about 1000 characters.
  for (const [group, nodes] of Object.entries(out.nodes)) log("CATCHUP", JSON.stringify({ ...out, nodes: { [group]: nodes } }));
}

// Hidden yield bank (design goal 6, a player report of 2026-10-30): the engine keeps culture or science
// that no node can take (PlayerCulture m_xCultureOverflow; m_xScienceOverflow) and pays it out one node per
// turn, and the tree then shows 0 turns. A tree with no next node for a civ (the 0.2.1 civic dead end) makes
// it grow. Estimate from the open nodes of the joined main tree: getTurnsForNode is about
// ceil((cost - progress - bank) / rate), so each node gives a range; a node at 0 turns gives a lower bound.
function bankEstimate(player, sys) {
  const lib = sys === "tech" ? player.Techs : player.Culture;
  const tree = sys === "tech" ? "TREE_TECHS_AQ" : "TREE_CIVICS_AQ_MAIN";
  const rate = player.Stats?.getNetYield(sys === "tech" ? YieldTypes.YIELD_SCIENCE : YieldTypes.YIELD_CULTURE) ?? 0;
  if (!(rate > 0)) return { rate: Math.round(rate) };
  let lo = 0, hi = null, open = 0, zero = 0;
  for (const node of GameInfo.ProgressionTreeNodes) {
    if (node.ProgressionTree !== tree || nodeDone(player.id, node.$hash)) continue;
    const turns = safeCall(() => lib?.getTurnsForNode(node.$hash));
    const cost = safeCall(() => lib?.getNodeCost(node.$hash));
    if (typeof turns !== "number" || turns < 0 || typeof cost !== "number") continue;
    const left = cost - (Game.ProgressionTrees.getNode(player.id, node.$hash)?.progress ?? 0);
    open++;
    if (turns === 0) { zero++; lo = Math.max(lo, left); continue; }
    lo = Math.max(lo, left - turns * rate);
    hi = Math.min(hi ?? Infinity, left - (turns - 1) * rate);
  }
  return { rate: Math.round(rate), lo: Math.round(Math.max(0, lo)), hi: hi === null ? null : Math.round(Math.max(0, hi)), open, zero };
}
function bankCheck(player, turn) {
  log("BANK", JSON.stringify({ turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType, id: player.id,
    culture: bankEstimate(player, "civic"), science: bankEstimate(player, "tech") }));
}

// Civ abilities behind the gate (rule 5e): the game effects library lists modifiers. Its call shapes
// are not documented, so the first call logs them (GEPROBE); GATEMODS counts the CA_GATE_ copies per
// owner and how many are active, at the first check of each age and every 20 turns.
function safeCall(f) {
  try { return f(); } catch (e) { return `error ${e}`; }
}
let geProbed = false;
function gateModsCheck(turn) {
  const GE = typeof GameEffects !== "undefined" ? GameEffects : null;
  if (!geProbed) {
    geProbed = true;
    const info = { type: typeof GameEffects, keys: GE ? Object.keys(Object.getPrototypeOf(GE) ?? {}).concat(Object.keys(GE)).slice(0, 40) : null };
    if (GE) {
      const mods = safeCall(() => GE.getModifiers());
      const m0 = Array.isArray(mods) ? mods[0] : null;
      const id0 = m0?.id ?? m0;
      info.count = safeCall(() => GE.getModifierCount());
      info.modsType = Array.isArray(mods) ? `array ${mods.length}` : typeof mods;
      info.first = safeCall(() => JSON.stringify(m0)?.slice(0, 300));
      info.def = safeCall(() => JSON.stringify(GE.getModifierDefinition(id0))?.slice(0, 300));
      info.owner = safeCall(() => JSON.stringify(GE.getModifierOwner(id0))?.slice(0, 200));
      info.active = safeCall(() => GE.getModifierActive(id0));
    }
    log("GEPROBE", JSON.stringify(info));
  }
  if (!GE) return;
  const mods = GE.getModifiers();
  if (!Array.isArray(mods)) return;
  const owners = {};
  for (const m of mods) {
    const id = m?.id ?? m;
    const def = GE.getModifierDefinition(id);
    const name = String(def?.id ?? def?.ModifierId ?? def?.name ?? def?.type ?? "");
    const kind = ["CA_GATE_", "CA_ATTACH_REGRANT_", "CA_REGRANT_", "CA_CATCHUP_", "CA_REPLACE_"].find((k) => name.startsWith(k));
    if (!kind) continue;
    const o = GE.getModifierOwner(id);
    const key = `${kind}${String(o?.owner ?? o?.id ?? o)}`;
    const e = owners[key] ??= [0, 0];
    e[0]++;
    if (GE.getModifierActive(id)) e[1]++;
  }
  log("GATEMODS", JSON.stringify({ turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType, owners }));
}
let gateModsTurn = -1;

let probeTurn = -1;
function probeCheck(player) {
  if (!CA_PROBE || player.id !== GameContext.localPlayerID || probeTurn === Game.turn) return;
  probeTurn = Game.turn;
  const capitalId = (player.Cities?.getCityIds() ?? []).find((id) => Cities.get(id)?.isCapital);
  const results = capitalId === undefined ? [] : safeCall(() => Game.CityOperations.canStartQuery(capitalId, CityOperationTypes.BUILD, CityQueryType.Unit)) ?? [];
  const byIndex = new Map(Array.isArray(results) ? results.map(({ index, result }) => [index, result]) : []);
  for (const item of CA_PROBE.items) {
    const def = GameInfo.Units.lookup(item.unit);
    const r = def ? byIndex.get(def.$index) : undefined;
    const direct = capitalId === undefined || !def ? null
      : safeCall(() => Game.CityOperations.canStart(capitalId, CityOperationTypes.BUILD, { UnitType: def.$hash }, false));
    log("PROBE", JSON.stringify({ probe: CA_PROBE.name, turn: Game.turn, id: player.id, modifier: item.id, unit: item.unit,
      fromTurn: item.fromTurn, capital: capitalId !== undefined,
      query: r ? { ok: !!r.Success, unlock: r.NeededUnlock, reasons: (r.FailureReasons ?? []).slice(0, 3) } : "notListed",
      canStart: direct && typeof direct === "object" ? { ok: !!direct.Success, reasons: (direct.FailureReasons ?? []).slice(0, 3) } : direct,
      disabled: safeCall(() => player.Units?.isBuildDisabled?.(def?.$hash)),
      permanentlyDisabled: safeCall(() => player.Units?.isBuildPermanentlyDisabled?.(def?.$hash)) }));
  }
}

engine.on("PlayerTurnActivated", (data) => {
  try {
    const probed = Players.get(data?.player);
    if (CA_PROBE && probed) probeCheck(probed);
    const turn = Game.turn;
    // Also check the first turn after a load (an age transition is a load): it shows what the
    // transition kept, before the new age's turns can change it.
    if (turn % SNAPSHOT_EVERY !== 0 && lastTurnChecked !== -1 && turn !== lastTurnChecked) return;
    firstCheckAfterLoad = lastTurnChecked === -1 || (firstCheckAfterLoad && turn === lastTurnChecked);
    if (turn !== lastTurnChecked) {
      lastTurnChecked = turn;
      worldSnapshot(turn);
      if (firstCheckAfterLoad || turn % 20 === 0) minorsRecord(turn);
      if ((firstCheckAfterLoad || turn % 20 === 0) && gateModsTurn !== turn) {
        gateModsTurn = turn;
        try { gateModsCheck(turn); } catch (e) { log("GEPROBE", `gate mods error: ${e}`); }
      }
    }
    const player = Players.get(data?.player);
    if (player && player.isMajor && player.isAlive) playerCheck(player, turn);
  } catch (e) {
    log("ERROR", `${e}`);
  }
});
log("INFO", "checks loaded");
