// Continuous Ages automation test "CAPlayAges": Firaxis PlayGame, but when the age ends it
// starts the age transition and keeps playing, instead of ending the test.
// Loaded by the autoplay suite (autoplay/ContinuousAgesTransition.json) from the mod folder.
import { AutomationBasePlayGame } from '../../base-standard/ui/automation/automation-base-play-game.js';
import { Shared_OnAutomationEvent, PassTest, FailTest, LogCurrentPlayers } from '../../base-standard/ui/automation/automation-test-support.js';
import './ca-live.js';
import { InterfaceMode } from '../../core/ui/interface-modes/interface-modes.js';

// Hang watchdog (test builds only). The base game can stop in its turn-start autosave (docs/known-limits.md): the
// save never reaches "Game State to storage", the turn never ends, the UI still runs. When a save has been open for
// CAHangWatchMs (default 20000) and no turn event came for as long, the watchdog writes one record in UI.log:
// [CA-CHECK][HANG] {"event":"detected","why":"hang",...}. The runner (run_autoplay.ps1) then closes the game at once
// (HANG FAIL), and regression.py runs the item again from the start. No runtime nudge released a real hang (hang farm
// 2026-11-01, run 20261101-211645-w6: setSnapshotEnabled off/on, Automation.pause, Network.saveGame (returned false),
// Network.triggerNetworkCheck; Network.forceResync is not a function in a single-player game), so the watchdog
// tries none. Suite parameters: CAHangWatch=0 turns it off; CAHangSimulate=<turn> writes the record ("why":
// "simulated") once, at the begin of that turn, in a healthy game: a test of the early close. A world transition or
// the game's end replaces the UI page, and the watchdog with it, so neither can set it off.
const caHang = { saveStart: null, saveDone: null, lastTurnEvent: performance.now(), reportedFor: null };
const caHangParam = (name, dflt) => {
  try {
    const v = Automation.getParameter("CurrentTest", name);
    return v === null || v === undefined ? dflt : v;
  } catch (e) {
    return dflt;
  }
};
const caHangDetected = (why) => {
  const now = performance.now();
  console.warn(`[CA-CHECK][HANG] ${JSON.stringify({ turn: Game.turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType,
    event: "detected", why, saveOpenMs: caHang.saveStart != null && caHang.saveDone == null ? Math.round(now - caHang.saveStart) : null,
    sinceTurnEventMs: Math.round(now - caHang.lastTurnEvent) })}`);
};
engine.on("StartSaveRequest", () => { caHang.saveStart = performance.now(); caHang.saveDone = null; });
engine.on("SaveComplete", () => { caHang.saveDone = performance.now(); });
engine.on("TurnBegin", (data) => {
  caHang.lastTurnEvent = performance.now();
  const at = Number(caHangParam("CAHangSimulate", 0));
  if (at > 0 && (data?.turn ?? Game.turn) === at) {
    Automation.setParameter("CurrentTest", "CAHangSimulate", 0); // once per game, also across a world transition
    caHangDetected("simulated");
  }
});
engine.on("PlayerTurnActivated", () => { caHang.lastTurnEvent = performance.now(); });

// File channel (live.py --mailbox; suite parameter CAMailbox=1): live.py drives the game without the UI debugger port
// 9444, which only one game can have, so several live games can run at once (each worker has its own Mods folder and
// UI.log). live.py writes a command module rpc/cmd-<id>.js into the mod folder and then rpc/cmd.json ({id, file}); this
// poll (on each page: the game and the shell) reads cmd.json, imports the module (export default async function), runs
// it, and writes the result ({ok, value} or {ok: false, error}) to UI.log as [CA-RPC] lines of at most 350 characters of
// the result text (the game cuts longer log lines). The game reads a file that live.py wrote or changed after the start;
// an import of the same URL comes from the module cache, so each command has its own file (probe on worker 1,
// 2026-12-16). The id of the started command is kept in the test's parameters (CAMailboxStarted), so a new page (a
// world transition, a load) does not run a command again that the earlier page started.
const CA_RPC_DIR = "fs://game/continuous-ages/rpc/";
const CA_RPC_PART = 350;
const caRpc = { busy: false, announced: false, running: false }; // running: a command's code runs now
const caRpcRead = (url) => new Promise((resolve) => {
  const r = new XMLHttpRequest();
  r.onload = () => resolve(r.status == 200 || (r.status == 0 && r.responseText) ? r.responseText : null);
  r.onerror = () => resolve(null);
  try { r.open("GET", url); r.send(); } catch (e) { resolve(null); }
});
const caRpcSend = (record) => console.warn(`[CA-RPC] ${JSON.stringify(record)}`);
setInterval(async () => {
  if (caRpc.busy || Number(caHangParam("CAMailbox", 0)) !== 1) return;
  caRpc.busy = true;
  try {
    if (!caRpc.announced) {
      caRpc.announced = true;
      caRpcSend({ page: UI.isInShell() ? "shell" : "game" });
    }
    const raw = await caRpcRead(`${CA_RPC_DIR}cmd.json`);
    const cmd = raw ? JSON.parse(raw) : null;
    if (cmd && Number(cmd.id) > Math.max(caRpc.last ?? 0, Number(caHangParam("CAMailboxStarted", 0)))) {
      caRpc.last = Number(cmd.id);
      try {
        Automation.setParameter("CurrentTest", "CAMailboxStarted", Number(cmd.id));
      } catch (e) {
        caRpcSend({ pollError: `CAMailboxStarted not kept: ${e}` });
      }
      caRpcSend({ start: Number(cmd.id) }); // a page record after this and no result: the page changed during the call
      let out;
      caRpc.running = true;
      try {
        const m = await import(`${CA_RPC_DIR}${cmd.file}`);
        out = { ok: true, value: await m.default() };
      } catch (e) {
        out = { ok: false, error: String(e?.stack ?? e) };
      }
      let text;
      try {
        text = JSON.stringify(out) ?? JSON.stringify({ ok: true });
      } catch (e) {
        text = JSON.stringify({ ok: false, error: `the result is not JSON: ${e}` });
      }
      const n = Math.max(1, Math.ceil(text.length / CA_RPC_PART));
      for (let i = 0; i < n; i++) caRpcSend({ id: Number(cmd.id), i, n, d: text.slice(i * CA_RPC_PART, (i + 1) * CA_RPC_PART) });
    }
  } catch (e) {
    caRpcSend({ pollError: String(e) });
  }
  caRpc.running = false;
  caRpc.busy = false;
}, 200);
setInterval(() => {
  if (Number(caHangParam("CAHangWatch", 1)) === 0) return;
  const limit = Number(caHangParam("CAHangWatchMs", 20000));
  const now = performance.now();
  if (caHang.saveStart != null && caHang.saveDone == null && now - caHang.saveStart > limit && now - caHang.lastTurnEvent > limit
      && caHang.reportedFor !== caHang.saveStart) {
    caHang.reportedFor = caHang.saveStart; // one record per open save
    caHangDetected("hang");
  }
}, 2000);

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
// Resource plots per type, map-wide, at the age end (design goal 1: old resources stay on the map). The
// transition script counts them again after the load (RELOADRES); iterate.py compares the two. Parts of 20:
// the longest short name (SILVER_DISTANT_LANDS) keeps a part under 800 characters (UI.log cuts at about 1000).
function logResources(age) {
  const counts = new Map();
  const w = GameplayMap.getGridWidth(), h = GameplayMap.getGridHeight();
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const r = GameplayMap.getResourceType(x, y);
      if (r === ResourceTypes.NO_RESOURCE) continue;
      const t = (GameInfo.Resources.lookup(r)?.ResourceType ?? `#${r}`).replace(/^RESOURCE_/, "");
      counts.set(t, (counts.get(t) ?? 0) + 1);
    }
  }
  const list = [...counts].sort((a, b) => (a[0] < b[0] ? -1 : 1));
  for (let i = 0; i === 0 || i < list.length; i += 20) {
    console.warn(`[CA-CHECK][RESOURCES] ${JSON.stringify({ when: "end", age, part: i / 20, plots: list.slice(i, i + 20) })}`);
  }
}
// A node counts as done at depth 1 (the same rule as nodeDone in ca-checks.js; this module has its own copy).
function nodeDone(playerId, hash) {
  const S = ProgressionTreeNodeState;
  const s = Game.ProgressionTrees.getNodeState(playerId, hash);
  if (s >= S.NODE_STATE_FULLY_UNLOCKED || s === S.NODE_STATE_UNLOCKED) return true;
  return s === S.NODE_STATE_IN_PROGRESS && (Game.ProgressionTrees.getNode(playerId, hash)?.depthUnlocked ?? 0) >= 1;
}
function hasNode(playerId, type) {
  const hash = GameInfo.ProgressionTreeNodes.lookup(type)?.$hash;
  return hash !== undefined && nodeDone(playerId, hash);
}

// Camera auto-pan options (user options, in memory; the options screen saves them, this does not).
// Off by default in the test, to see if the camera pans add wait time; CAAutoPan=1 keeps them on.
const PAN_OPTIONS = ["NotificationCameraPan", "PlayerCombatCameraPan"];
let savedPanOptions = null;
function setPanOptions() {
  try {
    const keep = Automation.getParameter("CurrentTest", "CAAutoPan", 0);
    savedPanOptions ??= Object.fromEntries(PAN_OPTIONS.map((o) => [o, UI.getOption("user", "Interface", o)]));
    if (!keep) for (const o of PAN_OPTIONS) UI.setOption("user", "Interface", o, 0);
    const now = Object.fromEntries(PAN_OPTIONS.map((o) => [o, UI.getOption("user", "Interface", o)]));
    const transition = Configuration.getGame()?.getValue("AgeTransitionSettingName");
    console.warn(`[CA-CHECK][OPTIONS] ${JSON.stringify({ autoPan: keep ? "on" : "off", before: savedPanOptions, now, transition })}`);
  } catch (e) {
    console.warn(`[CA-CHECK][ERROR] pan options: ${e}`);
  }
}
function restorePanOptions() {
  try {
    for (const [o, v] of Object.entries(savedPanOptions ?? {})) UI.setOption("user", "Interface", o, v);
  } catch (e) {
    console.warn(`[CA-CHECK][ERROR] pan options restore: ${e}`);
  }
}

class AutomationTestCAPlayAges extends AutomationBasePlayGame {
  listener = (command, ...args) => {
    this.onAutomationEvent(command, args);
  };
  register() {
    engine.on("Automation-Test-CAPlayAges", this.listener);
  }
  onAutomationEvent(command, ...args) {
    Automation.log(`CAPlayAges: event ${command}`);
    Shared_OnAutomationEvent(args);
    if (command === "Run") {
      if (args !== null && args.length > 0 && args[0] == "Restart") {
        this.restart();
      } else {
        this.run();
      }
    } else if (command == "PostGameInitialization") {
      this.postGameInitialization(args);
    } else if (command == "GameStarted") {
      setPanOptions();
      this.gameStarted();
    } else if (command == "Stop") {
      restorePanOptions();
      this.stop();
    }
  }
  // Test parameter CATransitionSetting: the game's age transition setting (default: the game's,
  // AGE_TRANSITION_SETTING_KEEP_MORE). Set after PlayGame configures the game, before it hosts.
  run(serverType) {
    setPanOptions(); // also here: a resumed game (Resume=1 after LoadGame) sends no GameStarted to this test
    super.run(serverType);
    const setting = Automation.getParameter("CurrentTest", "CATransitionSetting");
    if (setting) {
      GameSetup.setGameParameterValue("AgeTransitionSetting", setting);
      Automation.log(`CAPlayAges: AgeTransitionSetting ${setting}`);
    }
    // Test parameter CACatchUp: the mod's Catch-up Research option (default: CA_CATCHUP_OFF).
    const catchUp = Automation.getParameter("CurrentTest", "CACatchUp");
    if (catchUp) {
      GameSetup.setGameParameterValue("CaCatchUp", catchUp);
      Automation.log(`CAPlayAges: CaCatchUp ${catchUp}`);
    }
    // Test parameter CACivMode: the AI civ choice mode at transitions (default: the game's, Mirroring).
    const civMode = Automation.getParameter("CurrentTest", "CACivMode");
    if (civMode) {
      GameSetup.setGameParameterValue("AgeTransitionCivSelectionMode", civMode);
      Automation.log(`CAPlayAges: AgeTransitionCivSelectionMode ${civMode}`);
    }
  }
  // PlayGame passes the test here. Continue into the next age instead.
  onGameAgeEndedListener() {
    const age = GameInfo.Ages.lookup(Game.age)?.AgeType;
    Automation.log(`CAPlayAges: age ended (${age}, turn ${Game.turn}); starting the transition`);
    console.warn(`[CA-CHECK][TRANSITION] {"turn":${Game.turn},"from":"${age}"}`);
    // State of every civ at the age end, to compare with the first turn of the next age.
    // A failed record must not stop the transition or the test end.
    for (const player of Players.getAlive()) {
      if (!player.isMajor) continue;
      try { this.logAgeEnd(age, player); }
      catch (e) { console.warn(`[CA-CHECK][ERROR] age end, player ${player.id}: ${e}`); }
    }
    try { logResources(age); }
    catch (e) { console.warn(`[CA-CHECK][ERROR] age end resources: ${e}`); }
    // Minor players at the age end (MINORS, when "end"; ca-checks.js), to compare with the RELOADMINOR records.
    if (globalThis.caMinorsRecord) globalThis.caMinorsRecord(Game.turn, "end");
    else console.warn("[CA-CHECK][ERROR] caMinorsRecord is not loaded");
    // The last age has no next age: end the test as PlayGame does.
    if (age === "AGE_MODERN") {
      super.onGameAgeEndedListener();
      return;
    }
    // The mod's civ choice (ui/ca-civ-age.js) before the transition starts.
    if (globalThis.caTransitionCivs) globalThis.caTransitionCivs("automation");
    else console.warn("[CA-CHECK][ERROR] caTransitionCivs is not loaded");
    // File channel: a command that runs now (a scenario phase that ended the age's last turn) sends its result first,
    // up to 15 s. The transition loads a new page, and the result was lost (set 20261217-001127, dlc_node_depth.js
    // 20261217-003656-w4: the age ended during the phase's last turn end, and the transition started at once).
    if (!caRpc.running) {
      engine.call("transitionToNextAge");
      return;
    }
    const t0 = Date.now();
    console.warn(`[CA-RPC] ${JSON.stringify({ transitionWait: true })}`);
    const poll = setInterval(() => {
      if (caRpc.running && Date.now() - t0 < 15000) return;
      clearInterval(poll);
      console.warn(`[CA-RPC] ${JSON.stringify({ transitionWaitMs: Date.now() - t0 })}`);
      engine.call("transitionToNextAge");
    }, 100);
  }
  logAgeEnd(age, player) {
    let techs = 0, civics = 0;
    const civicNodes = [], techNodes = [];
    for (const node of GameInfo.ProgressionTreeNodes) {
      if (!nodeDone(player.id, node.$hash)) continue; // depth 1 counts
      const system = GameInfo.ProgressionTrees.lookup(node.ProgressionTree)?.SystemType;
      if (system === "SYSTEM_TECH") { techs++; techNodes.push(node.ProgressionTreeNodeType.replace("NODE_TECH_", "")); }
      else if (system === "SYSTEM_CULTURE") { civics++; civicNodes.push(node.ProgressionTreeNodeType.replace("NODE_CIVIC_", "")); }
    }
    let cities = 0, towns = 0;
    for (const id of player.Cities?.getCityIds() ?? []) {
      if (Cities.get(id)?.isTown) towns++; else cities++;
    }
    const has = (t) => hasNode(player.id, t);
    const civAge = has("NODE_TECH_CA_MODERN_BREAKTHROUGH") ? "MO" : has("NODE_TECH_CA_EXPLORATION_BREAKTHROUGH") ? "EX" : "AQ";
    const civicAge = has("NODE_CIVIC_CA_MODERN_BREAKTHROUGH") ? "MO" : has("NODE_CIVIC_CA_EXPLORATION_BREAKTHROUGH") ? "EX" : "AQ";
    console.warn(`[CA-CHECK][AGEEND] ${JSON.stringify({
      age, turn: Game.turn, id: player.id, civAge, civicAge, gold: Math.round(player.Treasury?.goldBalance ?? -1),
      influence: Math.round(player.DiplomacyTreasury?.diplomacyBalance ?? -1), cities, towns,
      units: (player.Units?.getUnitIds() ?? []).length, techs, civics, ...cultureState(player), ...growthState(player) })}`);
    logChunks("CIVICS", { when: "end", age, id: player.id }, "nodes", civicNodes);
    // The names of the completed techs: a tech count that falls at the load then names its techs (7 Dec 2026: "techs
    // 22 -> 21" had no name, and an investigation found Iron Working, Gauls DLC depth 2 in the Antiquity world only).
    logChunks("TECHS", { when: "end", age, id: player.id }, "nodes", techNodes);
    logChunks("UNITS", { when: "end", age, id: player.id }, "types", unitTypes(player));
    logChunks("POLICIES", { when: "end", age, id: player.id }, "types", policyNames(player));
    logConstructibles("CONS", player, { when: "end", age });
    this.logArmiesEnd(age, player);
  }
  // Each commander at the age end: its army count, the types in its army, and the units on and next to its plot
  // (ARMYEND; compare with the transition script's ARMIES records: where the packed units went).
  logArmiesEnd(age, player) {
    try {
      const short = (u) => (GameInfo.Units.lookup(u?.type)?.UnitType ?? "?").replace(/^UNIT_/, "");
      const units = (player.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u != null);
      for (const c of units.filter((u) => u.isCommanderUnit)) {
        const army = Armies.get(c.armyId);
        const inArmy = units.filter((u) => u !== c && !u.isCommanderUnit && u.armyId?.id >= 0 && u.armyId?.id == c.armyId?.id);
        const near = units.filter((u) => u !== c && !inArmy.includes(u) && u.location.x >= 0
          && GameplayMap.getPlotDistance(u.location.x, u.location.y, c.location.x, c.location.y) <= 1);
        console.warn(`[CA-CHECK][ARMYEND] ${JSON.stringify({ age, turn: Game.turn, id: player.id, type: short(c),
          at: `${c.location.x},${c.location.y}`, count: army?.unitCount ?? null,
          packed: inArmy.map((u) => `${short(u)}@${u.location.x},${u.location.y}`).slice(0, 6),
          near: near.map((u) => `${short(u)}@${u.location.x},${u.location.y}/a${u.armyId?.id}`).slice(0, 6) })}`);
      }
    } catch (e) {
      console.warn(`[CA-CHECK][ERROR] armies at the age end, player ${player.id}: ${e}`);
    }
  }
}

const handler = new AutomationTestCAPlayAges();
handler.register();

// Continuous Ages automation test "CALive": a live game for scripted tests (generator/live.py). It sets up
// and hosts the game as CAPlayAges does (suite parameters: Player<i>Civ, HumanPlayers=1, seeds, map), but it
// does not start autoplay: slot 0 stays human and a script drives it through the UI debugger (port 9444).
// The helpers below exist only in test builds (this file ships only with build_mod.py --checks).
const scenarioLog = (record) => console.warn(`[CA-CHECK][SCENARIO] ${JSON.stringify(record)}`);
// The helpers (globalThis.caLive) are in ca-live.js, which live.py also injects into a normal game. Ending the
// test needs the automation framework, so finish is here: the suite's next test (QuitApp) closes the game.
globalThis.caLive.finish = (ok = true, message = "") => {
  scenarioLog({ finish: ok, message });
  if (ok) PassTest(message); else FailTest(message);
  return ok;
};

class AutomationTestCALive extends AutomationTestCAPlayAges {
  listener = (command, ...args) => {
    this.onAutomationEvent(command, args);
  };
  register() {
    engine.on("Automation-Test-CALive", this.listener);
  }
  postGameInitialization() {
    LogCurrentPlayers();
  }
  gameStarted() {
    Automation.log("CALive: game started; slot 0 is left to the script");
    this.markReady("started");
  }
  // Ready only after the game UI's startup: gameStarted comes before it, and a node grant sent before it is refused
  // (20261216-140620-w1: an Exploration-world start under the load of a 6-worker set; the scenario does not wait
  // for turns there, because the capital already exists). The interface mode stays UNSET until that startup.
  markReady(how) {
    const t0 = Date.now();
    const done = () => {
      globalThis.caLive.ready = true;
      scenarioLog({ ready: true, how, turn: Game.turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType,
                    localPlayer: GameContext.localPlayerID, uiWaitMs: Date.now() - t0, mode: InterfaceMode.getCurrent() });
    };
    const poll = () => {
      if (InterfaceMode.getCurrent() !== "INTERFACEMODE_UNSET" || Date.now() - t0 > 60000) done();
      else setTimeout(poll, 250);
    };
    poll();
  }
  // The base test passes (ends) when it is restarted in the shell after the game started, and starts autoplay
  // when it resumes a game. A live game goes to the shell at a world transition (the civ selection screen), and
  // the script makes the choice there: wait. After the load, mark the game ready without autoplay.
  restart() {
    if (UI.isInShell()) {
      const started = Automation.getParameter("CurrentTest", "HasStarted");
      if (started !== null && started != 0) {
        Automation.log("CALive: in the shell after the game started (a world transition); waiting for the script");
        return;
      }
      this.run();
      return;
    }
    this.resumeGame();
  }
  resumeGame() {
    Automation.log("CALive: game resumed (a load or a world transition); slot 0 is left to the script");
    this.markReady("resumed");
  }
  stop() {
    super.stop();
  }
}
new AutomationTestCALive().register();
Automation.setScriptHasLoaded("ca-automation");
