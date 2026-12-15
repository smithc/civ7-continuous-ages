// Scenario test of the Fleet Commander's unlock (a player report of 2026-12-15: "In the Exploration age, I am unable
// to build fleet commanders"; build: build_mod.py --install --checks; suite: ContinuousAgesLive.json).
// The base game's Antiquity data locks the unit to the trait TRAIT_UNLOCK_FLEET_COMMANDER (Yi Sun-sin only); the
// Exploration data unlocks it with Astronomy. The joined tree loads the Astronomy unlock in the Antiquity world too,
// and rule 2q clears the trait lock there (negative control: --disable-rule traitlock, with CAExpect=blocked).
//   behind the gate: no Fleet Commander in slot 0's capital
//   control: an Antiquity warship can be trained there (the capital is on the coast)
//   past the gate (the Exploration Breakthrough and Astronomy granted): the Fleet Commander can be trained
// CAExpect=blocked: the last step wants the refusal instead (the form for a build without the fix).
const me = GameContext.localPlayerID;
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH";
const ASTRONOMY = "NODE_TECH_EX_ASTRONOMY";
const FC = "UNIT_FLEET_COMMANDER";
const param = (k, d) => { try { return Automation.getParameter("CurrentTest", k) ?? d; } catch (e) { return d; } };
const blocked = `${param("CAExpect", "")}` === "blocked";
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const expect = (name, ok, detail = {}) => {
  checks.push({ name, ok, detail });
  caLive.log({ scenario: "fleet_commander", name, ok, detail });
};
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
const world = GameInfo.Ages.lookup(Game.age)?.AgeType;
const def = GameInfo.Units.lookup(FC);
const data = {
  world,
  traitType: def?.TraitType ?? null,
  unlocks: GameInfo.ProgressionTreeNodeUnlocks.filter((u) => u.TargetType === FC)
    .map((u) => `${u.ProgressionTreeNodeType}${u.RequiredTraitType ? ` (needs ${u.RequiredTraitType})` : ""}`),
  civ: GameInfo.Civilizations.lookup(Players.get(me).civilizationType)?.CivilizationType ?? null,
  replacedBy: GameInfo.UnitReplaces.filter((r) => r.ReplacesUnitType === FC).map((r) => r.CivUniqueUnitType),
};
caLive.log({ scenario: "fleet_commander", data });
expect("the Fleet Commander has the Astronomy unlock in this world", data.unlocks.some((u) => u.startsWith(ASTRONOMY)), data);

// Control: an Antiquity warship without a trait, from an Antiquity tech, proves a coastal capital.
const shipRow = GameInfo.ProgressionTreeNodeUnlocks.find((u) => {
  const d = GameInfo.Units.lookup(u.TargetType);
  return u.TargetKind === "KIND_UNIT" && /^NODE_TECH_AQ_/.test(u.ProgressionTreeNodeType) && d && d.CanTrain && !d.TraitType
    && d.Domain === "DOMAIN_SEA" && d.CoreClass === "CORE_CLASS_MILITARY";
});
if (!shipRow) return { ok: false, error: "no Antiquity warship found", data, checks };
const fc0 = caLive.canTrain(FC);
expect("behind the gate: the Fleet Commander cannot be trained", !fc0.ok && !fc0.queryOk, fc0);
expect(`${shipRow.ProgressionTreeNodeType} granted`, await caLive.grantNodeAndWait(shipRow.ProgressionTreeNodeType));
await settle();
// The civ's own form of the ship (Tonga's Kalia replaces the Galley).
const shipType = caLive.canTrain(shipRow.TargetType).buildUnit ?? shipRow.TargetType;
const ship = { type: shipType, ...caLive.canTrain(shipType) };
expect(`control: ${shipType} can be trained (coastal capital)`, ship.ok, ship);

expect("the Exploration Breakthrough granted", await caLive.grantNodeAndWait(GATE));
expect("Astronomy granted", await caLive.grantNodeAndWait(ASTRONOMY));
await settle();
const fc1 = caLive.canTrain(FC);
if (blocked) expect("past the gate: the Fleet Commander is still refused (build without the fix)", !fc1.ok && !fc1.queryOk, fc1);
else expect("past the gate: the Fleet Commander can be trained", fc1.ok && fc1.queryOk, fc1);
return { ok: checks.every((c) => c.ok), data, failed: checks.filter((c) => !c.ok), checks };
