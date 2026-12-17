"""Game workers: several Civilization VII games at once on one PC, each in its own user folders.

A worker is the folder build/workers/w<N>/. Its profile/ folder is a small copy of a Windows user profile. A game
of worker N runs with USERPROFILE, LOCALAPPDATA, APPDATA and TEMP in that folder, so its Logs, Mods, option files,
crash dumps and Saves are its own. A worker draws at minimum graphics quality (WORKER_GRAPHICS: faster turns).
The GPU shader caches are shared with the real user (SHARED_CACHES). The game
finds its folders with SHGetKnownFolderPath, and that call expands %USERPROFILE% from the process environment
(measured 2026-11-01: 4 games at once, each with the same Player_Stats.csv as a game alone). This module knows the
game, not the mod.

The game starts from its executable, not through Steam. The environment variable SteamAppId keeps
SteamAPI_RestartAppIfNecessary (steam_api64.dll) from handing the launch to Steam, as when Steam starts the game.
The Steam client must run and own the game. One Steam client serves every worker.

Saves: the game keeps its saves in Documents\\My Games\\Sid Meier's Civilization VII\\Saves. Windows reads the
Documents folder from HKCU\\...\\Explorer\\User Shell Folders, value "Personal" (and its GUID twin). The Windows
default is %USERPROFILE%\\Documents, which follows a worker. OneDrive's folder backup writes a full path there
(C:\\Users\\<you>\\OneDrive\\Documents), which no environment variable can move: every worker then shares one
Saves folder, and the autosaves of parallel games (AutoSave_<age>_<turn>) overwrite each other. "setup-documents"
writes the same folder as %USERPROFILE%\\OneDrive\\Documents: normal programs still get the same folder, and each
worker gets its own. This is a change to the user's Windows settings, outside the repo: "check" shows the state,
and every worker run checks it before it starts a game (see docs/development.md, "Parallel games").

  python gamepool.py check [--worker N]       is this PC ready for workers (Steam, game, Documents)?
  python gamepool.py setup-documents [--yes]   dry run, or write Documents as %USERPROFILE%\\... (backup first)
  python gamepool.py restore-documents [--yes] write the full path again (the form OneDrive wrote)
  python gamepool.py prepare N [N ...] [--live]  make or refresh worker folders
  python gamepool.py status                    each worker: game process, turn, last log change
  python gamepool.py env N                     PowerShell lines that make this terminal worker N
  python gamepool.py stop N [N ...]            close the game of a worker (only a game that a worker started)
  python gamepool.py reset N [N ...]           delete worker folders (cache junctions first; the caches stay)
  python gamepool.py dlc-list N                the DLC in worker N's Mods.sqlite and their Disabled value
  python gamepool.py dlc-off N ID [ID ...]     DLC off in worker N only (iterate.py/live.py --dlc-off ID do it per run)
  python gamepool.py dlc-restore N             turn them on again (also done at the run's end and at each prepare)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
# A regression set runs its items from a copy of generator/ (build/regression/<stamp>/source/generator) and sets
# CIV7_REPO_ROOT to the repo: the builds, runs, workers and reports stay in the repo's build/ folder.
REPO = Path(os.environ["CIV7_REPO_ROOT"]).resolve() if os.environ.get("CIV7_REPO_ROOT") else HERE.parent
APP_ID = "1295660"
GAME_DIR = Path(os.environ.get("CIV7_GAME_DIR") or r"C:\Program Files (x86)\Steam\steamapps\common\Sid Meier's Civilization VII")
BIN = GAME_DIR / "Base" / "Binaries" / "Win64"
EXE_NAME = "Civ7_Win64_DX12_FinalRelease.exe"
GAME_SUBDIR = Path("Firaxis Games") / "Sid Meier's Civilization VII"  # in LocalAppData
SAVES_SUBDIR = Path("My Games") / "Sid Meier's Civilization VII" / "Saves" / "Single"  # in Documents
WORKERS = Path(os.environ.get("CIV7_WORKERS_DIR") or REPO / "build" / "workers")
# The real user, also inside a worker (a worker's environment keeps the real values in CIV7_REAL_*).
REAL_PROFILE = Path(os.environ.get("CIV7_REAL_USERPROFILE") or os.environ.get("USERPROFILE") or Path.home())
REAL_LOCALAPPDATA = Path(os.environ.get("CIV7_REAL_LOCALAPPDATA") or os.environ.get("LOCALAPPDATA")
                         or REAL_PROFILE / "AppData" / "Local")
# Not copied into a new worker: run output, crash dumps, and mods (each run installs its own build).
TEMPLATE_SKIP = {"Logs", "dumps", "packagedDumps", "Mods", "Mods-disabled", "PackageTemp", "PendingPackages"}
# GPU shader caches in LocalAppData. A worker links them (directory junctions) to the real user's folders, so a new
# worker does not compile every shader again (a first start took ~40 s longer with an empty cache; NVIDIA\DXCache
# was 18 GB). Every program on the PC already uses these caches at the same time: the driver and Windows control
# the access. Delete a worker only with "gamepool.py reset": it removes the junctions first (some delete tools
# follow a junction and empty its target).
SHARED_CACHES = ("D3DSCache", "NVIDIA", "AMD")
# Worker graphics: minimum quality. A test game does its turn work once per app tick (frame), so cheaper frames
# make faster turns (GPU study of 2026-11-01, base game, 4 games at once, 100 turns: 1.86 s/turn at High, 1.53 at
# minimum quality; byte-identical CSV logs; GPU memory 4.1 -> 1.5 GB per game). A frame cap does the opposite (60 Hz:
# 16% slower, 30 Hz: 76% slower), so workers have no frame cap (WORKER_APP_OPTIONS). Only worker files change; the user's game
# keeps its own settings.
WORKER_GRAPHICS = (
    ("Profile", "Minimum"), ("TextureDetail", 0), ("AssetQuality", 0), ("SSAOQuality", 0), ("ShadowQuality", 0),
    ("WaterQuality", 0), ("WaterSunSpecularEnabled", 0), ("VFXQuality", 0), ("TerrainGeometryQuality", 0),
    ("EnableBloom", 0), ("EnableHeightFog", 0), ("EnableLightPointShadowMaps", 0), ("EnableLightPoints", 0),
    ("EnableRefraction", 0), ("EnableSSR", 0), ("EnableSSShadows", 0), ("OverrideRenderScale", 1), ("RenderScale", 0.5),
    ("VSync", 0))
# No frame cap ("tick continuously"): with cheap frames a game passes 240 fps (468 fps alone), and a turn waits for
# fewer frame times. Measured 2026-11-01 (base game, minimum quality, no camera movement, priority held): one game
# alone 0.95 -> 0.90 s/turn; 6 games 3.8 -> 4.0 turns per second in all. Byte-identical CSV logs.
WORKER_APP_OPTIONS = (("TickIntervalInHZ", 0),)
# Saves without the minimap picture: the game draws it on the GPU for every save, and the rare base-game hang happens
# inside the turn-start autosave (docs/reference/tools.md, Hangs and crashes). Not proven to help; it does not change the game state.
# No camera movement to the local player's combats and no historic-moment animation (they matter in a game observed as
# player 0, such as the human-slot suite; camera only: the same CSV logs). NotificationCameraPan and
# PlayerCombatCameraPan stay as the user has them: the mod's automation test turns them off in memory, and the suite
# ContinuousAgesTransitionPanOn.json (CAAutoPan=1) keeps them on.
WORKER_USER_OPTIONS = (("AddMinimapSnapshotToSaves", 0), ("LookAtPlayerTurnCombat", 0), ("LookAtPlayerOffTurnCombat", 0),
                       ("PlayHistoricMomentAnimation", 0))
# The game sets its own priority class: Normal at start, AboveNormal some seconds later, and BelowNormal when its window
# loses the focus (measured 2026-11-01). With several games, the one that had the focus then runs at BelowNormal and the
# others at AboveNormal; at 100% CPU it plays about half as fast, and the rare save hang came from such games. The game
# sets its class again and again, so a check every 5 s held it only part of the time. A worker's runner
# (run_autoplay.ps1) puts its game into a Windows job object with a priority-class limit: Windows then keeps every
# process of the job at this class and ignores the game's own changes. keep_priority() here is the check-based fallback.
WORKER_PRIORITY = "Normal"
UI_PORT = 9444  # AppOptions UIDebugger: the first game that starts gets the port; the others run without it


# -- suite parameters (--set KEY=VALUE of live.py and iterate.py) ---------------------------------------------------
def raw_value(value: str) -> str:
    """A --set value without the quotes that a caller may have put around it (plain or escaped)."""
    for q in ('\\"', '"'):
        if len(value) >= 2 * len(q) and value.startswith(q) and value.endswith(q):
            return value[len(q):-len(q)]
    return value


def suite_value(value: str) -> str:
    """A --set value as the suite's test string needs it. A value with braces, commas, brackets, '=', quotes or spaces
    (MapScript={base-standard}maps/pangaea-plus.js) must be in quotes, and in the suite's JSON text those quotes are
    escaped (\\"...\\"), as ContinuousAgesEarth.json writes MapScript. 3 Dec 2026: unquoted, the game ignored the map
    without an error (15 runs on the default map); with plain quotes the suite was not valid JSON, and the game started
    without the automation test (main menu and intro videos)."""
    raw = raw_value(value)
    return f'\\"{raw}\\"' if re.search(r'[{}(),="\s]', raw) else raw


# -- The generator source of a run (report headers of iterate.py and live.py) ---------------------------------------
def source_hash(folder: Path) -> str:
    """A hash of a generator folder (every file but .venv and Python caches): the 'Source: hash' of the reports.
    iterate.py hashes its copy source/ of the run, which has the same files."""
    import hashlib
    skip = {".venv", "__pycache__"}
    digest = hashlib.sha256()
    for f in sorted(folder.rglob("*")):
        rel = f.relative_to(folder)
        if f.is_file() and not skip & set(rel.parts) and f.suffix != ".pyc":
            digest.update(rel.as_posix().encode() + b"\0" + f.read_bytes())
    return digest.hexdigest()[:12]


def source_git(folder: Path = HERE) -> str:
    """The git state of the generator that runs: 'branch commit' (+ uncommitted changes in generator/), from the
    generator's own folder, not from REPO: a run from another worktree with CIV7_REPO_ROOT set to the repo named the
    repo's HEAD (gotcha review of 0.9.0, item 1: run 20261207-002500-w2 said 'git de95718', main, for release code).
    A regression set's source copy is no git checkout: the set gives its git state (CIV7_SOURCE_GIT, _BRANCH, _DIRTY)."""
    if os.environ.get("CIV7_SOURCE_GIT"):
        branch = os.environ.get("CIV7_SOURCE_BRANCH", "")
        dirty = os.environ.get("CIV7_SOURCE_DIRTY") == "1"
        return f"{branch + ' ' if branch else ''}{os.environ['CIV7_SOURCE_GIT']}{' + uncommitted changes' if dirty else ''} (regression set copy)"
    git = lambda *a: subprocess.run(["git", "-C", str(folder), *a], capture_output=True, text=True)
    head = git("rev-parse", "--short", "HEAD")
    if head.returncode:
        return f"not a git checkout ({folder})"
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    dirty = bool(git("status", "--porcelain", "--", ".").stdout.strip())
    top = git("rev-parse", "--show-toplevel").stdout.strip()
    where = "" if top and Path(top).resolve() == REPO.resolve() else f" (worktree {top})" if top else ""
    return f"{branch} {head.stdout.strip()}{' + uncommitted changes' if dirty else ''}{where}"


SHELL_FOLDERS =r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
DOCUMENTS_VALUES = ("Personal", "{F42EE2D3-909F-4907-8871-4C22FC0BF756}")
FOLDERID_DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"
SETUP_HINT = ("Parallel games need their own Saves folders. Run 'python gamepool.py check' and "
              "'python gamepool.py setup-documents' in generator/ (docs/development.md, Parallel games).")


# -- Folders and environment ----------------------------------------------------------------------------
def worker() -> int | None:
    """The worker of this process (CIV7_WORKER), or None for the real user folders."""
    v = os.environ.get("CIV7_WORKER")
    return int(v) if v and v.isdigit() and int(v) > 0 else None


def worker_dir(n: int) -> Path:
    return WORKERS / f"w{n}"


def profile(n: int | None = None) -> Path:
    return worker_dir(n) / "profile" if n else REAL_PROFILE


def local_appdata(n: int | None = None) -> Path:
    return profile(n) / "AppData" / "Local" if n else REAL_LOCALAPPDATA


def user_data(n: int | None = None) -> Path:
    """The game's user folder (Logs, Mods, option files) of worker n, or of the real user."""
    return local_appdata(n) / GAME_SUBDIR


def logs(n: int | None = None) -> Path:
    return user_data(n) / "Logs"


def pid_file(n: int) -> Path:
    return worker_dir(n) / "game.pid"


def env(n: int, base: dict | None = None) -> dict:
    """The environment of worker n: its own profile folders, the real ones in CIV7_REAL_*, and SteamAppId."""
    e = dict(os.environ if base is None else base)
    p = profile(n)
    e.update({"USERPROFILE": str(p), "LOCALAPPDATA": str(p / "AppData" / "Local"),
              "APPDATA": str(p / "AppData" / "Roaming"), "TEMP": str(p / "Temp"), "TMP": str(p / "Temp"),
              "CIV7_WORKER": str(n), "CIV7_WORKER_DIR": str(worker_dir(n)),
              "CIV7_REAL_USERPROFILE": str(REAL_PROFILE), "CIV7_REAL_LOCALAPPDATA": str(REAL_LOCALAPPDATA),
              "CIV7_GAME_DIR": str(GAME_DIR), "SteamAppId": APP_ID, "SteamGameId": APP_ID})
    return e


def activate_from_argv(argv: list[str] | None = None) -> int | None:
    """'--worker N' in the command line: this process and its child processes use worker N's folders. Call it
    before path constants that use Path.home() or LOCALAPPDATA. Returns the worker (also one set by CIV7_WORKER)."""
    argv = sys.argv if argv is None else argv
    value = None
    for i, a in enumerate(argv):
        if a == "--worker" and i + 1 < len(argv):
            value = argv[i + 1]
        elif a.startswith("--worker="):
            value = a.split("=", 1)[1]
    if value is None:
        return worker()
    if not value.isdigit() or int(value) < 1:
        raise SystemExit(f"--worker {value}: use a number from 1")
    n = int(value)
    for d in (profile(n) / "AppData" / "Local", profile(n) / "AppData" / "Roaming", profile(n) / "Temp"):
        d.mkdir(parents=True, exist_ok=True)
    os.environ.update(env(n))
    return n


# -- Documents (Saves) ------------------------------------------------------------------------------------
_KNOWN_FOLDER = r'''
import ctypes, sys, uuid
guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(sys.argv[1]).bytes_le)
path = ctypes.c_wchar_p()
hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0x4000, None, ctypes.byref(path))  # KF_FLAG_DONT_VERIFY
print(path.value if hr == 0 else "ERROR 0x%08x" % (hr & 0xffffffff))
ctypes.windll.ole32.CoTaskMemFree(path)
'''


def documents(n: int | None = None) -> Path:
    """The Documents folder that a game of worker n (or of the real user) gets, from the same Windows call the
    game makes, in a child process with that environment."""
    e = env(n) if n else {**os.environ, "USERPROFILE": str(REAL_PROFILE), "LOCALAPPDATA": str(REAL_LOCALAPPDATA)}
    out = subprocess.run([sys.executable, "-I", "-c", _KNOWN_FOLDER, FOLDERID_DOCUMENTS], env=e,
                         capture_output=True, text=True).stdout.strip()
    if not out or out.startswith("ERROR"):
        raise RuntimeError(f"SHGetKnownFolderPath(Documents) failed: {out or 'no output'}")
    return Path(out)


def saves(n: int | None = None) -> Path:
    return documents(n) / SAVES_SUBDIR


def documents_values() -> dict:
    """The raw (unexpanded) Documents values in the registry: {name: (value, type)}."""
    import winreg
    out = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS) as k:
        for name in DOCUMENTS_VALUES:
            try:
                out[name] = winreg.QueryValueEx(k, name)
            except FileNotFoundError:
                out[name] = (None, None)
    return out


def documents_state(n: int = 1) -> dict:
    """Does worker n get its own Documents? ok: yes; else a reason. Also the raw registry values."""
    real, mine = documents(None), documents(n)
    ok = profile(n).resolve() in [mine.resolve(), *mine.resolve().parents]
    reason = "" if ok else (
        f"worker {n} gets the same Documents as the real user ({mine}): every worker would share one Saves folder, "
        "and the autosaves of parallel games would overwrite each other")
    return {"ok": ok, "real": real, "worker": mine, "reason": reason, "values": documents_values()}


def require_documents(n: int) -> str | None:
    """None when worker n has its own Saves folder; else the message for a run that must not start.
    CIV7_ALLOW_SHARED_SAVES=1 allows a shared Saves folder (one worker at a time only)."""
    st = documents_state(n)
    if st["ok"] or os.environ.get("CIV7_ALLOW_SHARED_SAVES") == "1":
        return None
    return f"NOT READY: {st['reason']}. {SETUP_HINT}"


def setup_documents(yes: bool) -> int:
    import winreg
    values = documents_values()
    real_before = documents(None)
    plan = {}
    for name, (value, kind) in values.items():
        if value is None:
            continue
        if "%USERPROFILE%" in value.upper():
            print(f"{name}: {value} (already follows USERPROFILE)")
            continue
        prefix = str(REAL_PROFILE)
        if not value.lower().startswith(prefix.lower() + "\\"):
            print(f"{name}: {value} is not in the user profile ({prefix}). It cannot follow USERPROFILE: parallel games "
                  "would share one Saves folder. Move Documents into the profile, or run one worker at a time "
                  "(CIV7_ALLOW_SHARED_SAVES=1).")
            return 1
        plan[name] = (value, kind, "%USERPROFILE%" + value[len(prefix):])
    if not plan:
        print("Nothing to change.")
        return 0
    for name, (old, kind, new) in plan.items():
        print(f"{name}: {old}  ->  {new}  (REG_EXPAND_SZ)")
    if not yes:
        print("Dry run. Add --yes to write. Normal programs keep the folder " + str(real_before) + ".")
        return 0
    backup = WORKERS / "documents-registry-backup.json"
    WORKERS.mkdir(parents=True, exist_ok=True)
    if not backup.exists():  # the first backup is the original state: never replace it
        backup.write_text(json.dumps({"saved": datetime.now().isoformat(timespec="seconds"), "key": "HKCU\\" + SHELL_FOLDERS,
                                      "values": {k: list(v) for k, v in values.items()}}, indent=1), encoding="utf-8")
        print(f"Backup: {backup}")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS, 0, winreg.KEY_SET_VALUE) as k:
        for name, (_, _, new) in plan.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_EXPAND_SZ, new)
    after = documents(None)
    if after != real_before:  # must never happen: put the old values back at once
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS, 0, winreg.KEY_SET_VALUE) as k:
            for name, (old, kind, _) in plan.items():
                winreg.SetValueEx(k, name, 0, kind, old)
        print(f"ERROR: normal programs would get {after} instead of {real_before}. The old values are back.")
        return 1
    print(f"Written. Normal programs get {after}; worker 1 gets {documents(1)}.")
    return 0


def restore_documents(yes: bool) -> int:
    """Writes the full path again (the form that OneDrive wrote): the folder that normal programs get now."""
    import winreg
    plan = {}
    for name, (value, kind) in documents_values().items():
        if value and "%USERPROFILE%" in value.upper():
            plan[name] = (value, re.sub("%USERPROFILE%", str(REAL_PROFILE).replace("\\", "\\\\"), value, flags=re.I))
    if not plan:
        print("Nothing to restore: no Documents value uses %USERPROFILE%.")
        return 0
    for name, (old, new) in plan.items():
        print(f"{name}: {old}  ->  {new}")
    if not yes:
        print("Dry run. Add --yes to write.")
        return 0
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS, 0, winreg.KEY_SET_VALUE) as k:
        for name, (_, new) in plan.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_EXPAND_SZ, new)
    print("Written.")
    return 0


# -- Worker folders ---------------------------------------------------------------------------------------
def set_option(path: Path, key: str, value) -> None:
    """Sets an option in one of the game's option files (AppOptions.txt, UserOptions.txt): the file lists every
    option, commented out at its default (';Key value'); this writes 'Key value' in its place."""
    raw = path.read_bytes().decode("utf-8", errors="replace") if path.exists() else ""
    nl = "\r\n" if "\r\n" in raw else "\n"  # keep the file's line ends (the game writes CRLF)
    text = raw.replace("\r\n", "\n")
    pattern = re.compile(rf"^[ \t]*;?[ \t]*{re.escape(key)}[ \t]+.*$", re.M)
    if not pattern.search(text):
        raise ValueError(f"{path.name} has no option {key}")
    new = pattern.sub(f"{key} {value}", text, count=1).replace("\n", nl)
    if new != raw:
        with path.open("w", encoding="utf-8", newline="") as f:
            f.write(new)


# A game update disables every mod once: AppOptions [Modding] DisableModsOnStartupVersion ("Incremented version to
# disable mods at startup the first time after an update"). A game whose value is older than the game's own sets
# Mods.Disabled = 1 for each mod in Mods.sqlite, writes the new value, and the main menu shows "Mod settings reset"
# (main-menu.js checkIfModsWereReset). The test mod's automation script then cannot load ("Cannot determine local
# path - fs://game/continuous-ages/ui/ca-automation.js"), and the game waits at the main menu (game 1.5.1, 2026-11-10:
# runs 20261110-113403-w1 and 113404-w2). prepare() therefore copies the highest value of the real user and all workers
# (after one game start on the new version, the other workers do not disable their mods), and enables the mods in the
# worker's own Mods folder (each run installs its build there).
MOD_RESET_OPTION = "DisableModsOnStartupVersion"
# What a run says when the game turned its mod off (iterate.py, run_autoplay.ps1, live.py). Runs 20261110-113403-w1
# and 113404-w2 waited 5 minutes for the hang check and said "HANG FAIL"; prepare() did not enable the mods then
# (added 2026-11-10, commit 5b93c95). An external run-analysis script also matches this text: keep it stable.
MOD_OFF_TEXT = ("the game turned the mod off (after a game update?). A worker run turns its own mods on again at its "
                "start (gamepool.prepare): run it again. A run without --worker uses your own profile: turn the mod "
                "on in Add-ons, then run again")


def mod_off_line(ui_text: str, mod: str, loaded_mark: str) -> str | None:
    """The line of UI.log text that shows that the game turned off the mod in folder `mod`: "Cannot determine local
    path - fs://game/<mod>/...", and no `loaded_mark` in the text (a mod that loaded writes it). Else None."""
    found = re.search(rf"Cannot determine local path - fs://game/{re.escape(mod)}/\S*", ui_text)
    return found.group(0) if found and loaded_mark not in ui_text else None


def read_option(path: Path, key: str) -> str | None:
    """The value of an option that is set (not commented out) in a game option file, or None."""
    if not path.exists():
        return None
    found = re.search(rf"^[ \t]*{re.escape(key)}[ \t]+(\S+)", path.read_bytes().decode("utf-8", errors="replace"), re.M)
    return found.group(1) if found else None


def sync_mod_reset_version(dst: Path) -> int | None:
    """Sets the worker's DisableModsOnStartupVersion to the highest value of the real user and all workers."""
    files = [user_data(None) / "AppOptions.txt"]
    files += [user_data(int(w.name[1:])) / "AppOptions.txt" for w in WORKERS.glob("w*") if w.name[1:].isdigit()]
    values = [int(v) for v in (read_option(f, MOD_RESET_OPTION) for f in files) if v and v.isdigit()]
    if not values or not (dst / "AppOptions.txt").exists():
        return None
    try:
        set_option(dst / "AppOptions.txt", MOD_RESET_OPTION, max(values))
    except ValueError:  # a game version without this option
        return None
    return max(values)


def enable_own_mods(dst: Path) -> list[str]:
    """Enables (Mods.Disabled = 0) the mods whose modinfo is in the worker's own Mods folder. Only while no game of
    the worker runs (the game holds Mods.sqlite)."""
    import sqlite3
    db = dst / "Mods.sqlite"
    if not db.exists():
        return []
    own = (dst / "Mods").as_posix().lower().rstrip("/") + "/"
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT m.ModRowId, m.ModId, f.Path FROM Mods m JOIN ScannedFiles f "
                           "ON f.ScannedFileRowId = m.ScannedFileRowId WHERE m.Disabled != 0").fetchall()
        fix = [(row, mod) for row, mod, path in rows if str(path).replace("\\", "/").lower().startswith(own)]
        for row, _ in fix:
            con.execute("UPDATE Mods SET Disabled = 0 WHERE ModRowId = ?", (row,))
        con.commit()
    finally:
        con.close()
    return [mod for _, mod in fix]


# One DLC off in one worker (iterate.py / live.py --dlc-off ID, for example gaul): the test of a player who owns only
# some DLC (gotcha review of 0.9.0, item 5). The game reads Mods.Disabled of each DLC from the worker's own Mods.sqlite
# (a game update sets it to 1 for every mod, see MOD_RESET_OPTION), so Disabled = 1 there turns the DLC off in that
# worker only. The real user's Mods.sqlite is never written: the functions take a worker number, and refuse a database
# outside that worker's folder. The previous values are kept in build/workers/w<N>/dlc-off.json before the write, and
# restore_dlc() writes them back: at the end of the run, and at the next prepare() of the worker in any case.
def dlc_state_file(n: int) -> Path:
    return worker_dir(n) / "dlc-off.json"


def _worker_mods_db(n: int, db: Path | None) -> Path:
    """The Mods.sqlite to change: the worker's own (default), or a test copy given as db. Never the real user's."""
    if not isinstance(n, int) or n < 1:
        raise ValueError("--dlc-off works only in a worker (--worker N): the real user's DLC settings never change")
    path = Path(db) if db is not None else user_data(n) / "Mods.sqlite"
    real = (user_data(None) / "Mods.sqlite").resolve()
    if path.resolve() == real:
        raise ValueError(f"refused: {path} is the real user's Mods.sqlite")
    if db is None and profile(n).resolve() not in path.resolve().parents:
        raise ValueError(f"refused: {path} is not in worker {n}'s folder")
    return path


def dlc_ids(db: Path) -> dict[str, list[tuple[int, int, str]]]:
    """The DLC in a Mods.sqlite: {ModId: [(ModRowId, Disabled, modinfo path)]}, for the mods whose modinfo is in the
    game's DLC folder (not a user or Workshop mod)."""
    dlc_dir = (GAME_DIR / "DLC").as_posix().lower().rstrip("/") + "/"
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT m.ModRowId, m.ModId, m.Disabled, f.Path FROM Mods m JOIN ScannedFiles f "
                           "ON f.ScannedFileRowId = m.ScannedFileRowId").fetchall()
    finally:
        con.close()
    out: dict[str, list] = {}
    for row, mod, disabled, path in rows:
        if str(path).replace("\\", "/").lower().startswith(dlc_dir):
            out.setdefault(mod, []).append((row, int(disabled or 0), str(path)))
    return out


def dlc_off(n: int, mods: list[str] | tuple[str, ...], db: Path | None = None, state: Path | None = None) -> list[str]:
    """Turns the DLC `mods` (ModIds, for example "gaul") off in worker n's Mods.sqlite (or the test copy db, with its
    state file). The earlier --dlc-off of the worker is restored first. Only while no game of the worker runs (the
    game holds Mods.sqlite). Returns the DLC turned off."""
    path = _worker_mods_db(n, db)
    state = state or dlc_state_file(n)
    restore_dlc(n, db=db, state=state)
    if not mods:
        return []
    if db is None and game_pids(n):
        raise RuntimeError(f"worker {n}'s game runs: --dlc-off changes Mods.sqlite only before the game starts")
    known = dlc_ids(path)
    unknown = [m for m in mods if m not in known]
    if unknown:
        raise ValueError(f"no DLC {', '.join(unknown)} in {path} (DLC there: {', '.join(sorted(known))})")
    saved = {m: [[row, disabled] for row, disabled, _ in known[m]] for m in mods}
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"db": str(path), "saved": saved, "time": time.time()}, indent=1), encoding="utf-8")
    con = sqlite3.connect(path)
    try:
        for m in mods:
            con.execute("UPDATE Mods SET Disabled = 1 WHERE ModId = ? AND ModRowId IN (%s)" % ",".join("?" * len(saved[m])),
                        (m, *[row for row, _ in saved[m]]))
        con.commit()
    finally:
        con.close()
    return list(mods)


def restore_dlc(n: int, db: Path | None = None, state: Path | None = None) -> list[str]:
    """Writes back the Disabled values that dlc_off() saved for worker n, and deletes its state file. Nothing to do
    without a state file. A locked database (the worker's game still runs) keeps the state file for the next try."""
    state = state or dlc_state_file(n)
    if not state.exists():
        return []
    rec = json.loads(state.read_text(encoding="utf-8"))
    path = _worker_mods_db(n, db if db is not None else Path(rec["db"]))
    if db is None and user_data(n).resolve() not in path.resolve().parents:
        raise ValueError(f"refused: the state file {state} names {path}, not worker {n}'s Mods.sqlite")
    if db is None and game_pids(n):  # the game writes Mods.sqlite too: change it only while the worker's game is closed
        raise RuntimeError(f"worker {n}'s game still runs")
    con = sqlite3.connect(path, timeout=5)
    try:
        for m, rows in rec["saved"].items():
            for row, disabled in rows:
                con.execute("UPDATE Mods SET Disabled = ? WHERE ModRowId = ? AND ModId = ?", (disabled, row, m))
        con.commit()
    finally:
        con.close()
    state.unlink()
    return list(rec["saved"])


def try_restore_dlc(n: int | None) -> None:
    """restore_dlc() at the end of a run, with a message; a failure leaves the state file for the next prepare()."""
    if not n:
        return
    try:
        back = restore_dlc(n)
        if back:
            print(f"Worker {n}: DLC on again: {', '.join(back)}")
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as e:
        print(f"Worker {n}: could not turn the DLC on again now ({e}); the next prepare of the worker does it")


def prepare(n: int, live: bool = False, copy_saves: tuple[str, ...] = (), dlc: tuple[str, ...] = ()) -> dict:
    """Makes or refreshes worker n. A new worker gets a copy of the real user's game folder (options, the Mods
    database, legal and account caches; not Logs, dumps or mods). Each call sets UIDebugger (1 only for a live
    game: port 9444 must belong to the game that live.py drives), windowed mode, no frame cap
    (WORKER_APP_OPTIONS), minimum graphics quality and VSync off (WORKER_GRAPHICS), saves without a minimap picture
    and no automatic camera movement (WORKER_USER_OPTIONS), and copies the real saves that
    match copy_saves (for example the test saves CA_*.Civ7Save) into the worker's own Saves folder. It turns the DLC
    of an earlier --dlc-off on again, and then the DLC in dlc off (dlc_off)."""
    src = user_data(None)
    dst = user_data(n)
    for d in (profile(n) / "AppData" / "Local", profile(n) / "AppData" / "Roaming", profile(n) / "Temp"):
        d.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        if not (src / "AppOptions.txt").exists():
            raise RuntimeError(f"No game user folder at {src}: start the game once normally first.")
        shutil.copytree(src, dst, ignore=lambda d, names: [x for x in names if Path(d) == src and x in TEMPLATE_SKIP])
    (dst / "Mods").mkdir(exist_ok=True)
    link_caches(n)
    set_option(dst / "AppOptions.txt", "UIDebugger", 1 if live else 0)
    set_option(dst / "AppOptions.txt", "FullScreen", 0)
    for key, value in WORKER_APP_OPTIONS:
        set_option(dst / "AppOptions.txt", key, value)
    for key, value in WORKER_GRAPHICS:
        set_option(dst / "GraphicsOptions.txt", key, value)
    for key, value in WORKER_USER_OPTIONS:
        set_option(dst / "UserOptions.txt", key, value)
    sync_mod_reset_version(dst)
    enabled = enable_own_mods(dst)
    if enabled:
        print(f"Worker {n}: enabled its own mods again (a game update had disabled them): {', '.join(enabled)}")
    back = restore_dlc(n)  # an earlier --dlc-off whose run did not turn it on again
    if back:
        print(f"Worker {n}: DLC on again (left off by an earlier --dlc-off): {', '.join(back)}")
    off = dlc_off(n, tuple(dlc)) if dlc else []
    if off:
        print(f"Worker {n}: DLC off for this game (this worker's Mods.sqlite only): {', '.join(off)}")
    own = saves(n)
    real = saves(None)
    copied = []
    if own != real:
        (own / "auto").mkdir(parents=True, exist_ok=True)
        for pattern in copy_saves:
            for f in real.glob(pattern):
                t = own / f.name
                if not t.exists() or t.stat().st_mtime < f.stat().st_mtime or t.stat().st_size != f.stat().st_size:
                    shutil.copy2(f, t)
                    copied.append(f.name)
    return {"worker": n, "user_data": dst, "saves": own, "shared_saves": own == real, "copied": copied, "live": live,
            "dlc_off": off}


def link_caches(n: int) -> list[str]:
    """Links the worker's GPU shader caches to the real user's (SHARED_CACHES). A worker's own cache from before
    is replaced: it holds only compiled shaders."""
    linked = []
    for name in SHARED_CACHES:
        real, link = REAL_LOCALAPPDATA / name, local_appdata(n) / name
        if not real.is_dir() or os.path.isjunction(link):
            continue
        if link.exists():
            shutil.rmtree(link)
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"mklink /J {link} {real}: {(r.stdout + r.stderr).strip()}")
        linked.append(name)
    return linked


def reset(n: int) -> None:
    """Deletes worker n's folder: first the cache junctions (os.rmdir removes a junction, not its target)."""
    if game_pids(n):
        raise RuntimeError(f"worker {n}'s game runs: stop it first")
    for name in SHARED_CACHES:
        link = local_appdata(n) / name
        if os.path.isjunction(link):
            os.rmdir(link)
    if worker_dir(n).exists():
        shutil.rmtree(worker_dir(n))


# -- Processes --------------------------------------------------------------------------------------------
def _tasklist(image: str) -> list[tuple[str, int]]:
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return [(m.group(1), int(m.group(2))) for m in re.finditer(r'"([^"]+)","(\d+)"', out)]


def game_pids(n: int | None = None) -> list[int]:
    """Running game processes: all of them, or only the one that worker n started (its pid file)."""
    pids = [pid for name, pid in _tasklist("Civ7_Win64_*") if name.lower().startswith("civ7_win64_")]
    if n is None:
        return pids
    pid = read_pid(n)
    return [pid] if pid in pids else []


def read_pid(n: int) -> int | None:
    try:
        return int(json.loads(pid_file(n).read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def worker_games() -> dict[int, int]:
    """{worker: game process} for each worker whose game runs."""
    pids = set(game_pids())
    out = {}
    for d in sorted(WORKERS.glob("w*")):
        if d.name[1:].isdigit():
            pid = read_pid(int(d.name[1:]))
            if pid in pids:
                out[int(d.name[1:])] = pid
    return out


def other_games() -> list[int]:
    """Game processes that no worker started: the user's own game, or a serial (Steam) test game."""
    mine = set(worker_games().values())
    return [p for p in game_pids() if p not in mine]


def steam_running() -> bool:
    return any(name.lower() == "steam.exe" for name, _ in _tasklist("steam.exe"))


def launch(n: int, args: list[str]) -> subprocess.Popen:
    """Starts the game for worker n (the executable, with the worker's environment) and writes its pid file."""
    proc = subprocess.Popen([str(BIN / EXE_NAME), *args], cwd=str(BIN), env=env(n))
    pid_file(n).write_text(json.dumps({"pid": proc.pid, "started": time.time()}), encoding="utf-8")
    return proc


_PRIORITY_CLASS = {"Idle": 0x40, "BelowNormal": 0x4000, "Normal": 0x20, "AboveNormal": 0x8000, "High": 0x80}


def keep_priority(pid: int, name: str = WORKER_PRIORITY) -> bool:
    """Sets a game process to the worker priority class when it has another one (the game changes its own class at
    start and on focus changes). Returns True when it changed the class."""
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0200 | 0x1000, False, int(pid))  # PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        h = ctypes.c_void_p(h)
        want = _PRIORITY_CLASS[name]
        if k.GetPriorityClass(h) == want:
            return False
        return bool(k.SetPriorityClass(h, want))
    finally:
        k.CloseHandle(h)


def hold_priority_job(pid: int, name: str = WORKER_PRIORITY) -> str:
    """Puts a game process into a new Windows job object with a priority-class limit, as run_autoplay.ps1 does for an
    autoplay game: Windows then keeps the game at this class and ignores the game's own changes (keep_priority, a
    check now and then, holds it only part of the time). The job has no kill-on-close: it stays with the game after this
    process ends (live.py start ends before the game). Returns "" or the error (then only keep_priority holds it)."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    job = k.CreateJobObjectW(None, None)
    if not job:
        return f"CreateJobObject error {ctypes.get_last_error()}"
    info = Basic(LimitFlags=0x20, PriorityClass=_PRIORITY_CLASS[name])  # JOB_OBJECT_LIMIT_PRIORITY_CLASS
    if not k.SetInformationJobObject(job, 2, ctypes.byref(info), ctypes.sizeof(info)):  # JobObjectBasicLimitInformation
        return f"SetInformationJobObject error {ctypes.get_last_error()}"
    h = k.OpenProcess(0x0100 | 0x0001, False, int(pid))  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    if not h:
        return f"OpenProcess error {ctypes.get_last_error()}"
    try:
        if not k.AssignProcessToJobObject(job, h):
            return f"AssignProcessToJobObject error {ctypes.get_last_error()}"
    finally:
        k.CloseHandle(h)
    return ""  # the job handle stays open until this process ends; the job lives on with the game


def close_reporters(parent_pid: int) -> list[int]:
    """Closes the crash reporter that one game started (FiraxisCrashReporter.exe stays after the game exits, also
    without a crash; the crash is already saved in the dumps folder). Other games' reporters stay."""
    ps = (f"Get-CimInstance Win32_Process -Filter \"Name='FiraxisCrashReporter.exe' and ParentProcessId={int(parent_pid)}\" | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return [int(x) for x in out.split() if x.isdigit()]


def port_owner(port: int = UI_PORT) -> int | None:
    """The process that listens on a local TCP port, or None."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] == "TCP" and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
            return int(parts[4])
    return None


def stop(n: int) -> bool:
    """Closes worker n's game (only the process in its pid file, and only if it still runs)."""
    for pid in game_pids(n):
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        close_reporters(pid)
        return True
    return False


# -- Status -------------------------------------------------------------------------------------------------
def last_turn(n: int | None) -> str | None:
    f = logs(n) / "Player_Stats.csv"
    if not f.exists():
        return None
    with f.open("rb") as h:
        h.seek(max(0, f.stat().st_size - 4000))
        lines = h.read().decode("utf-8", errors="replace").splitlines()
    for line in reversed(lines):
        first = line.split(",", 1)[0].strip()
        if first.isdigit():
            return first
    return None


def last_log_change(n: int | None) -> float | None:
    """Minutes since UI.log or RandCalls.csv changed (the runner's hang check watches the same two files)."""
    times = [p.stat().st_mtime for p in (logs(n) / "UI.log", logs(n) / "RandCalls.csv") if p.exists()]
    return (time.time() - max(times)) / 60 if times else None


def status_lines() -> list[str]:
    games = worker_games()
    lines = []
    for d in sorted(WORKERS.glob("w*"), key=lambda p: int(p.name[1:]) if p.name[1:].isdigit() else 0):
        if not d.name[1:].isdigit():
            continue
        n = int(d.name[1:])
        change = last_log_change(n)
        state = f"game {games[n]}" if n in games else "no game"
        lines.append(f"worker {n}: {state}; turn {last_turn(n) or '-'} (Player_Stats.csv; it restarts in each age); "
                     f"logs changed {f'{change:.1f} min ago' if change is not None else '-'}")
    others = other_games()
    if others:
        lines.append(f"other game processes (not a worker's): {others}")
    return lines or ["No workers yet (build/workers is empty)."]


def check(n: int) -> int:
    ok = True
    exe = BIN / EXE_NAME
    print(f"Game executable: {exe} ({'found' if exe.exists() else 'NOT FOUND (set CIV7_GAME_DIR)'})")
    ok &= exe.exists()
    st = steam_running()
    print(f"Steam client: {'runs' if st else 'NOT RUNNING (start Steam and log in; the game needs it)'}")
    ok &= st
    s = documents_state(n)
    for name, (value, kind) in s["values"].items():
        print(f"Registry {name}: {value}")
    print(f"Documents, normal programs: {s['real']}")
    print(f"Documents, worker {n}: {s['worker']}")
    if s["ok"]:
        print("Saves: each worker has its own Saves folder. Parallel games are possible.")
    else:
        print(f"Saves: NOT READY: {s['reason']}.")
        print("Fix: python gamepool.py setup-documents (dry run), then with --yes. See docs/development.md, Parallel games.")
        ok = False
    print("READY" if ok else "NOT READY")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check"); p.add_argument("--worker", type=int, default=1)
    p = sub.add_parser("setup-documents"); p.add_argument("--yes", action="store_true")
    p = sub.add_parser("restore-documents"); p.add_argument("--yes", action="store_true")
    p = sub.add_parser("prepare"); p.add_argument("workers", type=int, nargs="+"); p.add_argument("--live", action="store_true")
    p.add_argument("--copy-saves", action="append", default=[], help="file pattern in the real Saves\\Single, for example CA_*.Civ7Save")
    sub.add_parser("status")
    p = sub.add_parser("env"); p.add_argument("worker", type=int)
    p = sub.add_parser("stop"); p.add_argument("workers", type=int, nargs="+")
    p = sub.add_parser("reset"); p.add_argument("workers", type=int, nargs="+")
    # --db and --state: a test on a copy of a worker's Mods.sqlite (no worker file changes).
    p = sub.add_parser("dlc-off", help="turn DLC off in one worker's Mods.sqlite (iterate.py/live.py --dlc-off do it for a run)")
    p.add_argument("worker", type=int); p.add_argument("mods", nargs="+"); p.add_argument("--db", type=Path); p.add_argument("--state", type=Path)
    p = sub.add_parser("dlc-restore", help="turn the DLC of an earlier dlc-off on again")
    p.add_argument("worker", type=int); p.add_argument("--db", type=Path); p.add_argument("--state", type=Path)
    p = sub.add_parser("dlc-list", help="the DLC in a worker's Mods.sqlite and their Disabled value")
    p.add_argument("worker", type=int); p.add_argument("--db", type=Path)
    a = ap.parse_args()
    if a.cmd == "dlc-off":
        print(f"worker {a.worker}: DLC off: {', '.join(dlc_off(a.worker, a.mods, a.db, a.state))}")
        return 0
    if a.cmd == "dlc-restore":
        print(f"worker {a.worker}: DLC on again: {', '.join(restore_dlc(a.worker, a.db, a.state)) or 'nothing to restore'}")
        return 0
    if a.cmd == "dlc-list":
        for mod, rows in sorted(dlc_ids(_worker_mods_db(a.worker, a.db)).items()):
            print(f"{mod}: Disabled {','.join(str(d) for _, d, _ in rows)}")
        return 0
    if a.cmd == "reset":
        for n in a.workers:
            reset(n)
            print(f"worker {n}: deleted {worker_dir(n)} (the shared caches stay)")
        return 0
    if a.cmd == "check":
        return check(a.worker)
    if a.cmd == "setup-documents":
        return setup_documents(a.yes)
    if a.cmd == "restore-documents":
        return restore_documents(a.yes)
    if a.cmd == "prepare":
        for n in a.workers:
            info = prepare(n, a.live, tuple(a.copy_saves))
            print(f"worker {n}: {info['user_data']}; saves {info['saves']}{' (SHARED)' if info['shared_saves'] else ''}; "
                  f"copied {len(info['copied'])} saves; UIDebugger {1 if a.live else 0}")
        return 0
    if a.cmd == "status":
        print("\n".join(status_lines()))
        return 0
    if a.cmd == "env":
        for k, v in env(a.worker, {}).items():
            print(f"$env:{k} = '{v}'")
        return 0
    if a.cmd == "stop":
        for n in a.workers:
            print(f"worker {n}: {'closed its game' if stop(n) else 'no game of this worker runs'}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
