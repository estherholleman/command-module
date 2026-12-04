---
name: co
description: "Clock out to stop tracking time. Use when the user says 'clock out', 'co', 'stop timer', 'stop tracking', or wants to end a timed work session. Derives session type and title from conversation context."
---

# Clock Out

Stop this conversation's time clock, derive session metadata from conversation context, and write the time entry. The row, the history entry and the clock removal happen in one locked command (Step 4).

## Context

- Per-session clock state: `/Users/esther/prog/missioncontrol/tracking/.active-clocks/${clock_session_id}.json`
- Timesheet CSV: `/Users/esther/prog/missioncontrol/reports/timesheet.csv`
- Attribution resolver (repo, project, group): `python3 /Users/esther/prog/missioncontrol/scripts/attribution.py resolve` (falls back to the `projects.yaml` cluster when the Finder tree has no answer)

## Preamble: resolve session ID

Resolve `clock_session_id` once: use an explicit `--session-id <id>` or the ID the user supplies for this conversation, then a nonempty `$CODEX_THREAD_ID`, then a nonempty `$CLAUDE_SESSION_ID`. Remove `--session-id` and its value before interpreting remaining arguments. When called from wrap-up, use the ID it passes without reselecting it.

## Quick mode (`--minutes <n>`)

Wrap-up passes `--minutes <n>` after the user has confirmed the time. In quick mode:

- Use `<n>` as `minutes` instead of the estimator's `suggested_minutes`.
- Take `start_HH:MM` and `end_HH:MM` from the estimator's `start` and `end` (Step 1), so a paused clock's row ends at the pause, or from `--start` and `--end` when wrap-up passes them.
- Derive session type, title and details from the conversation and write them without asking. Skip the confirmations in Steps 2 and 3 and the long-session check.
- Still resolve an `unassigned` repo in Step 1.5, because the row cannot be filed without one.
- Use the `--tasks T0NN,...` that wrap-up passes (the tasks this session worked on) for the row's `workstream` and pass them on to the clock-out command; see Step 4.
- When wrap-up passes `--auto` (an automatic wrap, where nobody answers questions), it also passes `--start HH:MM --end HH:MM` from its own Step 1 estimate. Do not run the estimator again: the wrap turn's own tool calls have moved the clock by then, so a second estimate would stretch the row into the quiet wait before the wrap. Use the passed `--minutes`, `--start` and `--end` as they are, read only `repo`, `cluster`, `project`, `group` and `date` from the clock file, add `--source auto-wrap` to the clock-out command in Step 4, and ask nothing in Step 1.5: an `unassigned` repo is written as unassigned and named in the report.
- Use the `--project <ref>` that wrap-up passes (the project of the tasks it touched) for the row's `project` and `group`; see Step 1.

Before any clock operation, require a nonempty ID matching `^[A-Za-z0-9][A-Za-z0-9._-]*$`. If no valid ID is available, stop clock handling and report: "Cannot identify this conversation's clock. Supply --session-id <id> or a valid CODEX_THREAD_ID / CLAUDE_SESSION_ID. Wrap-up can still run without a clock check."

Use the same ID for the clock filename and CSV `session_id`. Never infer it from the repo name, recent transcripts, or other clock files, and never access `.active-clocks/.json`.

In each shell call that uses `${clock_session_id}`, bind the resolved value with proper shell quoting; assignments from earlier tool calls may not persist.

## Workflow

### Step 1: Read this session's clock

```bash
cat "/Users/esther/prog/missioncontrol/tracking/.active-clocks/${clock_session_id}.json"
```

- **If the file does not exist**: tell the user verbatim:
  > No clock file at `/Users/esther/prog/missioncontrol/tracking/.active-clocks/${clock_session_id}.json` for this session. It may already have been closed, or this host may not have created one. Run `/ci --session-id <resolved-id>` to start a new clock if you want to log this session.
  
  Then stop.
- **If it exists**: extract `repo`, `cluster`, `project`, `group`, `date`, `session_id`. Then run the estimator, which also stamps `wrap_started_at` so a dashboard Stop cannot write a second row meanwhile:

  ```bash
  python3 /Users/esther/prog/command-module/plugins/command-module/skills/wrap-up/scripts/suggest-minutes.py --mark-wrap "/Users/esther/prog/missioncontrol/tracking/.active-clocks/${clock_session_id}.json"
  ```

  Use its `suggested_minutes` as `minutes` (unless `--minutes` was given), and its `start` and `end` as `start_HH:MM` and `end_HH:MM`. Do not compute "now minus start": a pause moves `start`, and `accrued_seconds` holds the time before it.
  Normalize every timestamp to local-naive time before arithmetic: parse ISO
  (`Z` becomes `+00:00`), convert any aware value with `astimezone()`, then remove
  `tzinfo`; leave already-naive local values unchanged. Compare with
  `datetime.now()`. Do not mix offset-aware and naive datetimes, or remove an
  offset without converting. Parsing failure is a blocker; preserve the clock.

- **Attribution.** If the clock has no `attribution` field (it was armed before 26 Oct 2026), or wrap-up passed `--project <ref>`, resolve it again and use the result's `repo`, `cluster`, `project` and `group`:

  ```bash
  python3 /Users/esther/prog/missioncontrol/scripts/attribution.py resolve --cwd "<clock cwd>" [--project <ref>]
  ```

  The resolver routes code repos such as `/Users/esther/prog/music` to `musical-ideas`, worktrees to their main repo, and chat folders and the home folder to `unassigned`. If the command fails, keep the clock's values.

### Step 1.5: Resolve the repo if "unassigned"

If `repo == "unassigned"` (the session ran in the home folder, a chat folder or another folder outside `~/prog`), ask the user which repo the work belongs to before writing the row, then run `attribution.py resolve --repo <answer>` for its cluster, project and group.

Offer the onboarded repos from `projects.yaml`. Use the platform's blocking question tool (Claude Code: `AskUserQuestion`; Codex: `request_user_input`; Gemini: `ask_user`). Fallback: present numbered options and wait for the user's reply.

If no question tool is available or the user does not respond, write the row with `--repo unassigned --group unassigned` (the clock-out command then writes no history entry), and tell the user to correct it in the evening reconcile.

### Step 2: Derive session type

Scan the current conversation for what happened. Classify based on the dominant activity:

| Activity signals | Session type |
|---|---|
| Wrote or edited source code files, built features, fixed bugs | execution |
| Reviewed code, ran tests, validated output, checked PRs | review |
| Created plans, broke down tasks, brainstormed, discussed approaches | planning |
| Designed architecture, data models, APIs, schemas, system design | design |
| Refactored code, updated dependencies, cleaned up, migrated | maintenance |

Present the classification for confirmation:
> Session type: **{type}** — sound right?

If the user overrides, use their choice.

### Step 3: Propose title and details

Based on what happened in the conversation:

- **Title**: A concise 1-line summary of the main accomplishment (like a commit message). Keep it under ~80 characters.
- **Details**: A compact semicolon-separated list of specifics — what was done, key decisions, outcomes.

Present both for the user to confirm or edit:
> **Title**: {proposed title}
> **Details**: {proposed details}

### Step 4: Write the row and clock out in one locked step

One command writes the timesheet row and the `history.jsonl` session entry and removes this session's clock, under the clock's lock. Never append the row or the history line yourself, and never use `rm -f` on the clock file: a conversation that closes between a hand-written row and the clock removal would get a second row from the SessionEnd hook.

```bash
/usr/bin/python3 /Users/esther/.claude/hooks/clock-control.py clock-out "${clock_session_id}" \
  --minutes <minutes> --start <start_HH:MM> --end <end_HH:MM> --date <date> \
  --type <session_type> --title "<title>" --details "<details>" \
  --repo <repo> --cluster <cluster> --project "<project>" --group "<group>" \
  [--workstream <workstream>] [--tasks T0NN,T0MM] [--source auto-wrap] [--rearm]
```

Where:
- `date` is from the clock file
- `start_HH:MM` is the estimator's `start`
- `end_HH:MM` is the estimator's `end` (the current local time, or the pause moment when the clock is paused)
- `minutes` is the estimator's `suggested_minutes`, or the `--minutes` value
- `repo`, `cluster`, `project` and `group` are the values from Step 1 or Step 1.5. `project` is the qualified project folder ref (for example `portfolio:T020`) and may be empty; `group` is the group key (for example `idea-greenhouse`) and is empty when only the cluster is known. Leave out a flag to keep the clock's own value.
- `workstream` is `system`, `building`, `business`, `portbase`, `revenue-management` or `personal`: the workstream of the tasks this session worked on, from `python3 /Users/esther/prog/missioncontrol/scripts/attribution.py resolve --repo <repo> --tasks T0NN,T0MM` (its `workstream` field). Leave the flag out when the session touched no task; the reports then derive it at read time ("Hours by workstream" in `/Users/esther/prog/missioncontrol/docs/tracking-protocol.md`).
- `--tasks` lists the tasks this session worked on (wrap-up passes them). The command adds them to the tasks the clock carried (its `tasks` field, set from the paste line, a starter prompt, `clock-control.py set-task` or a status write), and writes the result into the history entry's `tasks` (bare ids for this repo, qualified refs for others) and into the row's 15th column, `tasks` (qualified refs separated by spaces). A clock that never got a task therefore still names the tasks the wrap-up completed or created.
- `--source auto-wrap` is only for an automatic wrap (wrap-up passes `--auto`). The command then adds a note to the details that the minutes were taken from the clock without asking. Every other clock-out writes source `clock`.
- `--rearm` is only for the automatic idle-wrap instruction that tells you to pass it. The clock is then replaced by a fresh one that starts from the user's new message instead of leaving a marker.

Quote every value with the shell quoting it needs; a title or details text with an apostrophe goes in double quotes.

The command prints one JSON object. On `"ok": true` it wrote the row (with `session_id` set to the resolved ID), wrote the history entry (skipped by itself when `repo` is `unassigned` or has no tracking directory), removed this session's clock and left a marker. The marker keeps the wrap-up's own later Edit, Write and commit calls from starting a stray clock, and the next prompt you type removes it, so work after the wrap-up counts normally. The command works for Claude and Codex clocks and touches no other session's clock.

The command never writes the same row twice. Its `reason` field says why it wrote nothing; report the case it names and stop:

- `"reason": "already-logged"` (with `"ok": true` and `"logged": false`): this session's row for this window is already in the timesheet, because this clock-out already ran. Nothing more is needed.
- `"reason": "before-clock"`: the row ends before the conversation's current clock was opened, so its time was already logged and a fresh clock has started since.
- `"reason": "no-clock"`: there is no clock and no row for this window. The session was already clocked out, or a SessionEnd or dashboard Stop logged it with its own times.

On any other `"ok": false`, nothing was written and the clock is left as it was; report the error verbatim.

### Step 5: Confirm

Report to the user:

> Clocked out: **{minutes}** min on **{repo}** ({session_type}) — "{title}"

---

## Edge Cases

- **Very short sessions (<5 min)**: Still log them. The user explicitly clocked in and out.
- **Very long sessions (>8 hours)**: Flag it — "This session is {X} hours. Does that look right, or did you forget to clock out earlier?" If the user provides a corrected end time, pass that as `--end` instead.
- **Clock spans midnight**: The date stays as the clock-in date. Minutes are calculated correctly across midnight.
- **Conversation has no useful context**: Ask the user directly for title and session_type rather than guessing.
- **Parallel conversations**: Each conversation's resolved `clock_session_id` keys its own clock file. `/co` here only finalizes this session's clock — sibling sessions are unaffected.

## Rules

- **Fail loud, never silent.** Missing or invalid session IDs must surface the guidance above; a missing clock file must name the resolved absolute path. Never respond with a generic "no active clock" — that was the silent-miss bug.
- **Always confirm** session_type, title, and details before writing, except in quick mode, where wrap-up has already confirmed the time and nothing else is asked.
- **Use the estimator's `end`** for the end timestamp (the current local time, or the pause moment).
- **Write the row only through the clock-out command** (Step 4). It writes the CSV row and the history entry and removes the clock in one locked step, so no other finalizer can add a second row.
