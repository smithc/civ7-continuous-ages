// Scenario test of meeting the civs of the Distant Lands in the Antiquity world (build: build_mod.py --install --checks;
// suite: ContinuousAgesLive.json, Antiquity world, continents map). Two builds:
//   - default (rule 6d): the world has no hemisphere block, so contact is enough, before the gate too (the ocean gate
//     decides who can reach them). CABlock=off (the default).
//   - --disable-rule 6d with CABlock=on: the base game's block; the Exploration baseline's meeting flag
//     (CA_EX_MEET_DISTANT_LAND_CIVS, rule 5) lifts it at the Breakthrough. The steps below describe this build.
// In the Antiquity world the engine does not let a civ meet the civs of the Distant Lands; the per-player effect
// EFFECT_PLAYER_CAN_MEET_DISTANT_LAND_CIVS lifts it (base game: Tonga only). A civ past its Exploration
// Breakthrough has ocean travel, and its ships can reach and see those civs, so it must be able to meet them
// (a player report of 2026-10-30: "I can see their cities ... but I never receive a Diplomatic meeting").
//   behind the gate: a ship on the coast next to a distant civ's capital for 2 turns -> not met
//   past the gate (granted with GRANT_TREE_NODE): the next turn -> met. Only slot 0 has the flag: one side is enough.
// Live findings used here: CREATE_ELEMENT needs a revealed plot and moves the unit to the nearest valid plot.
const me = GameContext.localPlayerID;
const GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH";
// CABlock=on: the build without rule 6d (the world's hemisphere block is on); off (default): rule 6d.
const blockOn = (() => { try { return `${Automation.getParameter("CurrentTest", "CABlock") ?? "off"}` === "on"; } catch (e) { return false; } })();
const SHIP = "UNIT_QUADRIREME";
const checks = [];
const expect = (name, value, want, detail = {}) => {
  checks.push({ name, ok: value === want, value, want, detail });
  caLive.log({ scenario: "meet_distant", name, ok: value === want, value, want, detail });
};
const settle = (ms = 2000) => new Promise((r) => setTimeout(r, ms));
if (Players.get(me).Cities.getCityIds().length === 0) await caLive.advance(2);
const capital = (p) => (p.Cities?.getCityIds() ?? []).map((id) => Cities.get(id)).find((c) => c?.isCapital);
const home = capital(Players.get(me)).location;
const dist = (a, b) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));
const distant = Players.getAlive().filter((p) => p.isMajor && p.id !== me && capital(p) && Players.get(me).isDistantLands(capital(p).location))
  .sort((a, b) => dist(capital(a).location, home) - dist(capital(b).location, home));
if (distant.length === 0) return { ok: false, error: "no major civ in the Distant Lands (map?)" };
const target = distant[0];
const tc = capital(target).location;
// Before any sight of them: not met (both builds). The test of each build compares with this.
expect("not met before any sight of them", Game.Diplomacy.hasMet(me, target.id), false, { target: target.id, tc });
Visibility.revealAllPlots(me);  // CREATE_ELEMENT places units only on revealed plots
await settle();
// The debug map reveal counts as sight. With the block on it meets homeland civs but not a civ of the Distant Lands
// (docs/testing.md); with rule 6d it meets that civ too (20261203-233216-w1), so there it is recorded, and the check
// after the ship's 2 turns covers both ways of sight.
const metAtReveal = Game.Diplomacy.hasMet(me, target.id);
if (blockOn) expect("not met at the start (map revealed)", metAtReveal, false, { target: target.id, tc });
else caLive.log({ scenario: "meet_distant", name: "rule 6d: met at the map reveal (record)", value: metAtReveal, target: target.id });
const coast = [];
for (let dx = -4; dx <= 4; dx++) for (let dy = -4; dy <= 4; dy++) {
  const x = tc.x + dx, y = tc.y + dy;
  if (GameplayMap.isWater(x, y) && GameplayMap.getOwner(x, y) === -1 && (MapUnits.getUnits(x, y)?.length ?? 0) === 0) coast.push({ x, y, d: dist({ x, y }, tc) });
}
coast.sort((a, b) => a.d - b.d);
if (coast.length === 0) return { ok: false, error: "no free water near the target capital", tc };
const ships = () => Players.get(me).Units.getUnitIds().map((id) => Units.get(id))
  .filter((u) => GameInfo.Units.lookup(u.type)?.UnitType === SHIP).map((u) => ({ x: u.location.x, y: u.location.y, d: dist(u.location, tc) }));
// The game creates the unit a moment later. With 6 games at once, a fixed 2 s was too short (regression
// 20261101-191259, run 20261101-200105-w1: the ship came after the check). createUnitAndWait waits up to 15 s.
await caLive.createUnitAndWait(SHIP, coast[0].x, coast[0].y);
const near = ships().filter((s) => s.d <= 4);
expect("behind the gate: a ship near the distant capital", near.length > 0, true, { asked: coast[0], ships: ships() });
await caLive.endTurn();
await caLive.endTurn();
const flag = !!GameInfo.Ages.lookup(Game.age)?.NoVictoriesSecondaryHemisphere;
expect(`the world's hemisphere block is ${blockOn ? "on (no rule 6d)" : "off (rule 6d)"}`, flag, blockOn, { flag });
if (blockOn) expect("behind the gate: not met after 2 turns in sight", Game.Diplomacy.hasMet(me, target.id), false, { ships: ships() });
else expect("rule 6d: met by sight (the map reveal or the ship), before the gate", Game.Diplomacy.hasMet(me, target.id), true, { metAtReveal, ships: ships() });
caLive.grantNode(GATE);
for (let i = 0; i < 10 && !caLive.hasNode(GATE); i++) await settle(500);
expect("gate granted", caLive.hasNode(GATE), true);
await caLive.endTurn();
let met = Game.Diplomacy.hasMet(me, target.id);
let how = "same ship, next turn";
if (!met) {  // a new sight event, in case the engine checks contact only when sight changes
  await caLive.createUnitAndWait(SHIP, coast[Math.min(1, coast.length - 1)].x, coast[Math.min(1, coast.length - 1)].y);
  await caLive.endTurn();
  met = Game.Diplomacy.hasMet(me, target.id);
  how = "second ship, next turn";
}
expect("past the gate: met", met, true, { how, ships: ships() });
return { ok: checks.every((c) => c.ok), target: { id: target.id, capital: tc }, how, failed: checks.filter((c) => !c.ok), checks };
