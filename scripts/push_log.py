"""Once-a-day guard for the group pushes: the scheduled run and its backups skip a channel that already delivered today.

The first push of each report also keeps a copy of that state in data/reported/: the next morning report and the
day's flash alerts count changes from what the group last received."""
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "data/push_log.json"
STATE = PATH.parent / "state.json"
REPORTED = PATH.parent / "reported"
KEEP_REPORTS = 10
REPORT_HOUR = 7   # Beijing time; night runs refresh the site, the first run after this sends the day's report
TZ = timezone(timedelta(hours=8))


def today():
    return datetime.now(TZ).date().isoformat()


def load():
    try:
        log = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return log if isinstance(log, dict) else {}


def save(log):
    PATH.write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sent(channel):
    return load().get(channel) == today()


def snapshot():
    """Keep the state a report was built from; a backup run that retries one channel later does not replace it."""
    state = json.loads(STATE.read_text(encoding="utf-8"))
    target = REPORTED / f"{state['date']}.json"
    # A forced re-push is the report the group saw last, so alerts and tomorrow's changes count from it.
    if os.getenv("FORCE") == "true" or not target.exists():
        REPORTED.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STATE, target)
    prune()


def prune():
    for old in sorted(REPORTED.glob("*.json"))[:-KEEP_REPORTS]:
        old.unlink()


def last_report(day, include_day=True):
    """The newest reported state dated on or before `day` (strictly before it when include_day is False)."""
    days = sorted(p for p in REPORTED.glob("*.json") if (p.stem <= day if include_day else p.stem < day))
    return json.loads(days[-1].read_text(encoding="utf-8")) if days else None


def record(channel):
    log = load()
    log[channel] = today()
    save(log)
    snapshot()


def state_date():
    try:
        return json.loads(STATE.read_text(encoding="utf-8")).get("date")
    except (OSError, ValueError, AttributeError):
        return None


def status(channel, now=None, data_date=None):
    """sent / wait / stale / due. `stale` means the state was not collected today, so the report would repeat old data."""
    now = now or datetime.now(TZ)
    if sent(channel):
        return "sent"
    if now.hour < REPORT_HOUR:
        return "wait"
    if data_date is not None and data_date != now.date().isoformat():
        return "stale"
    return "due"


if __name__ == "__main__":
    action, channel = sys.argv[1], sys.argv[2]
    if action == "check":
        print(status(channel, data_date=state_date() or ""))
    elif action == "record":
        record(channel)
    else:
        sys.exit(f"unknown action {action}")
