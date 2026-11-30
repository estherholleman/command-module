#!/usr/bin/env python3
"""Suggest the minutes to log for this session's clock at wrap-up.

Usage: suggest-minutes.py [--mark-wrap] <clock-file>

--mark-wrap also stamps wrap_started_at = now on the clock, so a dashboard Stop refuses
while this wrap-up runs (a failure to stamp is noted on stderr and never fails the estimate).

Prints one JSON object:
  clock_minutes      honest-clock minutes (accrued_seconds + open sub-span), main thread only
  transcript_minutes engaged minutes from the main transcript AND its subagent transcripts
  span_minutes       wall-clock minutes from window start to now (upper bound, includes idle)
  suggested_minutes  max(clock_minutes, transcript_minutes); the clock alone when the clock
                     was paused in this window (the transcript would bill the paused stretch)
  start / end        HH:MM of the suggested window, date = clock date; while the clock is
                     paused, end and the end of span_minutes are the pause moment

The honest clock only advances on main-thread tools and turns, so long subagent or
background runs leave it quiet. Subagent transcripts (<session>/subagents/*.jsonl next to
the main transcript) carry timestamps for that work. Gaps between moments count by the
clock hooks' gap rule (~/.claude/hooks/_clock_shared.py: up to the wrap window in full,
longer ones minus the stretches the display was off); without the hooks, by the window alone.
"""

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

IDLE_GAP_SECONDS = 60 * 60

try:
    sys.path.insert(0, str(Path.home() / ".claude" / "hooks"))
    from _clock_shared import gap_credit, paused_since
except Exception:
    def gap_credit(a, b):
        gap = (b - a).total_seconds()
        return gap if 0 < gap <= IDLE_GAP_SECONDS else 0.0

    def paused_since(clock, since):
        if clock.get("paused_at"):
            return True
        for _start, end in clock.get("pauses") or []:
            try:
                if since is None or datetime.fromisoformat(end) >= since:
                    return True
            except Exception:
                return True
        return False


def engine_for(clock):
    """The engine module that fits this clock (Codex clocks use the Codex copy), or
    None when the hooks cannot be imported. Same rule as clock-control.engine_for."""
    try:
        spec = importlib.util.spec_from_file_location(
            "suggest_clock_control", str(Path.home() / ".claude" / "hooks" / "clock-control.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.engine_for(clock)
    except Exception:
        return None


def mark_wrap(clock, clock_file, engine, now):
    """Stamp wrap_started_at through the engine's update_clock. Never raises."""
    try:
        session_id = clock.get("session_id") or Path(clock_file).stem
        stamp = now.strftime("%Y-%m-%dT%H:%M:%S")

        def mutate(c):
            c["wrap_started_at"] = stamp

        if engine is None:
            from _clock_shared import update_clock
        else:
            update_clock = engine.update_clock
        if update_clock(session_id, mutate) is None:
            print("suggest-minutes: could not stamp wrap_started_at (no readable clock)", file=sys.stderr)
    except Exception as exc:
        print(f"suggest-minutes: could not stamp wrap_started_at: {exc}", file=sys.stderr)


def parse(ts):
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def transcript_times(path, since, now):
    times = []
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return times
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") not in ("user", "assistant"):
            continue
        dt = parse(entry.get("timestamp"))
        if dt is None or (since and dt < since) or dt > now:
            continue
        times.append(dt)
    return times


def engaged(times, credit=None):
    """Sum of the gaps between consecutive moments, each counted by gap_credit."""
    if len(times) < 2:
        return 0, None, None
    times = sorted(times)
    total = sum((credit or gap_credit)(a, b) for a, b in zip(times, times[1:]))
    return int(total / 60), times[0], times[-1]


def main():
    args = sys.argv[1:]
    mark = "--mark-wrap" in args
    args = [a for a in args if a != "--mark-wrap"]
    if len(args) != 1:
        sys.exit("usage: suggest-minutes.py [--mark-wrap] <clock-file>")
    try:
        clock = json.loads(Path(args[0]).read_text())
    except (OSError, ValueError) as exc:
        sys.exit(f"suggest-minutes: cannot read clock file {args[0]}: {exc}")
    now = datetime.now()
    engine = engine_for(clock)
    credit = getattr(engine, "gap_credit", gap_credit)
    paused_fn = getattr(engine, "paused_since", paused_since)
    paused_at = parse(clock.get("paused_at"))
    end = min(paused_at, now) if paused_at else now

    clock_minutes = 0
    window_start = None
    if clock.get("start"):
        start = parse(clock["start"])
        last = parse(clock.get("last_activity")) or start
        open_secs = max(0.0, (min(last, end) - start).total_seconds())
        clock_minutes = int((int(clock.get("accrued_seconds") or 0) + open_secs) / 60)
        window_start = parse(clock.get("work_start")) or start

    since = parse(clock.get("wrapped_at") or clock.get("opened_at"))
    times = []
    main_path = clock.get("transcript_path")
    if main_path:
        times += transcript_times(main_path, since, end)
        subagents = Path(main_path).with_suffix("") / "subagents"
        for sub in sorted(subagents.glob("*.jsonl")) if subagents.is_dir() else []:
            times += transcript_times(sub, since, end)
    transcript_minutes, first, _ = engaged(times, credit)

    candidates = [t for t in (window_start, first) if t]
    window_start = min(candidates) if candidates else end
    suggested = clock_minutes if paused_fn(clock, since) else max(clock_minutes, transcript_minutes)
    # Stamp wrap_started_at only when there is something to log: a wrap that logs
    # nothing (no clock minutes, no transcript minutes) never reaches /co's clock-out,
    # and its stamp would then block a dashboard Stop for 20 minutes.
    if mark and (clock_minutes > 0 or transcript_minutes > 0):
        mark_wrap(clock, args[0], engine, now)
    print(json.dumps({
        "repo": clock.get("repo"),
        "date": clock.get("date"),
        "clock_minutes": clock_minutes,
        "transcript_minutes": transcript_minutes,
        "span_minutes": int((end - window_start).total_seconds() / 60),
        "suggested_minutes": max(1, suggested),
        "start": window_start.strftime("%H:%M"),
        "end": end.strftime("%H:%M"),
    }))


if __name__ == "__main__":
    main()
