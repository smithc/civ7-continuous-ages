# Running parallel game workers

[Documentation home](../../README.md#documentation)

Several test games can run at once on one PC. Each one runs as a **worker** (`generator/gamepool.py`):

```
cd generator
python gamepool.py check                       # READY? (Steam, the game, the Documents setting)
python iterate.py <suite and flags> --worker 1 # as any iterate.py run, in worker 1
python live.py --worker 3 all                  # the live scenarios, in worker 3
python regression.py run --workers 6           # the release set, 6 games at once
python regression.py run --worker-ids 2,4,6    # the release set on these workers only; games of other workers may run
python gamepool.py status                      # each worker: game process, turn, last log change
```

### How it works

- **Own user folders.** A worker is the folder `build/workers/w<N>/`. Its `profile/` folder is a small
  copy of a Windows user profile. The worker's game runs with `USERPROFILE`, `LOCALAPPDATA`, `APPDATA`
  and `TEMP` in that folder. The game finds its folders with `SHGetKnownFolderPath`, and that call
  expands `%USERPROFILE%` from the process environment. So each worker has its own Logs, Mods, option
  files, crash dumps and Saves. A new worker gets a copy of the real user's game folder (options, the
  Mods database, legal and account caches; not Logs, dumps or mods).
- **Own build and run folder.** `iterate.py --worker N` builds in `build/workers/w<N>/build/`
  (`build_mod.py --out`), installs into the worker's Mods folder, and writes `build/iterations/<time>-w<N>/`.
  `live.py --worker N` writes `build/scenarios/<time>-w<N>/`. The real Mods folder (the mod the user
  plays) does not change.
- **No Steam launch.** The worker starts `Civ7_Win64_DX12_FinalRelease.exe -autojson <suite>
  -bypassStartButton` itself, with `SteamAppId=1295660` in the environment. With that variable,
  `SteamAPI_RestartAppIfNecessary` (in `steam_api64.dll`) does not hand the launch to Steam, as when
  Steam starts the game. The game still connects to the Steam client: Steam must run and own the game.
  One Steam client serves every worker.
- **Shared parts.** The game install, the Steam client, and the GPU shader caches
  (`%LOCALAPPDATA%\D3DSCache`, `NVIDIA`, `AMD`: each worker has a directory junction to the real folder,
  so a new worker does not compile every shader again). Every program on the PC already uses these
  caches at the same time. Windows Error Reporting writes all dumps to the real user's `CrashDumps`
  folder; a worker run reads there only the dumps with its own game's process id in the name.
- **Test saves.** Before a game starts, a worker run copies every `CA_*.Civ7Save` of the real
  `Saves\Single` folder into the worker's own Saves folder (the from-save suites and the save load test
  need them).
- **Same results.** The same build, seed and flags give byte-identical CSV logs in a worker, alone or
  next to other workers, and in a run without a worker (2026-11-01: `Player_Stats`, `RandCalls`,
  `CityBuildQueue`, `CombatLog`, `Player_Legacies` of 20261101-145822-w1, -150407-w1 and -150427-w2).

### The Documents setting (outside the repo)

The game keeps its saves in `Documents\My Games\Sid Meier's Civilization VII\Saves`. Windows reads the
Documents folder from the registry, `HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell
Folders`, values `Personal` and `{F42EE2D3-909F-4907-8871-4C22FC0BF756}`. The Windows default is
`%USERPROFILE%\Documents`, which follows a worker. OneDrive's folder backup writes a full path there
(`C:\Users\<you>\OneDrive\Documents`), and no environment variable can move a full path. Then every
worker gets the same Saves folder, and the autosaves of parallel games (`AutoSave_<age>_<turn>`) overwrite
each other, and each game's "keep the last 10" deletes the other games' autosaves.

`python gamepool.py setup-documents --yes` writes the same folder in the `%USERPROFILE%` form
(`%USERPROFILE%\OneDrive\Documents`, type `REG_EXPAND_SZ`, the form that Windows uses for AppData,
Downloads and the other folders). Normal programs still get the same folder. Only a process with another
`USERPROFILE` (a worker's game) gets another one. It is a change to the user's Windows settings, not to
the repo:

- **Check it on each PC, and after a Windows or OneDrive change.** `python gamepool.py check` shows the
  registry values, the folder of normal programs and of worker 1, and READY or NOT READY. `iterate.py
  --worker`, `live.py --worker` and `regression.py run` make the same check before they start a game, and
  stop with `NOT READY` and the fix (no run folder). One worker at a time can run without the setting with
  `CIV7_ALLOW_SHARED_SAVES=1` (its saves then go to the real Saves folder, as in a run without a worker).
- **Without the change** (another PC, or Documents outside the user profile), runs without `--worker`
  work as before, one at a time.
- `python gamepool.py setup-documents` without `--yes` shows the change. With `--yes` it saves the old
  values once to `build/workers/documents-registry-backup.json`, writes the new ones, and checks that
  normal programs still get the same folder (if not, it writes the old values back at once).
- `python gamepool.py restore-documents --yes` writes the full path again (the form that OneDrive wrote).
- On the development PC, the change was made on 2026-11-01 (`C:\Users\smith\OneDrive\Documents` to
  `%USERPROFILE%\OneDrive\Documents`). After it: normal programs and the legacy `Shell Folders` key had
  the same path as before, and OneDrive's `KfmFoldersProtectedNow` (3584: Desktop, Documents, Pictures)
  did not change.

### Limits

- **Port 9444** (the UI debugger that `live.py` drives) has room for one game: the first game that
  starts gets it, and the others run without it. Autoplay workers set `UIDebugger 0`; a live worker on the port sets
  `UIDebugger 1`, and `live.py` refuses to start, and stops waiting, when another process holds the port.
  So only one live game on the port runs at a time. The file channel (`live.py --worker N --mailbox`, since
  2026-12-16; [Scenarios](scenarios.md#how-live-tests-work)) needs no port: its games set `UIDebugger 0`, and several
  run at once. The regression set runs the live list so, in three parts.
- **Runs without `--worker`** start the game through Steam, which starts no second game; they refuse to
  start while any game runs, also a worker's. Do not start workers during such a run either: its runner
  follows the first game process that it finds.
- **`ui_test.py`** takes screenshots of the whole screen: it has no worker mode. Run it alone.
- **Never while the user plays.** A worker does not touch the user's folders, but its game takes CPU and
  GPU. `regression.py` refuses to start while a game runs that no worker started.
- **Delete a worker only with `python gamepool.py reset N`.** It removes the shader-cache junctions
  first: some delete tools follow a junction and empty its target (the real cache folder).

### Why these settings

Measured on the development PC (24 cores, 64 GB, RTX 5090), November 2026, on games 1.5.0 and 1.5.1:

- **Six workers at minimum graphics.** The game does its turn work once per frame, so a frame cap slows
  the turns and cheaper frames make them faster. Minimum quality almost doubles the frames per second;
  then the CPU is the limit. In a study of the base game (100 Antiquity turns per game), 6 games at
  minimum quality with no frame cap and VSync off played 4.0 turns per second in total, against 1.0 for
  one game alone at High. All settings gave byte-identical CSV logs. So `regression.py` uses 6 workers by
  default, and `gamepool.prepare()` writes minimum graphics, no frame cap, VSync off and no camera
  movement into each worker's option files (`WORKER_APP_OPTIONS`, `WORKER_GRAPHICS`,
  `WORKER_USER_OPTIONS`).
- **Slowdown.** With 6 workers each game plays about 1.7 times slower than alone; the human slot about 1.1
  times. `regression.py` uses this factor for its time estimate (`SLOWDOWN_6`). The release sets on game
  1.5.1 took 78 to 91 minutes on 6 workers.
- **Priority and lifetime.** The game changes its own priority class, and the game whose window had the
  focus ran at BelowNormal and played about half as fast. `run_autoplay.ps1` puts a worker's game into a
  Windows job object with a priority limit of Normal. The limit needs the "increase scheduling priority"
  privilege (an elevated shell has it); without it, the runner sets Normal every 5 seconds. The job also
  ends the game when its runner ends in any way (since 2026-12-04), so a worker game does not run on
  without its runner.
- **Hangs.** The priority hold does not stop the base game's autosave hang. The runner closes a hung game,
  and `regression.py` runs the item once more (see [Hangs and crashes](tools.md#hangs-and-crashes-in-test-games)).
