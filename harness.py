#!/usr/bin/env python3
"""Manage the project-local Harness without inheriting credential variables."""

import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = Path(__file__).resolve().parent
RUNTIME = BASE / ".runtime"
STATE = RUNTIME / "harness-process.json"
LOG = RUNTIME / "harness.log"
URL = "http://127.0.0.1:3080"


def local_environment():
    directories = {
        "DSH_HOME": BASE / ".dsh",
        "DSH_AGENTS_HOME": RUNTIME / "agents",
        "XDG_CONFIG_HOME": RUNTIME / "config",
        "XDG_CACHE_HOME": RUNTIME / "cache",
        "XDG_DATA_HOME": RUNTIME / "data",
        "XDG_STATE_HOME": RUNTIME / "state",
        "TMPDIR": RUNTIME / "tmp",
        "npm_config_cache": BASE / ".npm-cache",
        "npm_config_prefix": RUNTIME / "npm-prefix",
        "COREPACK_HOME": RUNTIME / "corepack",
    }
    for directory in directories.values():
        directory.mkdir(parents=True, exist_ok=True)
    (BASE / "workspace").mkdir(exist_ok=True)
    global_config = RUNTIME / "npm-globalrc"
    global_config.touch(exist_ok=True)
    # Deliberately construct a fresh environment; never enumerate or copy keys.
    env = {"PATH": os.environ.get("PATH", os.defpath), "LANG": "en_US.UTF-8"}
    env.update({key: str(value) for key, value in directories.items()})
    env.update({
        "npm_config_userconfig": str(BASE / ".npmrc"),
        "npm_config_globalconfig": str(global_config),
        "npm_config_update_notifier": "false",
        "npm_config_audit": "false",
        "npm_config_fund": "false",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    return env


def running_pid():
    if not STATE.exists():
        return None
    try:
        pid = int(json.loads(STATE.read_text())["pid"])
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True, text=True, check=False,
        )
        if result.returncode == 0 and "@deepseek-ai/dsh" in result.stdout:
            return pid
    except (OSError, ValueError, KeyError):
        pass
    return None


def healthy():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(URL, timeout=2) as response:
            return response.status == 200
    except urllib.error.HTTPError as error:
        return error.code == 401 and error.read(256).startswith(b"dsh web authentication required;")
    except (OSError, urllib.error.URLError):
        return False


def access_url():
    try:
        return json.loads(STATE.read_text()).get("url", URL)
    except (OSError, ValueError):
        return URL


def port_available():
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", 3080))
            return True
        except OSError:
            return False


def start():
    env = local_environment()
    pid = running_pid()
    if pid:
        print(f"Harness is already running (PID {pid}): {access_url()}")
        return
    if not port_available():
        raise SystemExit("Port 3080 is occupied; no existing process was stopped.")
    command = [
        "npx", "--no-install", "@deepseek-ai/dsh", "web",
        "--host", "127.0.0.1", "--port", "3080", "--no-open",
    ]
    with LOG.open("ab") as log:
        log_start = log.tell()
        process = subprocess.Popen(
            command, cwd=BASE, env=env, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
    STATE.write_text(json.dumps({"pid": process.pid}) + "\n")
    for _ in range(90):
        if process.poll() is not None:
            STATE.unlink(missing_ok=True)
            raise SystemExit(f"Harness exited; inspect {LOG}")
        if healthy():
            with LOG.open("r") as log:
                log.seek(log_start)
                first_line = log.readline(1024).strip()
            match = re.fullmatch(r"dsh web: (http://127\.0\.0\.1:3080/\?token=[A-Za-z0-9_-]+)", first_line)
            if match:
                STATE.write_text(json.dumps({"pid": process.pid, "url": match.group(1)}) + "\n")
                print(f"Harness started in background (PID {process.pid}): {match.group(1)}")
                print(f"Select workspace: {BASE / 'workspace'}")
                return
        time.sleep(0.5)
    raise SystemExit(f"Startup is still pending; inspect {LOG}")


def stop():
    pid = running_pid()
    if not pid:
        STATE.unlink(missing_ok=True)
        print("Harness is not running.")
        return
    os.killpg(pid, signal.SIGTERM)
    for _ in range(60):
        if not running_pid() and port_available():
            STATE.unlink(missing_ok=True)
            print("Harness stopped.")
            return
        time.sleep(0.25)
    raise SystemExit("Harness is still stopping; try status again shortly.")


def main():
    action = sys.argv[1] if len(sys.argv) == 2 else ""
    if action == "start":
        start()
    elif action == "stop":
        stop()
    elif action == "restart":
        stop()
        start()
    elif action == "status":
        pid = running_pid()
        print(f"Running (PID {pid}), HTTP healthy={healthy()}: {access_url()}" if pid else "Stopped")
    else:
        raise SystemExit("Usage: python3 harness.py {start|stop|restart|status}")


if __name__ == "__main__":
    main()
