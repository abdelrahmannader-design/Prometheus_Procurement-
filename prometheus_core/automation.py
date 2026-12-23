"""Unattended updating: which checks follow a release, when a brief is due, the single-writer lock between the open
app and a background run, and the Windows scheduled task. Pure logic apart from the lock and ``run_schtasks``."""
from __future__ import annotations

import datetime as dt
import os
from xml.sax.saxutils import escape

from .signal_status import day

DEFAULTS = {"brief": True, "background": False, "time": "08:00, 20:00", "keep": 60}
TASK = "Prometheus Market Update"


def settings(state):
    """The user's automation settings, completed with defaults (stored in state['ui']['market_auto'])."""
    s = state.setdefault("ui", {}).setdefault("market_auto", {})
    for k, v in DEFAULTS.items():
        s.setdefault(k, v)
    return s


def clock(text):
    """'8:5' → '08:05'; ValueError when it is not a time of day."""
    h, m = str(text).strip().split(":")
    t = dt.time(int(h), int(m))
    return f"{t:%H:%M}"


def clocks(text):
    """'8:00, 20:00' → ['08:00', '20:00'], one to four times; ValueError otherwise."""
    out = sorted({clock(p) for p in str(text).split(",") if p.strip()})
    if not 1 <= len(out) <= 4:
        raise ValueError("Enter one to four times, for example 08:00, 20:00")
    return out


# ── release times ────────────────────────────────────────────────────────
def eastern_to_local(date, hour, minute=0):
    """A US Eastern wall time as naive local time (Windows Python ships no time zone data)."""
    def sunday(month, n):
        first = dt.date(date.year, month, 1)
        return first + dt.timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))
    offset = 4 if sunday(3, 2) <= date < sunday(11, 1) else 5
    utc = dt.datetime.combine(date, dt.time(hour, minute), dt.timezone.utc) + dt.timedelta(hours=offset)
    return utc.astimezone().replace(tzinfo=None)


def release_moments(schedule, now, back=7):
    """[(source or score group, local time it is published)] over the last ``back`` days."""
    out = []
    today = now.date()
    for i in range(back + 1):
        d = today - dt.timedelta(days=i)
        if d.isoformat() in (schedule.get("wasde_dates") or {}).get("dates", []):
            out += [(k, eastern_to_local(d, 12)) for k in ("WASDE", "balances")]
        for e in ((schedule.get("calendar") or {}).get("months") or {}).get(d.isoformat()[:7], []):
            if e.get("date") != d.isoformat():
                continue
            hour = 15 if str(e.get("time", "")).startswith("3:00") else 16 if str(e.get("time", "")).startswith("4:00") else 12
            out.append(("oil" if e.get("name") == "Fats and Oils" else "USDA", eastern_to_local(d, hour)))
        if d.weekday() == 4:
            out.append(("CFTC", eastern_to_local(d, 15, 30)))
        if d.weekday() == 3:
            out += [(k, eastern_to_local(d, 8, 30)) for k in ("sales_CORN", "sales_SOYBEAN", "sales_SBM", "sales_WHEAT", "drought")]
    return out


def after_release(schedule, checks, now, grace=10, have=None, retry=20):
    """Keys to check now because a report has come out since their last check, instead of waiting for the normal
    interval. A WASDE that is published but not downloaded yet is tried again every ``retry`` minutes for two days."""
    due = set()
    for key, moment in release_moments(schedule, now):
        ready = moment + dt.timedelta(minutes=grace)
        if now < ready:
            continue
        try:
            last = dt.datetime.fromisoformat((checks.get(key) or {}).get("at", ""))
        except (TypeError, ValueError):
            continue                                   # never checked: the normal timer handles it
        if last < ready:
            due.add(key)
        elif key in ("WASDE", "balances") and now - moment < dt.timedelta(days=2):
            got = day((have or {}).get(key))
            if (not got or got < moment.date()) and now - last >= dt.timedelta(minutes=retry):
                due.add(key)
    return due


# ── when to write a brief ────────────────────────────────────────────────
def fingerprint(facts, dates):
    """What makes a second brief on the same day worthwhile: a new report or a changed direction or book."""
    return {"directions": {b: v["direction"] for b, v in facts["boards"].items()},
            "unpriced": {b: round(v["unpriced"]) for b, v in facts["boards"].items()},
            "contracts": {i: v["action"] for i, v in facts.get("contracts", {}).items()},
            "reports": {k: str(v) for k, v in sorted(dates.items()) if v}}


def brief_due(log, today, mark):
    """'new' (none today), 'update' (something important changed since today's brief) or ''."""
    last = log[-1] if log else None
    if not last or last.get("date") != today.isoformat():
        return "new"
    return "update" if last.get("mark") != mark else ""


def previous_facts(log, today):
    """The facts of the last brief of an earlier day."""
    return next((r.get("facts") for r in reversed(log) if r.get("date", "") < today.isoformat() and r.get("facts")), None)


def remember(log, entry, keep=60):
    """One entry per day: today's replaces the earlier one."""
    log[:] = [r for r in log if r.get("date") != entry["date"]][-(max(keep, 2) - 1):] + [entry]


# ── one writer at a time ─────────────────────────────────────────────────
class Lock:
    """An operating-system lock on a small file, released even if the process dies."""

    def __init__(self, path):
        self.path, self.handle = path, None
        self.stop = path + ".stop"

    def acquire(self, owner):
        handle = open(self.path, "a+b", buffering=0)
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(4096)                      # past the text, so others can still read the owner
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        handle.truncate(0); handle.write(owner.encode("ascii"))
        return True

    def owner(self):
        try:
            with open(self.path, "rb", buffering=0) as f:
                return f.read(32).decode("ascii", "replace")
        except OSError:
            return ""

    def ask_to_stop(self):
        with open(self.stop, "w", encoding="ascii") as f:
            f.write("stop")

    def asked_to_stop(self):
        return os.path.exists(self.stop)

    def clear_stop(self):
        try:
            os.remove(self.stop)
        except OSError:
            pass

    def release(self):
        if self.handle:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.handle.seek(4096)
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.handle.close()
            self.handle = None


# ── Windows scheduled task ───────────────────────────────────────────────
def command(executable, script, frozen=False):
    """(program, arguments) that start a background update with no console window."""
    if frozen:
        return executable, "--background"
    folder, name = os.path.split(executable)
    quiet = os.path.join(folder, "pythonw.exe")
    if name.lower() == "python.exe" and os.path.exists(quiet):
        executable = quiet
    return executable, f'"{script}" --background'


def task_xml(program, arguments, folder, at, user, today):
    """Daily at each time in ``at`` while the user is signed in; started late if the PC was off; at most 15 minutes."""
    e = escape
    starts = "\n    ".join(f"<CalendarTrigger><StartBoundary>{today.isoformat()}T{t}:00</StartBoundary><Enabled>true</Enabled>"
                           "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>" for t in clocks(at))
    return f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Updates Prometheus market data and writes the Market Brief.</Description></RegistrationInfo>
  <Triggers>
    {starts}
  </Triggers>
  <Principals><Principal id="Author"><UserId>{e(user)}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT15M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{e(program)}</Command><Arguments>{e(arguments)}</Arguments><WorkingDirectory>{e(folder)}</WorkingDirectory></Exec></Actions>
</Task>
'''


def run_schtasks(args):
    """(ok, message). Windows only."""
    import subprocess
    if os.name != "nt":
        return False, "Background updates need Windows."
    try:
        r = subprocess.run(["schtasks"] + args, capture_output=True, text=True, errors="replace", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr or r.stdout).strip()


def install(program, arguments, folder, at, runner=run_schtasks, today=None):
    """Create or replace the daily task for the current Windows user."""
    import tempfile
    user = "\\".join(x for x in (os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")) if x)
    fd, path = tempfile.mkstemp(suffix=".xml", prefix="prometheus_task_")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            f.write(task_xml(program, arguments, folder, at, user, today or dt.date.today()))
        return runner(["/Create", "/TN", TASK, "/XML", path, "/F"])
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def remove(runner=run_schtasks):
    return runner(["/Delete", "/TN", TASK, "/F"])
