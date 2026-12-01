#!/usr/bin/env python3
"""Suggest the minutes to log for this session's clock at wrap-up.

Usage: suggest-minutes.py [--mark-wrap] [--auto] <clock-file>

--mark-wrap also stamps wrap_started_at = now on the clock, so a dashboard Stop refuses
while this wrap-up runs (a failure to stamp is noted on stderr and never fails the estimate).

--auto is for an automatic wrap (the idle watcher's WRAP-NOW turn, or the return hook's
late wrap), where nobody answers the time question. The window then ends at the burst
end: the `auto_wrap_burst` the watcher or the return hook stamped when it triggered the
wrap (which the wrap turn's own tool calls cannot move), else the clock's
`last_activity`, or the pause moment when that is earlier. So the
quiet wait before the automatic wrap and the wrap turn itself are never billed, and the
output carries "auto": true. The wrap-up logs `suggested_minutes` as it stands.

Prints one JSON object:
  clock_minutes      honest-clock minutes (accrued_seconds + open sub-span), main thread only
  transcript_minutes engaged minutes from the main transcript AND its subagent transcripts,
                     with every recorded pause clipped out of the gaps between moments
  span_minutes       wall-clock minutes from window start to end (upper bound, includes idle)
  suggested_minutes  max(clock_minutes, transcript_minutes)
  start / end        HH:MM of the suggested window, date = clock date; while the clock is
                     paused, end and the end of span_minutes are the pause moment
  auto               true with --auto

The honest clock only advances on main-thread tools and turns, so long subagent or
background runs leave it quiet. Subagent transcripts (<session>/subagents/*.jsonl next to
the main transcript) carry timestamps for that work. Gaps between moments count by the
clock hooks' gap rule (~/.claude/hooks/_clock_shared.py: up to the wrap window in full,
longer ones minus the stretches the display was off); without the hooks, by the window alone.
A pause (the clock's `pauses` list and an open `paused_at`) is cut out of every gap, so
the activity before and after a pause counts and the paused stretch counts nothing.
"""

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

IDLE_GAP_SECONDS = 60 * 60

try:
    sys.path.insert(0, str(Path.home() / ".claude" / "hooks"))
    from _clock_shared import gap_credit, pause_intervals, in_pause, clipped_engaged_seconds
except Exception:
    def gap_credit(a, b):
        gap = (b - a).total_seconds()
        return gap if 0 < gap <= IDLE_GAP_SECONDS else 0.0

    def pause_intervals(clock):
        out = []
        for item in clock.get("pauses") or []:
            try:
                start, end = parse(item[0]), parse(item[1])
            except Exception:
                continue
            if start is not None and end is not None and end > start:
                out.append((start, end))
        open_at = parse(clock.get("paused_at"))
        if open_at is not None:
            out.append((open_at, datetime.max))
        return sorted(out)

    def in_pause(dt, pauses):
        return any(start < dt < end for start, end in pauses)

    def clipped_engaged_seconds(times, pauses, credit=None):
        credit = credit or gap_credit
        total = 0.0
        for a, b in zip(times, times[1:]):
            cur = a
            for start, end in pauses:
                if end <= cur or start >= b:
                    continue
                if start > cur:
                    total += credit(cur, start)
                cur = max(cur, end)
                if cur >= b:
                    break
            if cur < b:
                total += credit(cur, b)
        return total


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


def engaged(times, credit=None, pauses=(), clip=None):
    """Sum of the gaps between consecutive moments, each counted by gap_credit, with
    every pause clipped out (`clip` is the engine's clipped_engaged_seconds). Returns
    (minutes, first, last) where first and last are the moments outside the pauses."""
    times = sorted(times)
    outside = [t for t in times if not in_pause(t, pauses)]
    if len(times) < 2 or not outside:
        return 0, None, None
    total = (clip or clipped_engaged_seconds)(times, list(pauses), credit or gap_credit)
    return int(total / 60), outside[0], outside[-1]


def main():
    args = sys.argv[1:]
    mark = "--mark-wrap" in args
    auto = "--auto" in args
    args = [a for a in args if a not in ("--mark-wrap", "--auto")]
    if len(args) != 1:
        sys.exit("usage: suggest-minutes.py [--mark-wrap] [--auto] <clock-file>")
    try:
        clock = json.loads(Path(args[0]).read_text())
    except (OSError, ValueError) as exc:
        sys.exit(f"suggest-minutes: cannot read clock file {args[0]}: {exc}")
    now = datetime.now()
    engine = engine_for(clock)
    credit = getattr(engine, "gap_credit", gap_credit)
    clip = getattr(engine, "clipped_engaged_seconds", clipped_engaged_seconds)
    paused_at = parse(clock.get("paused_at"))
    end = min(paused_at, now) if paused_at else now
    burst = clock.get("auto_wrap_burst") if auto else None
    burst_end = parse((burst or {}).get("end")) if isinstance(burst, dict) else None
    if auto:
        # An automatic wrap logs the ended burst only: its window stops at the burst end.
        # The watcher or the return hook stamped that burst (`auto_wrap_burst`) before the
        # wrap turn's own tool calls moved `start` and `last_activity`; without the stamp,
        # the clock's `last_activity` is the burst end.
        fallback_end = burst_end or parse(clock.get("last_activity")) or parse(clock.get("burst_end"))
        if fallback_end is not None:
            end = min(end, fallback_end)

    clock_minutes = 0
    window_start = None
    if burst_end is not None:
        clock_minutes = int(int(burst.get("clock_seconds") or 0) / 60)
        window_start = parse(burst.get("work_start")) or burst_end
    elif clock.get("start"):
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
    pauses = getattr(engine, "pause_intervals", pause_intervals)(clock)
    transcript_minutes, first, _ = engaged(times, credit, pauses, clip)

    candidates = [t for t in (window_start, first) if t]
    window_start = min(candidates) if candidates else end
    suggested = max(clock_minutes, transcript_minutes)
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
        **({"auto": True} if auto else {}),
    }))


if __name__ == "__main__":
    main()
