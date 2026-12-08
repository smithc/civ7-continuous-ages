// Probe (build_mod.py --probe scenarioscript, test builds only): does the game load a script that the modinfo declares
// with the action ScenarioScripts, and which game events reach it? A gameplay context that gets GameAgeEnded could write
// the unit inventory in a multiplayer game too (the UI writer is single player only). The same file is also declared
// under UIScripts: its records there (context "ui") show that the file parses, so a missing "gameplay" record means "not
// loaded", not "broken". It only logs [CA-CHECK][PROBE] records (Scripting.log for a gameplay context, UI.log for the
// UI); it changes no game state.
(function () {
  const context = typeof document !== "undefined" ? "ui" : "gameplay";
  const turnNow = () => { try { return Game.turn; } catch (e) { return null; } };
  const log = (event, extra = {}) => {
    const rec = { probe: "scenarioscript", context, event, turn: turnNow(), ...extra };
    try {
      if (context === "ui") console.warn(`[CA-CHECK][PROBE] ${JSON.stringify(rec)}`);
      else console.log(`[CA-CHECK][PROBE] ${JSON.stringify(rec)}`);
    } catch (e) { /* no console */ }
  };
  let identity = null;
  try { identity = typeof Players?.get?.(0)?.Identity?.changeNarrativeTagPoints; } catch (e) { identity = `error ${e}`; }
  log("loaded", { identity, engine: typeof engine });
  const EVENTS = ["TurnBegin", "TurnEnd", "PlayerTurnActivated", "PlayerTurnDeactivated", "UnitAddedToMap", "UnitRemovedFromMap",
    "GameAgeLastTurn", "GameAgeEnded"];
  const seen = new Set();
  for (const ev of EVENTS) {
    try {
      engine.on(ev, () => {
        const key = `${ev}|${turnNow()}`;
        if (seen.has(key)) return;  // once per event and turn
        seen.add(key);
        log(ev);
      });
    } catch (e) {
      log("subscribeError", { ev, error: `${e}` });
    }
  }
})();
