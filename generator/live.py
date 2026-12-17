"""Live tests: drive a running Civilization VII game from Python, without a human.

The game serves a Chrome DevTools Protocol endpoint for its UI view on port 9444 (AppOptions.txt
"UIDebugger", on by default; no option change, no effect on achievements). Runtime.evaluate runs JavaScript
in the UI context, the same context as the game's own screens and the automation tests. There is no channel
into the gameplay script context: state changes go through the operations the UI sends (the game's tuner
panels use the same calls).

The test build (build_mod.py --install --checks) has the automation test "CALive" (checks/ca-automation.js):
it sets up and hosts a game from a suite (autoplay/ContinuousAgesLive.json: civs, seeds, map, HumanPlayers=1)
and leaves slot 0 to the script. In the game, globalThis.caLive has the helpers: advance(n) (the AI plays
slot 0 for n turns), endTurn(), canTrain(unit), grantNode(node), createUnit(type, x, y), log(record),
finish(ok, message).

Commands (in generator/):
  python live.py start [--suite ContinuousAgesLive.json] [--set Player0Civ=CIVILIZATION_MUGHAL ...]
  python live.py wait [--timeout 600]            until the game runs and caLive is ready
  python live.py eval "Game.turn" "GameContext.localPlayerID"
  python live.py eval --file scenarios/x.js      the file is the body of an async function
  python live.py quit                            ends the test (QuitApp closes the game)
  python live.py scenario scenarios/x.js [--suite ...] [--set ...]   start, wait, run, quit, report
  python live.py all [--only meet]               every scenario in scenarios/scenarios.json, one game each
  python live.py install [--disable-rule X ...]  the checks build with these build_mod.py options; exit 2 when it
                                                 fails (chain the scenario with &&); the scenario report names it
A scenario file returns {ok: true|false, ...}; its result and the [CA-CHECK][SCENARIO] records go to
build/scenarios/<time>/REPORT.md with a copy of the logs. Exit code: 0 pass, 1 fail, 2 could not run (also MOD NOT
LOADED: the game turned the mod off; then "live.py wait" stops at once with exit code 1, and the game stays open).

  python live.py --worker N <command> ...        the same in worker N (gamepool.py): own user folders, Mods, Logs
                                                 and Saves; the game starts from its executable. Autoplay workers can
                                                 run at the same time. Port 9444 has room for one game: only one live
                                                 game at a time, and live.py refuses to start while another process
                                                 holds the port (autoplay workers have UIDebugger 0).
  python live.py --worker N --mailbox <command> ...   the file channel instead of the port (rpc_evaluate): the game
                                                 runs with UIDebugger 0, so live games in several workers run at once.
                                                 "--mailbox start" keeps it for wait, eval and quit of that game.
  python live.py --worker N --mailbox all --part K/N   part K of N of the list (part_of), one part per worker
  python live.py --worker N --dlc-off gaul <command> ...   the same with one DLC off in that worker only
                                                 (gamepool.dlc_off); quit turns it on again
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import gamepool

# --worker N: this process and its child processes use worker N's user folders. Before the paths below (Path.home()).
WORKER = gamepool.activate_from_argv()
HERE = Path(__file__).resolve().parent
REPO = gamepool.REPO  # HERE.parent, or the repo of a regression set's source copy (CIV7_REPO_ROOT)
HOST, PORT = "127.0.0.1", 9444
STEAM = r"C:\Program Files (x86)\Steam\steam.exe"
APP_ID = 1295660
LOGS = Path.home() / "AppData" / "Local" / "Firaxis Games" / "Sid Meier's Civilization VII" / "Logs"
STATE = REPO / "build" / "live" / (f"state-w{WORKER}.json" if WORKER else "state.json")
# The build that the last "live.py install" put into this game's Mods folder (scenario reports name it).
BUILD_RECORD = REPO / "build" / "live" / (f"build-w{WORKER}.json" if WORKER else "build.json")
MOD_DIR = LOGS.parent / "Mods" / "continuous-ages"
TEST_SAVES = ("CA_*.Civ7Save",)  # the named test saves, copied into a worker's own Saves folder
# --dlc-off ID (with --worker N, before the command): these DLC are off in the worker's own Mods.sqlite while its games
# run (gamepool.dlc_off); quit and the next prepare of the worker turn them on again. Set by main().
DLC_OFF: list[str] = []
# A scenario phase writes a start line to UI.log as its first statement. When that line is not there after this many
# seconds, the game did not start the phase, and the phase stops at once instead of after the scenario's timeout (20 to
# 30 minutes). On 2026-12-07 the inspector did not take a message of one size (see WebSocket.send), and 5 runs of
# dlc_units_transition.js waited 20.5 minutes each with no check written.
PHASE_START_SECONDS = 120
# --mailbox (with --worker N, before the command): the file channel instead of port 9444 (rpc_evaluate). The worker's
# game then runs with UIDebugger 0, so several live games can run at once. Set by main().
MAILBOX = False
RPC_DIR = MOD_DIR / "rpc"  # the commands of the file channel (in the worker's own Mods folder)
RPC_EPOCH = 1767225600  # 2026-01-01: command ids are tenths of a second since then (a test parameter holds an int32)
_rpc_last = 0


def source_line() -> str:
    """The generator that this command runs (scenario reports and the 'all' summary): its hash and git state."""
    return f"hash {gamepool.source_hash(HERE)} (generator/ at {HERE}), git {gamepool.source_git(HERE)}"


# -- Chrome DevTools Protocol client (standard library) -------------------------------------------------
def targets(timeout: float = 3) -> list:
    with urllib.request.urlopen(f"http://{HOST}:{PORT}/json/list", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def ws_path(target: dict) -> str:
    # Cohtml 2.2 puts the request path into webSocketDebuggerUrl; the frontend URL has the right one.
    ws = urllib.parse.parse_qs(urllib.parse.urlparse(target.get("devtoolsFrontendUrl", "")).query).get("ws", [None])[0]
    return "/" + ws.split("/", 1)[1] if ws else f"/devtools/page/{target['id']}"


class WebSocket:
    def __init__(self, path: str, timeout: float):
        self.sock = socket.create_connection((HOST, PORT), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {HOST}:{PORT}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("closed during handshake")
            head += chunk
        status, _, self.buf = head.partition(b"\r\n\r\n")
        if b" 101 " not in status.split(b"\r\n")[0]:
            raise ConnectionError("handshake failed: " + status.decode(errors="replace"))

    def _exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode: int, data: bytes) -> None:
        n, mask = len(data), os.urandom(4)
        hdr = bytearray([0x80 | opcode])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.sock.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send(self, text: str) -> None:
        # The game's inspector server (Cohtml) never answers a frame whose whole length (header, mask and payload) is
        # 1 to 8 bytes more than a multiple of 8192: measured 2026-12-07 on game 1.5.1, payloads 8185-8192 and 16377-16384
        # timed out, 8184, 8193, 16376 and 16385 did not. The phase 1 of dlc_units_transition.js was 8191 bytes and
        # timed out 5 times (runs 20261207-051346-w1 to 064929-w1). Spaces after the JSON text are valid JSON.
        data = text.encode("utf-8")
        while True:
            n = len(data)
            total = n + 6 + (0 if n < 126 else 2 if n < 65536 else 8)  # 2 header bytes, the length, 4 mask bytes
            if total <= 8192 or not 1 <= total % 8192 <= 8:
                break
            data += b" "
        self._frame(0x1, data)

    def recv(self) -> str:
        message = b""
        while True:
            b1, b2 = self._exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            mask = self._exact(4) if b2 & 0x80 else None
            payload = self._exact(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            opcode = b1 & 0x0F
            if opcode == 0x9:
                self._frame(0xA, payload)
            elif opcode == 0x8:
                raise ConnectionError("the game closed the connection")
            elif opcode in (0x0, 0x1, 0x2):
                message += payload
                if b1 & 0x80:
                    return message.decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self._frame(0x8, b"")
        finally:
            self.sock.close()


def ui_log_size() -> int:
    try:
        return (LOGS / "UI.log").stat().st_size
    except OSError:
        return 0


def ui_log_has(text: str, offset: int) -> bool:
    """True when UI.log has the text after byte offset (from the start if the file is now shorter: a new log)."""
    try:
        with (LOGS / "UI.log").open("rb") as f:
            f.seek(offset if f.seek(0, 2) >= offset else 0)
            return text.encode("utf-8") in f.read(50_000_000)
    except OSError:
        return False


def evaluate(expression: str, timeout: float = 60, is_async: bool = False, start_mark: str | None = None) -> dict:
    """Evaluates in the game's UI view. is_async: the expression is the body of an async function. start_mark (a
    scenario phase): the function first writes "[LIVE] phase start <mark>" to UI.log; without that line after
    PHASE_START_SECONDS, a TimeoutError says that the game did not start the code."""
    line = f"[LIVE] phase start {start_mark}" if start_mark and is_async else None
    if MAILBOX:
        return rpc_evaluate(expression, timeout, is_async, line)
    if is_async:
        first = f"console.warn({json.dumps(line)});\n" if line else ""
        expression = f"(async () => {{\n{first}{expression}\n}})()"
    # The game's inspector server drops a connection now and then when calls come quickly: retry.
    for attempt in range(6):
        try:
            t = targets()
            if not t:
                raise ConnectionError("no inspector target")
            ws = WebSocket(ws_path(t[0]), timeout)
            break
        except (OSError, ConnectionError):
            if attempt == 5:
                raise
            time.sleep(1 + attempt)
    try:
        offset = ui_log_size() if line else 0
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                            "params": {"expression": expression, "returnByValue": True, "awaitPromise": True}}))
        sent = time.time()
        deadline, started = sent + timeout, line is None
        while True:
            if not started and time.time() > sent + PHASE_START_SECONDS:
                if not ui_log_has(line, offset):
                    raise TimeoutError(f"the game did not start the code in {PHASE_START_SECONDS} s (no line '{line}' in "
                                       "UI.log): the inspector did not take the message, or the game's UI is stuck. "
                                       f"Stopped early; the timeout was {timeout:.0f} s")
                started = True
            if not ws.buf:  # wait in short steps, so that the start check above runs
                left = deadline - time.time()
                if left <= 0:
                    raise TimeoutError("timed out")
                if not select.select([ws.sock], [], [], min(5.0, left))[0]:
                    continue
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                break
    finally:
        ws.close()
    if "error" in msg:
        return {"ok": False, "error": msg["error"]}
    res = msg["result"]
    if "exceptionDetails" in res:
        ex = res["exceptionDetails"]
        return {"ok": False, "error": ex.get("exception", {}).get("description") or ex.get("text")}
    v = res["result"]
    return {"ok": True, "value": v.get("value", v.get("description"))}


def rpc_evaluate(expression: str, timeout: float, is_async: bool, line: str | None) -> dict:
    """evaluate() through the file channel (--mailbox; checks/ca-automation.js, "File channel"): the command is a module
    in RPC_DIR, named in RPC_DIR/cmd.json; the game's poll imports and runs it and writes the result to UI.log as
    [CA-RPC] parts. The same result as evaluate(). ConnectionError when the worker's game ends or the page changes during
    the call (the port's "socket closed"); TimeoutError at the timeout, or when a phase's start line is not in UI.log
    after PHASE_START_SECONDS."""
    global _rpc_last
    rid = _rpc_last = max(_rpc_last + 1, int((time.time() - RPC_EPOCH) * 10))
    if is_async:
        first = f"console.warn({json.dumps(line)});\n" if line else ""
        module = f"export default async function () {{\n{first}{expression}\n}}\n"
    else:  # an expression or statements, as Runtime.evaluate takes them: a global eval gives the completion value
        module = f"export default async function () {{ return (0, eval)({json.dumps(expression)}); }}\n"
    RPC_DIR.mkdir(parents=True, exist_ok=True)
    name = f"cmd-{rid}.js"
    (RPC_DIR / name).write_text(module, encoding="utf-8")
    log, pos, rest = LOGS / "UI.log", ui_log_size(), b""
    tmp = RPC_DIR / "cmd.json.tmp"
    tmp.write_text(json.dumps({"id": rid, "file": name}), encoding="utf-8")
    for attempt in range(20):  # the game may be reading cmd.json just now
        try:
            os.replace(tmp, RPC_DIR / "cmd.json")
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)
    sent = time.time()
    deadline, next_alive = sent + timeout, sent + 5
    started, phase_started, parts = False, line is None, {}
    try:
        while True:
            try:
                with log.open("rb") as f:
                    if f.seek(0, 2) < pos:  # a new log
                        pos, rest = 0, b""
                    f.seek(pos)
                    data = f.read()
            except OSError:
                data = b""
            pos += len(data)
            lines = (rest + data).split(b"\n")
            rest = lines.pop()
            for raw in lines:
                text = raw.decode("utf-8", errors="replace")
                if line and line in text:
                    phase_started = True
                if "[CA-RPC] " not in text:
                    continue
                try:
                    rec = json.loads(text.split("[CA-RPC] ", 1)[1].strip())
                except ValueError:
                    continue
                if rec.get("start") == rid:
                    started = True
                elif "page" in rec and started:
                    raise ConnectionError(f"the game's page changed during the call (now: {rec['page']})")
                elif rec.get("id") == rid:
                    parts[rec["i"]] = rec["d"]
                    if len(parts) == rec["n"]:
                        return json.loads("".join(parts[i] for i in range(rec["n"])))
            now = time.time()
            if not phase_started and now > sent + PHASE_START_SECONDS:
                raise TimeoutError(f"the game did not start the code in {PHASE_START_SECONDS} s (no line '{line}' in "
                                   f"UI.log; file channel, command {name}). Stopped early; the timeout was {timeout:.0f} s")
            if now > deadline:
                raise TimeoutError(f"timed out (file channel, command {name}{', started' if started else ', not started'})")
            if now > next_alive:
                next_alive = now + 5
                if WORKER and not gamepool.game_pids(WORKER):
                    raise ConnectionError("the game process ended")
            time.sleep(0.1)
    finally:
        try:
            if json.loads((RPC_DIR / "cmd.json").read_text(encoding="utf-8")).get("id") == rid:
                (RPC_DIR / "cmd.json").unlink()
        except (OSError, ValueError):
            pass
        try:
            (RPC_DIR / name).unlink(missing_ok=True)
        except OSError:
            pass


def current_page(timeout: float = 10) -> str | None:
    """The page of the game's UI view: a URL or name that ends with root-game.html or root-shell.html; None when there
    is none yet. Raises OSError (also TimeoutError) or ConnectionError when the game does not answer."""
    if MAILBOX:
        r = evaluate("UI.isInShell() ? 'root-shell.html' : 'root-game.html'", timeout=timeout)
        return r.get("value") if r.get("ok") else None
    t = targets()
    return t[0]["url"] if t else None


# -- the game process ----------------------------------------------------------------------------------
def hold_priority(interval: float = 2.0) -> None:
    """Worker mode: while this command runs, holds the worker's game at Normal priority (gamepool.WORKER_PRIORITY), as
    run_autoplay.ps1 holds an autoplay game. The game sets BelowNormal when its window loses the focus: in regression
    20261216-135323, with the user at the PC, the live game was BelowNormal 10 s after its start (sampled 14:51), next
    to 5 autoplay games held at Normal at 100% CPU, and its scenarios took 2 to 5 times as long as on 2026-12-07
    (loads up to 149 s instead of about 12 s)."""
    import threading

    def loop() -> None:
        while True:
            try:
                for pid in gamepool.game_pids(WORKER):
                    gamepool.keep_priority(pid)
            except Exception:
                pass
            time.sleep(interval)
    threading.Thread(target=loop, name="hold-priority", daemon=True).start()


def game_pids() -> list[int]:
    """The game processes that count: in a worker, only the worker's own game; else every game."""
    if WORKER:
        return gamepool.game_pids(WORKER)
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Civ7_Win64_DX12_FinalRelease.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return [int(m.group(1)) for m in re.finditer(r'"Civ7_Win64_DX12_FinalRelease\.exe","(\d+)"', out)]


raw_value, suite_value = gamepool.raw_value, gamepool.suite_value  # quoting rules for --set values (gamepool.py)


def write_suite(suite: str, sets: list[str]) -> Path:
    """The suite with parameter overrides (Key=Value) in its first test, as UTF-8 without a BOM."""
    text = (HERE / "autoplay" / suite).read_text(encoding="utf-8")
    for kv in sets:
        key, value = kv.split("=", 1)
        pair = f"{key}={suite_value(value)}"
        # A quoted value in the suite runs to its closing quote; an unquoted one to the next ',' or '}'.
        old = rf'\b{re.escape(key)}=(?:\\"[^"]*\\"|[^,}}]*)'
        if re.search(old, text):
            text = re.sub(old, lambda m: pair, text, count=1)
        else:
            text = re.sub(r"(Test=\w+)", lambda m: f"{m.group(1)}, {pair}", text, count=1)
    try:
        json.loads(text)
    except ValueError as e:
        raise ValueError(f"the suite {suite} with --set {' '.join(sets)} is not valid JSON ({e}); the game would "
                         "start without the automation test") from None
    path = Path(tempfile.gettempdir()) / suite
    path.write_bytes(text.encode("utf-8"))
    return path


def map_not_applied(sets: list[str]) -> str | None:
    """With --set MapScript=..., the map script that the running game uses must be that one (an unquoted value was
    ignored without an error). The error text, or None."""
    want = next((raw_value(kv.split("=", 1)[1]) for kv in sets if kv.split("=", 1)[0] == "MapScript"), None)
    if not want:
        return None
    got = evaluate("Configuration.getMap()?.script ?? null").get("value")
    if got != want and not (isinstance(got, str) and got.endswith(want.split("}")[-1])):
        return f"MapScript was not applied: asked for {want}, the game has {got}"
    return None


MANUAL_DEFAULTS = {"StartAge": "AGE_ANTIQUITY", "MapSeed": "4242", "GameSeed": "4242", "Player0Civ": "CIVILIZATION_EGYPT",
                   "Player1Civ": "CIVILIZATION_PERSIA", "Player2Civ": "CIVILIZATION_GREECE", "Player3Civ": "CIVILIZATION_HAN",
                   "Player4Civ": "CIVILIZATION_ROME", "Player5Civ": "CIVILIZATION_MAYA"}


def start(suite: str, sets: list[str], manual: bool = False) -> int:
    """Starts the game. With a suite (the default), the automation test CALive sets up and hosts the game. With
    manual, the game starts at its main menu without automation, and host_game() sets up a normal game."""
    if game_pids():
        print("Civilization VII is running. Close it first (or use the running game: wait / eval).")
        return 2
    if DLC_OFF and not WORKER:
        print("--dlc-off works only in a worker (--worker N): the real user's DLC settings never change.")
        return 2
    if WORKER:
        problem = gamepool.require_documents(WORKER)
        if not problem and not gamepool.steam_running():
            problem = "NOT READY: the Steam client does not run (the game needs it; start Steam and log in)."
        owner = None if MAILBOX else gamepool.port_owner(PORT)  # the file channel does not use the port
        if not problem and owner:
            problem = (f"port {PORT} belongs to process {owner} (another game with the UI debugger, or another live game): "
                       "live.py would drive that game. Close it, wait for the other live game, or use --mailbox.")
        if problem:
            print(f"Worker {WORKER}: {problem}")
            return 2
        try:
            # With the file channel the game has no UI debugger (UIDebugger 0, as an autoplay worker): the port stays free.
            gamepool.prepare(WORKER, live=not MAILBOX, copy_saves=TEST_SAVES, dlc=tuple(DLC_OFF))
        except ValueError as e:  # an unknown DLC id
            print(f"Worker {WORKER}: {e}")
            return 2
        # A new worker has no mod: install the default test build ("all" installs each entry's own build first).
        if not (gamepool.user_data(WORKER) / "Mods" / "continuous-ages" / "ui" / "ca-automation.js").exists():
            print(f"worker {WORKER} has no test build: installing the default one")
            if not install([]):
                return 2
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"started": time.time(), "suite": None if manual else suite, "sets": sets, "manual": manual,
                                 "mailbox": MAILBOX}), encoding="utf-8")
    if manual:
        # LIVE_PLAIN_LAUNCH=1: without -bypassStartButton, exactly as a player starts the game.
        flags = [] if os.environ.get("LIVE_PLAIN_LAUNCH") == "1" else ["-bypassStartButton"]
        if WORKER:
            return launch_worker(flags, f"main menu (manual{', plain launch' if not flags else ''})")
        command = [STEAM, "-applaunch", str(APP_ID)] + flags
        close_crash_reporter()
        subprocess.Popen(command)
        print(f"started: main menu (manual{', plain launch' if not flags else ''})")
        return 0 if note_pids(command) else 2
    if MAILBOX:
        shutil.rmtree(RPC_DIR, ignore_errors=True)  # no command of an earlier game
    try:
        path = write_suite(suite, sets)
    except ValueError as e:  # a suite that would not be read: this entry cannot run, the next ones of 'all' still can
        print(f"live.py: {e}")
        return 2
    if MAILBOX:
        # The poll reads CAMailbox from the CALive test's own parameters. --set values go into the suite's first test,
        # which in ContinuousAgesLiveLoad.json is LoadGame (set 20261216-162509: update_090.js waited 10 minutes).
        text = path.read_text(encoding="utf-8")
        if "Test=CALive" not in text:
            print(f"live.py: --mailbox needs the CALive test, and the suite {suite} has none")
            return 2
        path.write_bytes(text.replace("Test=CALive", "Test=CALive, CAMailbox=1").encode("utf-8"))
    if WORKER:
        return launch_worker(["-autojson", str(path), "-bypassStartButton"], f"suite {path}")
    command = [STEAM, "-applaunch", str(APP_ID), "-autojson", str(path), "-bypassStartButton"]
    close_crash_reporter()
    subprocess.Popen(command)
    print(f"started: suite {path}")
    return 0 if note_pids(command) else 2


def launch_worker(flags: list[str], what: str) -> int:
    """Worker mode: starts the game from its executable (gamepool.launch) and keeps its process id."""
    proc = gamepool.launch(WORKER, flags)
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    state["pids"] = [proc.pid]
    STATE.write_text(json.dumps(state), encoding="utf-8")
    # Normal priority, held by Windows (a job object), as an autoplay worker's game; hold_priority() is the fallback.
    job = gamepool.hold_priority_job(proc.pid)
    print(f"started in worker {WORKER} (process {proc.pid}): {what}; "
          + (f"priority job not set ({job}): held by checks every 2 s" if job else "priority held at Normal (job object)"))
    return 0


def close_crash_reporter() -> None:
    """The game's crash reporter (FiraxisCrashReporter.exe, in the game's folder) counts for Steam as part of the
    game. A reporter window left by an earlier crash keeps Steam from starting the game: Steam waits a few seconds
    for it, then gives up without a message (Steam console log: WaitingPrevProcess, then Completed; live.py all,
    2026-11-01, lost 4 scenarios so). The crash is already saved in packagedDumps. As run_autoplay.ps1 does,
    close it only when no game runs. (A worker starts no game through Steam: quit_game closes its own reporter.)"""
    if WORKER or game_pids():
        return
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq FiraxisCrashReporter.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    for m in re.finditer(r'"FiraxisCrashReporter\.exe","(\d+)"', out):
        subprocess.run(["taskkill", "/PID", m.group(1), "/F"], capture_output=True)
        print(f"closed a crash reporter left by an earlier game (process {m.group(1)})")


def note_pids(command: list | None = None, timeout: float = 180) -> bool:
    """Waits for the game process that start() launched and keeps its id in the state file, so that quit_game()
    can close it also when it crashes before it is ready (live.py all, 2026-11-01: a game crashed during map
    generation and its process stayed for 22 minutes). start() refuses to run while a game runs, so a game
    process that appears now is this tool's. With the launch command: one more launch after 60 seconds without a
    game process (Steam can give up while the previous game's processes close)."""
    t0 = time.time()
    retried = command is None
    while time.time() < t0 + timeout:
        pids = game_pids()
        if pids:
            state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
            state["pids"] = sorted(set(state.get("pids", [])) | set(pids))
            STATE.write_text(json.dumps(state), encoding="utf-8")
            return True
        if not retried and time.time() > t0 + 60:
            retried = True
            close_crash_reporter()
            subprocess.Popen(command)
            print("no game process after 60 seconds: launched again")
        time.sleep(2)
    print(f"the game did not start within {int(timeout)} seconds (is a Steam dialog open?)")
    return False


def manual() -> bool:
    return STATE.exists() and json.loads(STATE.read_text(encoding="utf-8")).get("manual", False)


def ensure_helpers() -> None:
    """The live helpers (checks/ca-live.js) in the game's page, marked ready. A normal game has no automation test to
    load them, and each load or world transition makes a new page."""
    evaluate((HERE / "checks" / "ca-live.js").read_text(encoding="utf-8") + "\n;globalThis.caLive.ready = true; true", timeout=30)


def host_game(sets: list[str], timeout: float = 300) -> dict:
    """At the main menu of a game started without automation: a new game with the given settings (Key=Value, as in
    a suite: StartAge, MapSeed, GameSeed, Player<i>Civ), hosted as the automation's PlayGame does
    (Configuration, then Network.hostGame once GameSetup has taken the changes). Slot 0 is the human."""
    values = dict(MANUAL_DEFAULTS, **dict(kv.split("=", 1) for kv in sets))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            t = targets()
            if t and t[0]["url"].endswith("root-shell.html") and evaluate(
                    "typeof Configuration !== 'undefined' && typeof Network !== 'undefined' && UI.isInShell()", timeout=10).get("value") is True:
                break
        except (OSError, ConnectionError, ValueError):
            pass
        time.sleep(3)
    else:
        return {"ok": False, "error": "the main menu did not come"}
    time.sleep(8)  # the main menu finishes loading its screens
    players = "".join(f"Configuration.editPlayer({k[6:-3]}).setCivilizationTypeName({json.dumps(v)});"
                      for k, v in values.items() if re.fullmatch(r"Player\d+Civ", k))
    setup = ("(() => { Configuration.editGame().reset(); const g = Configuration.editGame(), m = Configuration.editMap();"
             f" g.setStartAgeType({json.dumps(values['StartAge'])}); m.setMapSeed({int(values['MapSeed'])}); g.setGameSeed({int(values['GameSeed'])});"
             f" {players} return GameSetup.currentRevision; }})()")
    r = evaluate(setup, timeout=30)
    if not r.get("ok"):
        return r
    rev = r["value"]
    for _ in range(60):
        if evaluate("GameSetup.currentRevision", timeout=10).get("value") != rev:
            break
        time.sleep(1)
    return evaluate("(Network.hostGame(ServerType.SERVER_TYPE_NONE), { ok: true, revision: GameSetup.currentRevision })", timeout=30)


def mod_turned_off(since: float | None) -> str | None:
    """MOD NOT LOADED text when UI.log, written after `since` (the game's start), shows that the game turned the mod
    off (gamepool.mod_off_line; the line comes at the game start). Without a suite (a manual game) the mod's script is
    not loaded, and there is no such line."""
    ui = LOGS / "UI.log"
    try:
        if since is None or ui.stat().st_mtime < since:
            return None  # the UI.log of an earlier game
        with ui.open("rb") as f:
            off = gamepool.mod_off_line(f.read(1_000_000).decode("utf-8", errors="replace"), MOD_DIR.name, "[CA-CHECK]")
    except OSError:
        return None
    return f"MOD NOT LOADED: {gamepool.MOD_OFF_TEXT} (UI.log: {off})" if off else None


def wait(timeout: float, expr: str = "globalThis.caLive?.ready === true && typeof Game !== 'undefined' && Game.turn >= 1") -> bool:
    if manual() and expr.startswith("globalThis.caLive?.ready === true && "):
        # A normal game has no caLive before the injection; keep the rest (a reload phase waits for caAwaitReload).
        expr = expr.removeprefix("globalThis.caLive?.ready === true && ")
    deadline, last = time.time() + timeout, None
    while time.time() < deadline:
        if WORKER and not MAILBOX:  # the endpoint must be this worker's game, not another game that got the port first
            owner = gamepool.port_owner(PORT)
            mine = set(json.loads(STATE.read_text(encoding="utf-8")).get("pids", [])) if STATE.exists() else set()
            if owner and mine and owner not in mine:
                print(f"port {PORT} belongs to process {owner}, not to this worker's game {sorted(mine)}: stopped")
                return False
        try:
            url = current_page()
            if url and url.endswith("root-game.html") and evaluate(expr, timeout=10).get("value") is True:
                if manual():
                    time.sleep(5)  # the game's screens finish loading
                    ensure_helpers()
                if STATE.exists():  # the game this tool started: quit may close only these processes
                    state = json.loads(STATE.read_text(encoding="utf-8"))
                    state.setdefault("pids", game_pids())
                    STATE.write_text(json.dumps(state), encoding="utf-8")
                return True
            last = url
        except (OSError, ConnectionError, ValueError):
            last = "no endpoint yet"
        state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        mine = set(state.get("pids", []))
        if mine and not mine & set(game_pids()):
            print(f"the game process ended before the game was ready (a crash?); last state: {last}")
            return False
        # The game turned the mod off: else it waits at the main menu until the timeout (a scenario: 10 minutes), as
        # the autoplay runs 20261110-113403-w1 and 113404-w2 did until their hang check.
        off = mod_turned_off(state.get("started"))
        if off:
            print(off)
            return False
        # A crashed game can keep its process for many minutes: a new crash dump ends the wait.
        dumps = [p for p in (LOGS.parent / "packagedDumps").glob("*") if p.stat().st_mtime > state.get("started", time.time())]
        if dumps:
            print(f"the game crashed before it was ready (dump {dumps[0].name}); last state: {last}")
            return False
        time.sleep(1)  # 3 s until 2026-12-16: on average 1 s more at each start and world transition
    print(f"timed out; last state: {last}")
    return False


def quit_game(timeout: float = 120) -> None:
    try:
        evaluate("typeof globalThis.caLive?.finish === 'function' ? globalThis.caLive.finish(true, 'live.py quit') : engine.call('exitToDesktop')",
                 timeout=10)
    except (OSError, ConnectionError, ValueError):
        pass
    deadline = time.time() + timeout
    while time.time() < deadline and game_pids():
        time.sleep(1)
    if game_pids():
        # Only a game that this tool started (its process ids are in the state file); never a user's game.
        mine = set(json.loads(STATE.read_text(encoding="utf-8")).get("pids", [])) if STATE.exists() else set()
        for pid in set(game_pids()) & mine:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
            print(f"the game did not quit by itself: closed process {pid}")
    if WORKER and STATE.exists():  # the worker game's crash reporter stays after the game exits
        for pid in json.loads(STATE.read_text(encoding="utf-8")).get("pids", []):
            for r in gamepool.close_reporters(pid):
                print(f"closed the crash reporter of the game (process {r})")
    if STATE.exists() and not game_pids():
        STATE.unlink()
    if WORKER and not gamepool.game_pids(WORKER):  # a --dlc-off of this worker: the DLC on again
        gamepool.try_restore_dlc(WORKER)


def choose_civ(civ: str | None, timeout: float = 300) -> dict:
    """In the shell's civ selection screen of a world transition: slot 0's choice, as the screen makes it
    (age-transition-civ-select.js startGame: PlayerCivilization, then startGame). civ None keeps the civ."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            url = current_page() or ""
            if url.endswith("root-shell.html") and evaluate(
                    "typeof GameSetup !== 'undefined' && !!GameSetup.findPlayerParameter(GameContext.localPlayerID, 'PlayerCivilization')",
                    timeout=10).get("value") is True:
                break
            # The next age loaded without the screen: the game chose slot 0's civ itself.
            if url.endswith("root-game.html") and evaluate(
                    "typeof Game !== 'undefined' && Game.turn === 1", timeout=10).get("value") is True:
                civ_now = evaluate("GameInfo.Civilizations.lookup(Players.get(GameContext.localPlayerID).civilizationType)?.CivilizationType",
                                   timeout=10).get("value")
                return {"ok": False, "error": "the game made the transition itself: no civ selection screen", "civ": civ_now}
        except (OSError, ConnectionError, ValueError):
            pass
        time.sleep(2)
    else:
        return {"ok": False, "error": "the civ selection screen did not come"}
    time.sleep(5)  # the screen builds its cards
    pick = json.dumps(civ) if civ else "GameSetup.findPlayerParameter(GameContext.localPlayerID, 'PlayerCivilization').value.value"
    return evaluate("(() => { const id = GameContext.localPlayerID; const p = GameSetup.findPlayerParameter(id, 'PlayerCivilization');"
                    " const valid = (p.domain?.possibleValues ?? []).filter((v) => (v.invalidReason ?? 0) == 0).map((v) => v.value?.toString());"
                    f" const civ = {pick}; GameSetup.setPlayerParameterValue(id, 'PlayerCivilization', civ); engine.call('startGame');"
                    " return { civ, valid }; })()", timeout=30)


def phase_mark(file: Path, i: int) -> str:
    """The text of a phase's start line in UI.log: unique for each run of the phase."""
    return f"{file.name} phase {i + 1} {time.time():.3f}"


def run_phases(file: Path, timeout: float) -> tuple[dict, list]:
    """A scenario file can have phases, separated by lines that start with '//// PHASE'. A phase that returns
    {transition: {civ}} has called caLive.transition(): the civ is chosen in the shell, the new age loads, and
    the next phase runs with globalThis.caPrev = the earlier phases' results."""
    phases = re.split(r"(?m)^//// PHASE.*$", file.read_text(encoding="utf-8"))
    results = []
    for i, code in enumerate(phases):
        if i > 0:
            last = results[-1].get("value") if results[-1].get("ok") else None
            # A phase that started a load of a saved game (Network.loadGame) returns {reload: true} after it set
            # globalThis.caAwaitReload = true; the next phase runs when the loaded game is ready (the marker is gone).
            if isinstance(last, dict) and last.get("reload"):
                time.sleep(5)
                ok = wait(900, "globalThis.caLive?.ready === true && typeof Game !== 'undefined' && Game.turn >= 1 "
                               "&& globalThis.caAwaitReload !== true")
                results.append({"ok": ok, "value": {"ok": ok, "phase": f"{i}-reload"}})
                if not ok:
                    return {"ok": False, "error": f"the saved game did not load after phase {i}"}, results
                evaluate(f"globalThis.caPrev = {json.dumps([r.get('value') for r in results])}; true", timeout=10)
                results.append(evaluate(code, timeout=timeout, is_async=True, start_mark=phase_mark(file, i)))
                if not results[-1].get("ok"):
                    break
                continue
            if not (isinstance(last, dict) and last.get("transition") is not None):
                return {"ok": False, "error": f"phase {i} did not end with a transition"}, results
            chosen = choose_civ((last["transition"] or {}).get("civ"))
            # An automation game makes the transition itself (no civ selection screen): a phase that expects that
            # returns {transition: {auto: true}} after it ends the last turn of the age.
            if (last["transition"] or {}).get("auto") and "made the transition itself" in str(chosen.get("error", "")):
                chosen = {"ok": True, "value": {"auto": True, "civ": chosen.get("civ")}}
            results.append({"ok": chosen.get("ok", False), "value": {"ok": chosen.get("ok", False), "choose": chosen.get("value"), "phase": f"{i}-shell"}})
            if not chosen.get("ok") or not wait(900):
                return {"ok": False, "error": f"the new age did not load after phase {i}", "choose": chosen}, results
            prev = [r.get("value") for r in results]
            evaluate(f"globalThis.caPrev = {json.dumps(prev)}; true", timeout=10)
        results.append(evaluate(code, timeout=timeout, is_async=True, start_mark=phase_mark(file, i)))
        if not results[-1].get("ok"):
            break
    final = results[-1]
    values = [r.get("value") for r in results if r.get("ok")]
    if final.get("ok") and isinstance(final.get("value"), dict):
        ok = all(isinstance(v, dict) and v.get("ok") is not False for v in values) and final["value"].get("ok") is True
        return {"ok": True, "value": {**final["value"], "ok": ok, "phases": values if len(phases) > 1 else None}}, results
    return final, results


def scenario(file: Path, suite: str, sets: list[str], timeout: float, is_manual: bool = False) -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-w{WORKER}" if WORKER else "")
    out = REPO / "build" / "scenarios" / stamp
    out.mkdir(parents=True, exist_ok=True)
    build = installed_build()  # before the game starts: what this scenario runs on
    # A control build (--control: the base game with the mod's checks) has none of the mod's rules, so the mod's own
    # checks write FAIL lines there (gates, leaks); the scenario's checks decide. 20261215-101811-w1 and 125623-w1 said
    # FAIL only for those lines, in every set since the U-OVERBUILD control entries came (2026-12-15).
    control = "--control" in (installed_options() or [])
    source = source_line()  # the generator of this scenario file and of the live helpers (gotcha review of 0.9.0, item 1)
    print(f"build: {build}")
    begun = time.time()
    if start(suite, sets, is_manual) != 0:
        return 2
    t0 = time.time()
    result = None
    try:
        hosted = host_game(sets) if is_manual else {"ok": True}
        if not hosted.get("ok"):
            result = {"ok": False, "error": "could not host the game", "host": hosted}
        elif not wait(600):
            result = {"ok": False, "error": mod_turned_off(begun)
                      or "the game was not ready in 10 minutes, or it crashed before (see the live.py output)"}
        elif (bad_map := None if is_manual else map_not_applied(sets)):
            result = {"ok": False, "error": bad_map}
        else:
            result, _ = run_phases(file, timeout)
    except (OSError, ConnectionError, ValueError) as e:
        result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        quit_game()
    value = result.get("value") if result.get("ok") else None
    passed = bool(result.get("ok")) and isinstance(value, dict) and value.get("ok") is True
    shutil.copytree(LOGS, out / "logs", dirs_exist_ok=True)
    records = [l.split("[CA-CHECK][SCENARIO] ", 1)[1] for l in (out / "logs" / "UI.log").read_text(encoding="utf-8", errors="replace").splitlines()
               if "[CA-CHECK][SCENARIO] " in l] if (out / "logs" / "UI.log").exists() else []
    fails = [l for l in (out / "logs" / "UI.log").read_text(encoding="utf-8", errors="replace").splitlines()
             if "[CA-CHECK][FAIL]" in l or "[CA-CHECK][ERROR]" in l] if (out / "logs" / "UI.log").exists() else []
    counted = [l for l in fails if not (control and "[CA-CHECK][FAIL]" in l)]
    passed = passed and not counted
    off = str(result.get("error", "")).startswith("MOD NOT LOADED")  # exit 2: the scenario did not run
    verdict = "PASS" if passed else "MOD NOT LOADED" if off else "FAIL"
    report = [f"# Scenario {file.name}: {verdict}", "",
              f"- Suite: {suite} {' '.join(sets)}", f"- Build: {build}", f"- Source: {source}"]
    report += ["- Channel: file channel (--mailbox), no UI debugger port"] if MAILBOX else []
    report += [f"- DLC off in worker {WORKER} (its own Mods.sqlite): {', '.join(DLC_OFF)}"] if DLC_OFF else []
    report += [f"- Time: {round((time.time() - t0) / 60, 1)} minutes", "",
              "## Result", "", "```json", json.dumps(result, indent=1)[:20000], "```", "",
              "## [CA-CHECK][SCENARIO] records", ""] + [f"- `{r[:900]}`" for r in records] + \
             ["", "## [CA-CHECK][FAIL] and [ERROR] lines", ""] + \
             (["A control build (--control): the FAIL lines are the mod's own checks, which fail on the base game; they "
               "do not count. ERROR lines count.", ""] if control and len(counted) < len(fails) else []) + \
             ([f"- {l[:900]}" for l in fails] or ["- none"])
    (out / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    shutil.copy(file, out / file.name)
    print(f"{result['error']} ({out / 'REPORT.md'})" if off else f"{verdict}: {out / 'REPORT.md'}")
    return 0 if passed else 2 if off else 1


def install(options: list[str]) -> bool:
    """The test build that a scenario needs (build_mod.py --install --checks plus options, for example
    --age-points 8 for a scenario through world transitions)."""
    out = ["--out", str(gamepool.worker_dir(WORKER) / "build")] if WORKER else []  # build/continuous-ages is shared
    built_from = gamepool.source_hash(HERE)  # the generator that this build comes from (the scenario report names it)
    # --no-dlc-checks: the DLC-set checks (up to 16 processes) are for the release build and verify.py (build_mod.py)
    res = subprocess.run([sys.executable, str(HERE / "build_mod.py"), "--install", "--checks", "--no-dlc-checks"] + options + out,
                         cwd=HERE, capture_output=True, text=True)
    ok = res.returncode == 0 and "Installed to" in res.stdout
    print(f"build {' '.join(options) or '(default)'}: {'installed' if ok else 'FAILED'}")
    BUILD_RECORD.unlink(missing_ok=True)  # a failed install leaves no record, so no report names a build it lacks
    if ok:
        BUILD_RECORD.parent.mkdir(parents=True, exist_ok=True)
        BUILD_RECORD.write_text(json.dumps({"options": options, "time": time.time(), "source": built_from}), encoding="utf-8")
    else:  # on 2026-11-07 a failed install went unseen, and a negative control ran on the fix build
        print("\n".join((res.stdout + res.stderr).strip().splitlines()[-15:]))
    return ok


def installed_options() -> list[str] | None:
    """The build_mod.py options of the build in this game's Mods folder, as the last install recorded them; None when
    there is no record or the Mods folder changed after it."""
    try:
        rec = json.loads(BUILD_RECORD.read_text(encoding="utf-8"))
        modinfo = MOD_DIR / "continuous-ages.modinfo"
        return None if not modinfo.exists() or modinfo.stat().st_mtime > rec["time"] + 60 else list(rec["options"])
    except (OSError, ValueError, KeyError):
        return None


def installed_build() -> str:
    """The build in this game's Mods folder, as the last install recorded it (for the scenario report)."""
    try:
        rec = json.loads(BUILD_RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "not recorded (not installed by live.py install or live.py all)"
    text = f"build_mod.py --install --checks {' '.join(rec['options'])}".strip()
    if rec.get("source"):
        text += f" (from source hash {rec['source']})"
    modinfo = MOD_DIR / "continuous-ages.modinfo"
    if not modinfo.exists():
        return f"{text}; but {MOD_DIR} has no modinfo now"
    if modinfo.stat().st_mtime > rec["time"] + 60:
        return f"{text}; but the Mods folder changed after that install (another build is there)"
    return text


def part_of(entries: list[dict], base: Path, part: int, parts: int) -> list[dict]:
    """Part `part` (1 to `parts`) of the list, for several live workers at once (--part K/N; with --mailbox). An entry
    weighs 1 per phase of its file. The entries of one build stay together in pieces of at most a half part's weight
    (each piece of a build costs one install), the heaviest piece goes to the lightest part, and each part keeps the
    list's order. The same list gives the same parts in each process."""
    def weight(e: dict) -> int:
        try:
            return 1 + len(re.findall(r"(?m)^//// PHASE", (base / e["file"]).read_text(encoding="utf-8")))
        except OSError:
            return 1
    w = [weight(e) for e in entries]
    limit = max(1, -(-sum(w) // (2 * parts)))
    pieces: list[list[int]] = []
    for i, e in enumerate(entries):
        # An entry with "after" (it reads what the entry before it made: project_tags_load.js loads the save of
        # project_achievements.js) always stays in that entry's piece (review of 0.10.0).
        if pieces and e.get("after") and entries[pieces[-1][-1]]["file"] == e["after"]:
            pieces[-1].append(i)
        elif pieces and entries[pieces[-1][-1]].get("build", []) == e.get("build", []) and \
                sum(w[k] for k in pieces[-1]) + w[i] <= limit:
            pieces[-1].append(i)
        else:
            pieces.append([i])
    load, chosen = [0] * parts, [[] for _ in range(parts)]
    for p in sorted(pieces, key=lambda p: (-sum(w[k] for k in p), p[0])):
        k = min(range(parts), key=lambda k: (load[k], k))
        load[k] += sum(w[i] for i in p)
        chosen[k] += p
    return [entries[i] for i in sorted(chosen[part - 1])]


def run_all(listing: Path, only: str | None, part: tuple[int, int] | None = None) -> int:
    """Every scenario in scenarios/scenarios.json, one game each; a summary in build/scenarios/<time>-all.md.
    An entry's "build" options (default none) are installed first; the list is run in its order, so keep the
    entries of one build together. The default test build is installed again at the end. part (K, N): only part K
    of N (part_of)."""
    entries = json.loads(listing.read_text(encoding="utf-8"))
    if part:
        entries = part_of(entries, listing.parent, *part)
    source = source_line()  # at the start: what the whole list runs (gotcha review of 0.9.0, item 1)
    rows, failed = [], 0
    installed = None
    passed: set[str] = set()  # files whose last entry in this list passed (for "after")
    scen_dir = REPO / "build" / "scenarios"
    # This process's run folders only: with --part, other workers write run folders into the same build/scenarios
    # at the same time (review of 0.10.0: the Run column named another worker's run).
    mine = (lambda p: p.is_dir() and p.name.endswith(f"-w{WORKER}")) if WORKER else \
        (lambda p: p.is_dir() and not re.search(r"-w\d+$", p.name))
    for i, e in enumerate(entries):
        if only and only not in e["file"]:
            continue
        if e.get("after") and e["after"] not in passed:
            # It reads what the entry before it made (a save); without that entry's PASS in this list it would read an
            # older copy and could pass on it (review of 0.10.0).
            rows.append(f"| {e['file']} | {' '.join(e.get('set', [])) or '-'} | NOT RUN | - | needs a PASS of {e['after']} "
                        f"before it in this list |")
            failed += 1
            continue
        options = e.get("build", [])
        if options != installed:
            if not install(options):
                return 2
            installed = options
        before = set(scen_dir.glob("*")) if scen_dir.exists() else set()
        code = scenario(listing.parent / e["file"], e.get("suite", "ContinuousAgesLive.json"), e.get("set", []), e.get("timeout", 1800),
                        e.get("manual", False))
        new = sorted(p for p in set(scen_dir.glob("*")) - before if mine(p))
        failed += code != 0
        if code == 0:
            passed.add(e["file"])
        else:
            passed.discard(e["file"])
        rows.append(f"| {e['file']} | {' '.join(e.get('set', [])) or '-'} | {'PASS' if code == 0 else 'FAIL' if code == 1 else 'NOT RUN'} | "
                    f"{new[-1].name if new else '-'} | {e.get('proves', '')} |")
        # Without a worker, the next games would not load the mod either (the user turns it on in Add-ons). A worker's
        # next start turns its mods on again (gamepool.prepare), so a worker goes on.
        if code == 2 and not WORKER and new and (new[-1] / "REPORT.md").exists() and \
                ": MOD NOT LOADED" in (new[-1] / "REPORT.md").read_text(encoding="utf-8").split("\n", 1)[0]:
            print("MOD NOT LOADED: the list stops here (turn the mod on in Add-ons, then run again)")
            skipped = [x for x in entries[i + 1:] if not only or only in x["file"]]
            rows += [f"| {x['file']} | {' '.join(x.get('set', [])) or '-'} | NOT RUN | - | the list stopped: MOD NOT LOADED |"
                     for x in skipped]
            failed += len(skipped)
            break
    if installed not in (None, []):
        install([])
    out = REPO / "build" / "scenarios" / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}{f'-w{WORKER}' if WORKER else ''}-all.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join([f"# Scenario tests: {'PASS' if not failed else f'{failed} FAIL'}", "",
                              f"- Source: {source}", f"- List: {listing}" + (f" (part {part[0]} of {part[1]})" if part else "")]
                             + (["- Channel: file channel (--mailbox), no UI debugger port"] if MAILBOX else [])
                             + ([f"- DLC off in worker {WORKER} (its own Mods.sqlite): {', '.join(DLC_OFF)}"] if DLC_OFF else [])
                             + ["", "| Scenario | Settings | Result | Run | Proves |", "| --- | --- | --- | --- | --- |"] + rows) + "\n",
                   encoding="utf-8")
    print(f"{'PASS' if not failed else f'{failed} FAIL'}: {out}")
    return 0 if not failed else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--worker", type=int, default=None, metavar="N",
                    help="worker N (parallel games, gamepool.py); give it before the command")
    ap.add_argument("--dlc-off", action="append", default=[], metavar="ID",
                    help="with --worker N, before the command: this DLC (its ModId, for example gaul) is off in the "
                         "worker's own Mods.sqlite for the games of this command; quit and the worker's next start turn it on again")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start"); p.add_argument("--suite", default="ContinuousAgesLive.json"); p.add_argument("--set", action="append", default=[])
    p.add_argument("--manual", action="store_true", help="a normal game without automation: start, then host it with the --set values")
    p = sub.add_parser("wait"); p.add_argument("--timeout", type=float, default=600); p.add_argument("--expr")
    p = sub.add_parser("eval"); p.add_argument("expr", nargs="*"); p.add_argument("--file", type=Path); p.add_argument("--timeout", type=float, default=600)
    p = sub.add_parser("quit"); p.add_argument("--timeout", type=float, default=120)
    p = sub.add_parser("scenario"); p.add_argument("file", type=Path); p.add_argument("--suite", default="ContinuousAgesLive.json")
    p.add_argument("--set", action="append", default=[]); p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--manual", action="store_true", help="a normal game without automation (the human's own screens)")
    ap.add_argument("--mailbox", action="store_true",
                    help="with --worker N, before the command: the file channel instead of port 9444 (the game has no UI "
                         "debugger), so several live games can run at once; start keeps it for the later commands of that game")
    p = sub.add_parser("all"); p.add_argument("--list", type=Path, default=HERE / "scenarios" / "scenarios.json")
    p.add_argument("--only", help="run only the scenarios whose file name contains this text")
    p.add_argument("--part", metavar="K/N", help="only part K of N of the list (part_of), for N live workers at once (with --mailbox)")
    sub.add_parser("install", help="install a checks build into this game's Mods folder: live.py [--worker N] install "
                                   "[build_mod.py options, for example --disable-rule oldres]; exit 2 when it fails")
    argv = sys.argv[1:]
    # The command is the first word after the global options (--worker N). Only the install command passes the rest
    # to build_mod.py, also options that start with --; "all --only install" is not an install (review of 2026-11-10).
    i = 0
    while i < len(argv) and argv[i].startswith("-"):
        i += 2 if argv[i] in ("--worker", "--dlc-off") else 1
    global MAILBOX
    # The file channel: --mailbox; for wait, eval and quit also the game that "--mailbox start" started (its state file).
    MAILBOX = "--mailbox" in argv[:i]
    if not MAILBOX and i < len(argv) and argv[i] in ("wait", "eval", "quit"):
        try:
            MAILBOX = bool(json.loads(STATE.read_text(encoding="utf-8")).get("mailbox"))
        except (OSError, ValueError):
            pass
    if MAILBOX and not WORKER:
        print("--mailbox works only in a worker (--worker N): the commands go into the worker's own Mods folder.")
        return 2
    if i < len(argv) and argv[i] == "install":
        ap.parse_args(argv[:i + 1])
        return 0 if install(argv[i + 1:]) else 2
    a = ap.parse_args()
    DLC_OFF[:] = a.dlc_off
    if DLC_OFF and not WORKER:
        print("--dlc-off works only in a worker (--worker N): the real user's DLC settings never change.")
        return 2
    if MAILBOX and getattr(a, "manual", False):
        print("--mailbox needs the automation test (a suite): a normal game (--manual) uses the port.")
        return 2
    if WORKER:
        hold_priority()
    if a.cmd == "all":
        part = None
        if a.part:
            m = re.fullmatch(r"(\d+)/(\d+)", a.part)
            if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
                print(f"--part {a.part}: give K/N with 1 <= K <= N, for example 2/3")
                return 2
            part = (int(m.group(1)), int(m.group(2)))
        return run_all(a.list, a.only, part)
    if a.cmd == "start":
        code = start(a.suite, a.set, a.manual)
        if code == 0 and a.manual:
            hosted = host_game(a.set)
            print(f"hosted: {hosted}")
            return 0 if hosted.get("ok") else 1
        return code
    if a.cmd == "wait":
        ok = wait(a.timeout, a.expr) if a.expr else wait(a.timeout)
        print("ready" if ok else "not ready")
        return 0 if ok else 1
    if a.cmd == "eval":
        for e in a.expr:
            print(json.dumps(evaluate(e, a.timeout)), flush=True)
        if a.file:
            print(json.dumps(evaluate(a.file.read_text(encoding="utf-8"), a.timeout, is_async=True)), flush=True)
        return 0
    if a.cmd == "quit":
        quit_game(a.timeout)
        return 0
    return scenario(a.file, a.suite, a.set, a.timeout, a.manual)


if __name__ == "__main__":
    sys.exit(main())
