// Continuous Ages: helpers for live tests (generator/live.py), in test builds only (build_mod.py --checks).
// globalThis.caLive is used by scenario scripts that live.py runs in the game's UI context. Two ways in:
//   - the automation test "CALive" (checks/ca-automation.js imports this file): a game that a suite sets up;
//   - a normal game that live.py hosts from the main menu (live.py start --manual): live.py injects this file's
//     text after each page load, so the human's own screens (the age-end and civ selection screens) run as in
//     a player's game. The automation test cannot do that: it chooses the human's civ at a transition at random.
// No imports, and safe to run twice (the second run does nothing).
(() => {
  if (globalThis.caLive?.version === 1) return;
  const log = (record) => console.warn(`[CA-CHECK][SCENARIO] ${JSON.stringify(record)}`);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const localId = () => GameContext.localPlayerID;
  const capitalOf = (pid) => (Players.get(pid)?.Cities?.getCityIds() ?? []).find((id) => Cities.get(id)?.isCapital);
  // A node counts as done at depth 1 (the same rule as nodeDone in ca-checks.js).
  const nodeDone = (pid, hash) => {
    const S = ProgressionTreeNodeState;
    const s = Game.ProgressionTrees.getNodeState(pid, hash);
    if (s >= S.NODE_STATE_FULLY_UNLOCKED || s === S.NODE_STATE_UNLOCKED) return true;
    return s === S.NODE_STATE_IN_PROGRESS && (Game.ProgressionTrees.getNode(pid, hash)?.depthUnlocked ?? 0) >= 1;
  };
  function onceEvent(name, test = () => true, timeoutMs = 600000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { engine.off(name, listener); reject(new Error(`timed out waiting for ${name}`)); }, timeoutMs);
      const listener = (data) => {
        if (!test(data)) return;
        clearTimeout(timer);
        engine.off(name, listener);
        resolve(data);
      };
      engine.on(name, listener);
    });
  }
  const caLive = {
    version: 1,
    ready: false,
    ageEnded: false,
    log,
    sleep,
    hasNode(type, pid = localId()) {
      const hash = GameInfo.ProgressionTreeNodes.lookup(type)?.$hash;
      return hash !== undefined && nodeDone(pid, hash);
    },
    // The AI plays slot 0 for about n turns (Autoplay), then gives it back. Autoplay's turn count is not exact
    // (live test: 1 turn from turn 1 played none, 2 from turn 1 reached turn 3, and the turn can move once more
    // after it ends), so this resolves when slot 0's turn is active and the turn has stayed the same for 1 s.
    // The autoplay observes no player (as the autoplay suites, ObserveAs=NONE): with the camera on slot 0 the game draws
    // and animates slot 0's view, and the human-slot suite (--observe 0) plays about 4 times slower per turn
    // (regression.py, item "human"). Suite parameter CALiveObserve=0: observe slot 0, as before 2026-12-16.
    async advance(n = 1) {
      const done = onceEvent("AutoplayEnded");
      Autoplay.setTurns(n);
      Autoplay.setReturnAsPlayer(0);
      Autoplay.setObserveAsPlayer(caLive.observer());
      Autoplay.setActive(true);
      await done;
      let turn = -1, since = 0;
      for (let i = 0; i < 480; i++) {
        await sleep(250);
        const active = Players.get(localId())?.isTurnActive && !Autoplay.isActive;
        if (!active || Game.turn !== turn) {
          turn = active ? Game.turn : -1;
          since = Date.now();
        } else if (Date.now() - since >= 1000) break;
      }
      return Game.turn;
    },
    // The player that advance() observes: PlayerIds.NO_PLAYER, or slot 0 with the suite parameter CALiveObserve=0 (or
    // caLive.observeAs = 0 in a scenario or a normal game, before the call).
    observeAs: null,
    observer() {
      let v = caLive.observeAs;
      try {
        v ??= Automation.getParameter("CurrentTest", "CALiveObserve");
      } catch (e) {
        v = null;
      }
      return v === null || v === undefined || v === "NONE" ? PlayerIds.NO_PLAYER : Number(v);
    },
    // Ends slot 0's turn without the AI (it works with open turn blockers). Right after autoplay the game can ignore
    // the request (live test: the turn stayed the same), so it is sent again while the turn has not ended. Resolves
    // at the next turn, or when the age ends (then no new turn begins).
    // Game 1.5.1: the request waits for three end-turn blockers (on 1.5.0 it did not; live probe 2026-11-10,
    // ocean_damage.js with revealAllPlots): new population, a first meeting and a narrative choice. After the first
    // request, endTurn answers them as a player does (resolveBlockers) and logs each answer.
    async endTurn(timeoutMs = 120000) {
      const turn = Game.turn;
      const t0 = Date.now();
      let lastSend = 0;
      let sends = 0;
      while (Date.now() - t0 < timeoutMs) {
        if (Game.turn > turn || caLive.ageEnded) return Game.turn;
        if (Players.get(localId())?.isTurnActive && Date.now() - lastSend > 4000) {
          if (sends++ > 0) caLive.resolveBlockers();
          GameContext.sendTurnComplete();
          lastSend = Date.now();
        }
        await sleep(500);
      }
      throw new Error(`endTurn: turn ${turn} did not end in ${timeoutMs / 1000} s (end-turn blocker ${caLive.blockerName()})`);
    },
    blockerName() {
      const n = Game.Notifications;
      const b = n.findEndTurnBlocking(localId(), n.getEndTurnBlockingType(localId()));
      const x = b ? n.find(b) : null;
      return x ? n.getTypeName(x.Type) : "none";
    },
    // Answers the end-turn blocker of slot 0, if it is one of these: new population (the first plot that the city may
    // take), a first meeting (the neutral greeting), a narrative choice (the first link that may start). Returns what
    // it did, or null.
    resolveBlockers() {
      const me = localId();
      const n = Game.Notifications;
      const bt = n.getEndTurnBlockingType(me);
      if (bt == EndTurnBlockingTypes.NONE) return null;
      const b = n.findEndTurnBlocking(me, bt);
      const x = b ? n.find(b) : null;
      const type = x ? n.getTypeName(x.Type) : null;
      let did = null;
      try {
        if (bt == EndTurnBlockingTypes.NEW_POPULATION) {
          for (const id of Players.get(me).Cities.getCityIds()) {
            const r = Game.CityCommands.canStart(id, CityCommandTypes.EXPAND, {}, false);
            if (r?.Success && r.Plots?.length) {
              const loc = GameplayMap.getLocationFromIndex(r.Plots[0]);
              Game.CityCommands.sendRequest(id, CityCommandTypes.EXPAND, { X: loc.x, Y: loc.y });
              did = `expand ${loc.x},${loc.y}`;
            }
          }
        } else if (type === "NOTIFICATION_PLAYER_MET") {
          const args = { Player1: me, Player2: x.Player, Type: DiplomacyPlayerFirstMeets.PLAYER_REALATIONSHIP_FIRSTMEET_NEUTRAL };
          if (Game.PlayerOperations.canStart(me, PlayerOperationTypes.RESPOND_DIPLOMATIC_FIRST_MEET, args, false)?.Success) {
            Game.PlayerOperations.sendRequest(me, PlayerOperationTypes.RESPOND_DIPLOMATIC_FIRST_MEET, args);
            did = `first meet ${x.Player}`;
          }
        } else {
          const st = Players.get(me).Stories;
          const id = st?.getFirstPendingDiscoveryLastMetID() ?? st?.getFirstPendingMetId();
          const story = id ? st.find(id) : null;
          const def = story ? GameInfo.NarrativeStories.lookup(story.type) : null;
          for (const l of Array.from(GameInfo.NarrativeStory_Links).filter((k) => def && k.FromNarrativeStoryType == def.NarrativeStoryType)) {
            const args = { TargetType: l.ToNarrativeStoryType, Target: id, Action: PlayerOperationParameters.Activate };
            if (Game.PlayerOperations.canStart(me, PlayerOperationTypes.CHOOSE_NARRATIVE_STORY_DIRECTION, args, false)?.Success) {
              Game.PlayerOperations.sendRequest(me, PlayerOperationTypes.CHOOSE_NARRATIVE_STORY_DIRECTION, args);
              did = `story ${l.ToNarrativeStoryType}`;
              break;
            }
          }
        }
      } catch (e) {
        did = `error ${e}`;
      }
      log({ endTurnBlocker: type, turn: Game.turn, did });
      return did;
    },
    // The age's end as a human reaches it, in a build with short ages (build_mod.py --age-points N): the AI plays
    // slot 0 until the age is 3 points from its end, then slot 0 ends its own turns until the age ends. Autoplay
    // must not run into the age end: in an automation test the game then makes the transition itself, with a random
    // civ for slot 0. Not Game.AgeProgressManager.updateAgeProgressionPoints (a tuner panel call): from the UI it
    // crashed the game in the age-end code (EndAgeNextTurn, AgeOver; 2026-10-31).
    async toAgeEnd(maxTurns = 30) {
      const m = Game.AgeProgressManager;
      const left = () => m.getMaxAgeProgressionPoints() - m.getCurrentAgeProgressionPoints();
      for (let i = 0; i < maxTurns && left() > 3 && !caLive.ageEnded; i++) await caLive.advance(1);
      for (let i = 0; i < 8 && !caLive.ageEnded; i++) await caLive.endTurn();
      return { ageEnded: caLive.ageEnded, turn: Game.turn, points: m.getCurrentAgeProgressionPoints(), max: m.getMaxAgeProgressionPoints() };
    },
    // A phase that ends its turns to the age end takes its "before" counts on the age's last turn, but the game still
    // trains units when that turn ends, before the age ends (20261207-033618-w1: a Warrior finished then; the age-end
    // record had it, the snapshot did not). trainNoUnits makes the player's settlements train nothing more: each one
    // with a unit in its queue gets a project instead (BUILD with InsertMode Exclusive replaces the queue, the operation
    // of project_achievements.js; the project with the most turns left), or, with no project it may start, its unit
    // items are removed (InsertMode RemoveAt, as the base game's build queue panel). Never waits longer than timeoutMs
    // (a hard timer as well). Returns { before, did, left, queues, timedOut, error }: the unit items before and after,
    // and each settlement's whole queue at the end; a phase logs it as a setup check that fails when left is not an
    // empty array (left is null after an error).
    async trainNoUnits(pid = localId(), timeoutMs = 10000) {
      const t0 = Date.now();
      const ids = () => Players.get(pid)?.Cities?.getCityIds() ?? [];
      const isUnit = (e) => e.orderType == OrderTypes.ORDER_TRAIN || e.orderType == OrderTypes.ORDER_FOOD_TRAIN;
      const queueOf = (id) => { try { return Cities.get(id)?.BuildQueue?.getQueue() ?? []; } catch (e) { return []; } };
      const unitItems = () => ids().flatMap((id) => queueOf(id).map((e, i) => ({ e, i }))
        .filter(({ e }) => isUnit(e)).map(({ e, i }) => ({ city: id.id, index: i, unit: GameInfo.Units.lookup(e.unitType)?.UnitType ?? e.unitType })));
      const queues = () => ids().map((id) => ({ city: id.id, town: !!Cities.get(id)?.isTown, items: queueOf(id).map((e) => ({ order: e.orderType,
        unit: GameInfo.Units.lookup(e.unitType)?.UnitType ?? null, constructible: GameInfo.Constructibles.lookup(e.constructibleType)?.ConstructibleType ?? null,
        project: GameInfo.Projects.lookup(e.projectType)?.ProjectType ?? null })) }));
      const out = { before: [], did: [], left: null, queues: null, timedOut: false, ms: 0, error: null };
      const work = async () => {
        out.before = unitItems();
        for (const id of ids()) {
          if (Date.now() - t0 > timeoutMs) { out.timedOut = true; break; }
          try {
            const city = Cities.get(id);
            const mine = out.before.filter((x) => x.city === id.id);
            if (!city || mine.length === 0) continue;
            const projects = Array.from(GameInfo.Projects).filter((p) => !(p.CityOnly && city.isTown)
              && Game.CityOperations.canStart(id, CityOperationTypes.BUILD, { ProjectType: p.$index }, false)?.Success)
              .map((p) => ({ p, turns: city.BuildQueue.getTurnsLeft(p.ProjectType) ?? -1 })).sort((a, b) => b.turns - a.turns);
            if (projects.length) {
              Game.CityOperations.sendRequest(id, CityOperationTypes.BUILD, { ProjectType: projects[0].p.$hash, InsertMode: CityOperationsParametersValues.Exclusive });
              out.did.push({ city: id.id, project: projects[0].p.ProjectType, turns: projects[0].turns });
            } else {
              for (const x of [...mine].sort((a, b) => b.index - a.index)) {
                const args = { InsertMode: CityOperationsParametersValues.RemoveAt, QueueLocation: x.index };
                const ok = !!Game.CityOperations.canStart(id, CityOperationTypes.BUILD, args, false)?.Success;
                if (ok) Game.CityOperations.sendRequest(id, CityOperationTypes.BUILD, args);
                out.did.push({ city: id.id, removed: x.unit, index: x.index, ok });
              }
            }
          } catch (e) { out.did.push({ city: id.id, error: `${e}` }); }
        }
        let left = unitItems();
        while (left.length && Date.now() - t0 < timeoutMs) { await sleep(500); left = unitItems(); }
        if (left.length) out.timedOut = true;
        out.left = left;
      };
      try {
        let timer = null;
        const hard = new Promise((r) => { timer = setTimeout(() => { out.timedOut = true; r(); }, timeoutMs + 3000); });
        await Promise.race([work(), hard]);
        clearTimeout(timer);
      } catch (e) { out.error = `${e}`; out.left = null; }
      try { out.queues = queues(); } catch (e) { out.queues = `error ${e}`; }
      out.ms = Date.now() - t0;
      return out;
    },
    // A cross-check only (a guess from the game's turns left): the units that a player's cities would finish at the end
    // of this turn (the current item is a unit with at most one turn left). Returns { types, read, error }.
    unitsDueAtTurnEnd(pid = localId()) {
      const out = { types: [], read: true, error: null };
      try {
        for (const id of Players.get(pid)?.Cities?.getCityIds() ?? []) {
          const q = Cities.get(id)?.BuildQueue;
          const def = q ? GameInfo.Units.lookup(q.currentProductionTypeHash) : null;
          if (!def) continue;
          const turns = q.getTurnsLeft(def.UnitType);
          if (typeof turns === "number" && turns >= 0 && turns <= 1) out.types.push(def.UnitType);
        }
      } catch (e) { out.read = false; out.error = `${e}`; }
      return out;
    },
    // The engine's answers for training a unit in slot 0's capital (the UI's queries are reliable for slot 0).
    canTrain(unitType, pid = localId()) {
      const city = capitalOf(pid);
      const def = GameInfo.Units.lookup(unitType);
      if (city === undefined || !def) return { city: city !== undefined, unit: !!def };
      const r = Game.CityOperations.canStart(city, CityOperationTypes.BUILD, { UnitType: def.$hash }, false);
      const q = (Game.CityOperations.canStartQuery(city, CityOperationTypes.BUILD, CityQueryType.Unit) ?? []).find((x) => x.index === def.$index)?.result;
      return { ok: !!r?.Success, reasons: r?.FailureReasons ?? [], listed: !!q, queryOk: !!q?.Success, neededUnlock: q?.NeededUnlock,
               buildUnit: GameInfo.Units.lookup(Players.get(pid)?.Units?.getBuildUnit(unitType))?.UnitType ?? null };
    },
    // Debug operations (the game's tuner panels use them); canStart first, so a refusal shows its reasons. The game
    // handles a request a moment later.
    grantNode(type, pid = localId(), fullyUnlock = 0) {
      const args = { ProgressionTreeNodeType: GameInfo.ProgressionTreeNodes.lookup(type)?.$hash, FullyUnlock: fullyUnlock };
      const can = Game.PlayerOperations.canStart(pid, PlayerOperationTypes.GRANT_TREE_NODE, args, false);
      if (can?.Success) Game.PlayerOperations.sendRequest(pid, PlayerOperationTypes.GRANT_TREE_NODE, args);
      return { sent: !!can?.Success, reasons: can?.FailureReasons ?? [] };
    },
    async grantNodeAndWait(type, pid = localId()) {
      caLive.grantNode(type, pid);
      for (let i = 0; i < 10 && !caLive.hasNode(type, pid); i++) await sleep(500);
      return caLive.hasNode(type, pid);
    },
    // CREATE_ELEMENT places a unit only on a plot the player has revealed, and moves it to the nearest valid plot.
    createUnit(type, x, y, pid = localId()) {
      const args = { Kind: "UNIT", Type: type, Location: { x, y }, Owner: pid };
      const can = Game.PlayerOperations.canStart(pid, "CREATE_ELEMENT", args, false);
      Game.PlayerOperations.sendRequest(pid, "CREATE_ELEMENT", args);
      return { canStart: !!can?.Success, reasons: can?.FailureReasons ?? [] };
    },
    // Polls test() every 500 ms until it returns a true value or timeoutMs has passed, and returns its last value.
    // For a request that the game handles a moment later: with several games at once, a fixed wait can end too soon.
    async waitFor(test, timeoutMs = 15000) {
      const t0 = Date.now();
      let value = test();
      while (!value && Date.now() - t0 < timeoutMs) {
        await sleep(500);
        value = test();
      }
      return value;
    },
    // createUnit, then wait (up to timeoutMs) for the new unit of that type. Returns the unit, or null. In regression
    // 20261101-191259 (6 games at once) a ship came more than 2 s after the request (meet_distant.js). A unit id is
    // keyed as the base game's ComponentID.toString does (owner;id;type).
    async createUnitAndWait(type, x, y, pid = localId(), timeoutMs = 15000) {
      const key = (id) => `${id?.owner};${id?.id};${id?.type}`;
      const ids = () => Players.get(pid)?.Units?.getUnitIds() ?? [];
      const old = new Set(ids().map(key));
      caLive.createUnit(type, x, y, pid);
      const fresh = () => ids().filter((id) => !old.has(key(id))).map((id) => Units.get(id))
        .find((u) => u && GameInfo.Units.lookup(u.type)?.UnitType === type) ?? null;
      return await caLive.waitFor(fresh, timeoutMs);
    },
    // A world transition as the human starts it (the legends screen's button) after the age has ended. In a normal
    // game (live.py start --manual) the game then shows the shell's civ selection screen, where live.py makes slot
    // 0's choice; in an automation test the game has already made the transition itself.
    transition() {
      globalThis.caTransitionCivs?.("live");
      log({ transition: true, turn: Game.turn, age: GameInfo.Ages.lookup(Game.age)?.AgeType, ageEnded: caLive.ageEnded });
      setTimeout(() => engine.call("transitionToNextAge"), 1500);  // later: the phase's result first reaches live.py
      return true;
    },
  };
  engine.on("GameAgeEnded", () => { caLive.ageEnded = true; log({ ageEnded: true, turn: Game.turn }); });
  globalThis.caLive = caLive;
})();
