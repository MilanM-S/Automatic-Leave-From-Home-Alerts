"""
Decides which notifications are due. Pure logic, so it can be tested without a phone.

For each upcoming duty (target = alarm time, or "start getting ready" when no alarm is needed):
  heads-up  the evening before the target, e.g. "Set your alarm for 04:10 tomorrow"
  changed   after the heads-up, when the leave time moves by at least N minutes
  ready     when it is time to start getting ready
  leave     a few minutes before the leave time
What was already sent is remembered in `sent` (saved to disk), so restarts never repeat messages.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

import leavetime as lt


@dataclass
class Message:
    title: str
    body: str
    tag: str
    ttl: int = 3600
    url: str = "/"


def load_state(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(path: str, sent: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sent, f)
    os.replace(tmp, path)


def day_word(target: datetime, now: datetime) -> str:
    d = (target.date() - now.date()).days
    return "today" if d == 0 else "tomorrow" if d == 1 else f"{target:%a %d %b}"


def headsup_time(target: datetime, hhmm: str) -> datetime:
    """The latest occurrence of hh:mm that is at least an hour before the target."""
    h, m = (int(x) for x in hhmm.split(":"))
    cand = target.replace(hour=h, minute=m, second=0, microsecond=0)
    if cand > target - timedelta(minutes=60):
        cand -= timedelta(days=1)
    return cand


def evaluate(items: list, now: datetime, cfg: dict, sent: dict) -> list[Message]:
    msgs: list[Message] = []
    live = set()
    for it in items:
        plan, adv = it["plan"], it["adv"]
        d = plan.duty
        key = f"{d.profile.name}|{d.report.isoformat()}"
        live.add(key)
        rec = sent.setdefault(key, {"report": d.report.isoformat()})
        target = adv["alarm"] if adv["kind"] == "alarm" else adv["start"]
        drive = lt.fmt_duration(plan.drive_min)
        label = d.ref
        tail = f"Report {d.report:%H:%M} · {label} · {drive} drive."
        plan_tag = f"plan-{key}"

        # 1. Evening heads-up
        if cfg["heads_up"] and "heads_up" not in rec:
            if now >= headsup_time(target, cfg["heads_up_time"]):
                if target > now + timedelta(minutes=10):
                    when = day_word(target, now)
                    if adv["kind"] == "alarm":
                        title = f"Set your alarm for {adv['alarm']:%H:%M} {when}"
                        body = f"Start getting ready {adv['start']:%H:%M}, leave home {plan.leave:%H:%M}. {tail}"
                    else:
                        title = f"Start getting ready at {adv['start']:%H:%M} {when}"
                        body = f"Leave home {plan.leave:%H:%M}. {tail}"
                    msgs.append(Message(title, body, plan_tag, ttl=6 * 3600))
                    rec["heads_up"] = now.isoformat()
                else:
                    rec["heads_up"] = "skipped"            # too late to be useful
                rec["announced_leave"] = plan.leave.isoformat()
        elif not cfg["heads_up"] and "announced_leave" not in rec and plan.leave - now < timedelta(hours=24):
            rec["announced_leave"] = plan.leave.isoformat()   # silent baseline for change detection

        # 2. Leave time changed after it was announced
        if cfg["changes"] and rec.get("announced_leave") and "leave" not in rec:
            old = datetime.fromisoformat(rec["announced_leave"])
            diff = plan.leave - old
            if abs(diff) >= timedelta(minutes=cfg["change_min"]) and plan.leave > now + timedelta(minutes=5):
                if adv["kind"] == "alarm" and adv["alarm"] > now:
                    extra = f"Set your alarm for {adv['alarm']:%H:%M}. "
                elif adv["start"] > now:
                    extra = f"Start getting ready at {adv['start']:%H:%M}. "
                else:
                    extra = ""
                title = (f"Leave earlier: {plan.leave:%H:%M} (was {old:%H:%M})" if diff < timedelta(0)
                         else f"You can leave later: {plan.leave:%H:%M} (was {old:%H:%M})")
                msgs.append(Message(title, extra + tail, plan_tag, ttl=3600))
                rec["announced_leave"] = plan.leave.isoformat()

        # 3. Time to start getting ready
        if cfg["ready"] and "ready" not in rec and now >= adv["start"]:
            if now - adv["start"] <= timedelta(minutes=30) and plan.leave > now:
                mins = int((plan.leave - now).total_seconds() // 60)
                msgs.append(Message("Time to start getting ready",
                                    f"Leave home at {plan.leave:%H:%M} ({lt.fmt_duration(mins)} from now). {tail}",
                                    f"ready-{key}", ttl=900))
                rec["ready"] = now.isoformat()
            else:
                rec["ready"] = "skipped"

        # 4. About to leave
        if cfg["leave"] and "leave" not in rec and now >= plan.leave - timedelta(minutes=cfg["leave_lead_min"]):
            if now <= plan.leave + timedelta(minutes=15):
                mins = int((plan.leave - now).total_seconds() // 60)
                title = "Time to leave" if mins <= 0 else f"Leave in {mins} min ({plan.leave:%H:%M})"
                msgs.append(Message(title, tail, f"leave-{key}", ttl=600))
                rec["leave"] = now.isoformat()
            else:
                rec["leave"] = "skipped"

    for key in list(sent):                                  # forget old duties
        if key not in live and datetime.fromisoformat(sent[key]["report"]) < now - timedelta(days=1):
            del sent[key]
    return msgs