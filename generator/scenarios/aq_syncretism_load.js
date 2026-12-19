// Scenario test of rule 5j for the Antiquity Syncretism at a transition load (the second form of the open check
// "Legacy civ building": a completed Antiquity Syncretism applied again at the Exploration load, and the AI chose a
// legacy civ on turn 1, e.g. America's Chapel on Exploration turn 9 in 20261217-010943-w5). Build: build_mod.py --install
// --checks --age-points 8 --fast-test 0.01; suite: ContinuousAgesLive.json --set Player0Civ=CIVILIZATION_AMERICA
// --set CACivMode=AGE_TRANSITION_CIV_SELECTION_MODE_PERSISTENCE (a Modern civ: outside its age in both worlds).
// Negative control: --disable-rule aqsync with CAExpect=blocked.
// Phase 1 (Antiquity world): Chiefdom and the Antiquity Syncretism granted; the choice opens (the base game); slot 0
// takes the first open candidate, and no choice stays open. Slot 0 ends its turns to the age end.
// Phase 2 (Exploration world): slot 0 is still America and outside its age; no Syncretism choice opens at the load or
// after a turn (CAExpect=blocked: one opens, the grant applied again).
const me = GameContext.localPlayerID;
const P = Players.get(me);
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "aq_syncretism_load", phase: 1, name, ok: !!ok, detail }); };
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const KINDS = [[SyncreticChoiceTypes.SYNCRETIC_CHOICE_INFRASTRUCTURE, PlayerOperationTypes.CHOOSE_SYNCRETISM_INFRASTRUCTURE],
  [SyncreticChoiceTypes.SYNCRETIC_CHOICE_UNITS, PlayerOperationTypes.CHOOSE_SYNCRETISM_UNITS]];
const openList = () => KINDS.flatMap(([kind, op]) => (Game.Unlocks.getSyncreticCivUnlocksForChoice(me, kind) ?? [])
  .filter((c) => Game.PlayerOperations.canStart(me, op, { CivilizationType: c }, false)?.Success).map((c) => ({ c, op })));
const syncCiv = () => { try { return GameInfo.Civilizations.lookup(P.Identity.getSyncreticCivType())?.CivilizationType ?? null; } catch (e) { return `${e}`; } };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType ?? null;
expect("setup: the Antiquity world, slot 0 outside its own age", world === "AGE_ANTIQUITY"
  && GameInfo.CivilizationTraits.find((r) => r.CivilizationType === civ && r.TraitType === "TRAIT_ANACHRONISTIC_CIV") != null, { world, civ });
const grant = {};
for (const n of ["NODE_CIVIC_AQ_MAIN_CHIEFDOM", "NODE_CIVIC_AQ_SYNCRETISM_CHOICE"]) grant[n] = await caLive.grantNodeAndWait(n);
let opened = await caLive.waitFor(() => openList().length ? openList() : null, 8000);
if (!opened) { await caLive.endTurn(); opened = await caLive.waitFor(() => openList().length ? openList() : null, 8000); }
expect("setup: the Antiquity Syncretism opens a choice in the Antiquity world", !!opened, { grant, open: (opened ?? []).length });
if (opened) {
  const { c, op } = opened[0];
  Game.PlayerOperations.sendRequest(me, op, { CivilizationType: c });
}
const taken = await caLive.waitFor(() => openList().length === 0 && syncCiv() ? syncCiv() : null, 8000);
expect("setup: slot 0 took a legacy civ, and no choice stays open", !!taken, { taken, syncCiv: syncCiv(), open: openList().length });
// To the age end (slot 0 only ends its turns); the game then makes the transition itself.
const m = Game.AgeProgressManager;
const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
for (let i = 0; i < 60 && left() > 0; i++) { try { await caLive.endTurn(60000); } catch (e) { /* the request is sent again */ } }
expect("the age is at its end", left() <= 0, { turn: Game.turn, left: left() });
const before = { civ, syncCiv: syncCiv(), blocked: (() => { try { return `${Automation.getParameter("CurrentTest", "CAExpect") ?? ""}` === "blocked"; } catch (e) { return false; } })() };
setInterval(() => { if (Players.get(me)?.isTurnActive) GameContext.sendTurnComplete(); }, 3000);  // ends with the page
return { ok: checks.every((x) => x.ok), checks, before, transition: { auto: true } };

//// PHASE 2: the Exploration world
const me = GameContext.localPlayerID;
const P = Players.get(me);
const prev = globalThis.caPrev?.[0]?.before ?? {};
const checks = [];
const expect = (name, ok, detail = {}) => { checks.push({ name, ok: !!ok, detail }); caLive.log({ scenario: "aq_syncretism_load", phase: 2, name, ok: !!ok, detail }); };
const KINDS = [[SyncreticChoiceTypes.SYNCRETIC_CHOICE_INFRASTRUCTURE, PlayerOperationTypes.CHOOSE_SYNCRETISM_INFRASTRUCTURE],
  [SyncreticChoiceTypes.SYNCRETIC_CHOICE_UNITS, PlayerOperationTypes.CHOOSE_SYNCRETISM_UNITS]];
// Each civ once (a civ is a candidate of both kinds): the record stays under the log's line limit.
const openList = () => [...new Set(KINDS.flatMap(([kind, op]) => (Game.Unlocks.getSyncreticCivUnlocksForChoice(me, kind) ?? [])
  .filter((c) => Game.PlayerOperations.canStart(me, op, { CivilizationType: c }, false)?.Success)
  .map((c) => GameInfo.LegacyCivilizationTraits.lookup(c)?.CivilizationType ?? `${c}`)))];
const syncCiv = () => { try { return GameInfo.Civilizations.lookup(P.Identity.getSyncreticCivType())?.CivilizationType ?? null; } catch (e) { return `${e}`; } };
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType ?? null;
const candidates = KINDS.reduce((n, [kind]) => n + (Game.Unlocks.getSyncreticCivUnlocksForChoice(me, kind) ?? []).length, 0);
expect("control: the Exploration world, slot 0 kept its civ and is outside its own age, with candidates",
  world === "AGE_EXPLORATION" && civ === prev.civ && candidates > 0
  && GameInfo.CivilizationTraits.find((r) => r.CivilizationType === civ && r.TraitType === "TRAIT_ANACHRONISTIC_CIV") != null, { world, civ, prev, candidates });
await new Promise((r) => setTimeout(r, 4000));
const atLoad = { turn: Game.turn, open: openList(), syncCiv: syncCiv() };
await caLive.endTurn();
await new Promise((r) => setTimeout(r, 4000));
const afterTurn = { turn: Game.turn, open: openList(), syncCiv: syncCiv() };
const detail = { atLoad, afterTurn, prev };
if (prev.blocked) expect("the completed Antiquity Syncretism opens a choice again after the load (build without the fix)",
  atLoad.open.length > 0 || afterTurn.open.length > 0, detail);
else expect("no Syncretism choice opens at the load or after a turn", atLoad.open.length === 0 && afterTurn.open.length === 0, detail);
return { ok: checks.every((x) => x.ok), checks, detail };
