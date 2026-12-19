// Scenario test of rule 5j for the Antiquity Syncretism (the open check "Legacy civ building": Spain built the French
// Empire's Formal Garden 77 turns before its Modern Breakthrough, 20261217-011954-w4). Build: build_mod.py --install
// --checks; suite: ContinuousAgesLive.json --set Player0Civ=<a civ outside its own age> [--set StartAge=...].
// The Antiquity Test of Time tree comes back in the later worlds (its reveal at Chiefdom is in the joined civic tree), and
// its Syncretism gave a legacy civ of that world, with no Breakthrough. Rule 5j now points that node to a copy of the
// grant that counts only in the Antiquity world (negative control: --disable-rule aqsync, with CAExpect=blocked).
//   setup: slot 0 is outside its own age (TRAIT_ANACHRONISTIC_CIV) and has Syncretism candidates; no choice open yet
//   test: Chiefdom and the Antiquity Syncretism granted. Antiquity world: a choice opens (the base game). Later world:
//         no choice opens, also after a turn
//   control (later world): the world's own Syncretism after its Breakthroughs opens a choice (the detection works)
// A choice is open when the engine accepts CHOOSE_SYNCRETISM_INFRASTRUCTURE or CHOOSE_SYNCRETISM_UNITS for a candidate
// (Game.PlayerOperations.canStart, as base-standard/ui/syncretism/syncretism-screen-model.js does).
const me = GameContext.localPlayerID;
const P = Players.get(me);
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const blocked = `${param("CAExpect", "")}` === "blocked";
const checks = [];
const expect = (name, ok, detail = {}) => {
  checks.push({ name, ok: !!ok, detail });
  caLive.log({ scenario: "aq_syncretism", name, ok: !!ok, detail });
};
if (P.Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const civ = GameInfo.Civilizations.lookup(P.civilizationType)?.CivilizationType ?? null;
const KINDS = [[SyncreticChoiceTypes.SYNCRETIC_CHOICE_INFRASTRUCTURE, PlayerOperationTypes.CHOOSE_SYNCRETISM_INFRASTRUCTURE],
  [SyncreticChoiceTypes.SYNCRETIC_CHOICE_UNITS, PlayerOperationTypes.CHOOSE_SYNCRETISM_UNITS]];
const state = () => {
  const out = { candidates: 0, open: [], syncCiv: null };
  for (const [kind, op] of KINDS) {
    const list = Game.Unlocks.getSyncreticCivUnlocksForChoice(me, kind) ?? [];
    out.candidates += list.length;
    for (const c of list) {
      if (Game.PlayerOperations.canStart(me, op, { CivilizationType: c }, false)?.Success) {
        out.open.push(GameInfo.LegacyCivilizationTraits.lookup(c)?.CivilizationType ?? `${c}`);
      }
    }
  }
  try { out.syncCiv = GameInfo.Civilizations.lookup(P.Identity.getSyncreticCivType())?.CivilizationType ?? null; } catch (e) { out.syncCiv = `${e}`; }
  return out;
};
const open = () => state().open.length > 0;
// GameInfo tables have find and filter, but not some.
const anachronistic = GameInfo.CivilizationTraits.find((r) => r.CivilizationType === civ && r.TraitType === "TRAIT_ANACHRONISTIC_CIV") != null;
const s0 = state();
expect("setup: slot 0 is outside its own age and has Syncretism candidates", anachronistic && s0.candidates > 0, { world, civ, anachronistic, s0 });
expect("setup: no Syncretism choice is open before the grants", s0.open.length === 0, s0);

const grant = {};
for (const n of ["NODE_CIVIC_AQ_MAIN_CHIEFDOM", "NODE_CIVIC_AQ_SYNCRETISM_CHOICE"]) grant[n] = await caLive.grantNodeAndWait(n);
expect("setup: Chiefdom and the Antiquity Syncretism granted", Object.values(grant).every((v) => v === true), grant);
let s1 = await caLive.waitFor(() => open() ? state() : null, 8000);
const turn0 = Game.turn;
if (!s1) { await caLive.endTurn(); s1 = await caLive.waitFor(() => open() ? state() : null, 8000); }
s1 = s1 ?? state();
const detail = { world, civ, s1, turns: Game.turn - turn0 };
if (world === "AGE_ANTIQUITY") expect("Antiquity world: the Antiquity Syncretism opens a choice (the base game)", s1.open.length > 0, detail);
else if (blocked) expect("later world: the Antiquity Syncretism still opens a choice (build without the fix)", s1.open.length > 0, detail);
else expect("later world: the Antiquity Syncretism opens no choice, also after a turn", s1.open.length === 0, detail);

// Control: the world's own Syncretism (rule 5j: its Breakthroughs) opens a choice, so the detection above can see one.
if (world !== "AGE_ANTIQUITY" && !blocked) {
  const own = world === "AGE_EXPLORATION"
    ? ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "NODE_CIVIC_CA_EXPLORATION_BREAKTHROUGH", "NODE_CIVIC_EX_SYNCRETISM_CHOICE"]
    : ["NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "NODE_TECH_CA_MODERN_BREAKTHROUGH", "NODE_CIVIC_CA_EXPLORATION_BREAKTHROUGH",
       "NODE_CIVIC_CA_MODERN_BREAKTHROUGH", "NODE_CIVIC_MO_SYNCRETISM_CHOICE"];
  const g2 = {};
  for (const n of own) g2[n] = GameInfo.ProgressionTreeNodes.lookup(n) ? await caLive.grantNodeAndWait(n) : "no node";
  let s2 = await caLive.waitFor(() => open() ? state() : null, 8000);
  if (!s2) { await caLive.endTurn(); s2 = await caLive.waitFor(() => open() ? state() : null, 8000); }
  expect("control: the world's own Syncretism after its Breakthroughs opens a choice", !!s2, { grants: g2, s2: s2 ?? state() });
}
return { ok: checks.every((c) => c.ok), world, civ, failed: checks.filter((c) => !c.ok), checks };
