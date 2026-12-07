---
name: wrap-up
description: "Wrap up this session and update all tracking files. Use when the user says 'wrap up', 'end session', 'wrap this up', or wants to finalize session state and commit changes."
---

# Wrap Up

Finalize the current session by updating tracking files and committing changes.

## Context

Tracking data lives in `/Users/esther/prog/missioncontrol/tracking/{repo-name}/`. Determine the repo with the shared resolver, not from the folder name:

```bash
python3 /Users/esther/prog/missioncontrol/scripts/attribution.py resolve --cwd "$PWD"
```

It routes code repos such as `/Users/esther/prog/music` to their tracking repo (`musical-ideas`), worktrees (`.claude/worktrees/*` and sibling worktree folders) to their main repo, and the home folder and chat folders to `unassigned`. When it says `unassigned`, ask which repo the work belongs to (or, in automatic mode, write no tracking files and report it); never create a new `tracking/{name}/` directory for a folder the resolver does not know. If the command fails, fall back to the first folder under `/Users/esther/prog`.

This session's clock (if any) lives at `/Users/esther/prog/missioncontrol/tracking/.active-clocks/${clock_session_id}.json`. Other conversations have their own clocks in the same directory; do not touch them.

### Optional session ID

- If the user requests `--no-clock` (or says to wrap up without checking a clock), skip all clock operations even if a session ID is available.
- Otherwise resolve `clock_session_id` once: use an explicit `--session-id <id>` or the ID the user supplies for this conversation, then a nonempty `$CODEX_THREAD_ID`, then a nonempty `$CLAUDE_SESSION_ID`.
- Use the same resolved ID throughout wrap-up and pass it explicitly to `/co` if clocking out. Do not reselect an ID during the flow.
- In each shell call that uses `${clock_session_id}`, bind the resolved value with proper shell quoting; assignments from earlier tool calls may not persist.
- Before using an ID in a file path, require it to match `^[A-Za-z0-9][A-Za-z0-9._-]*$`. If it is invalid, report that clock checking was skipped and continue wrap-up.
- If no ID is available, say: "No session ID is available; skipping the clock check. Tracking updates and commits will continue." Do not ask for an ID unless the user specifically wants clock handling.

Never infer an ID from the repo name, recent transcripts, or other clock files. Without an ID, do not read, create, or delete any clock file, including `.active-clocks/.json`. Do not claim there is no running clock when the check was skipped.

## Workflow

The time entry is the only thing wrap-up asks about. Everything else (clocking out, session type, title, details, tracking updates, commit) runs without confirmation.

**Automatic mode.** A wrap is automatic when the hooks started it, not Esther: the turn began with the idle watcher's `WRAP-NOW` instruction, or with the return hook's `[idle-wrap trigger]` instruction in front of her new message. Both tell you to run this skill in AUTOMATIC mode. In automatic mode nothing is asked at all, including the time in Step 1, because nobody is there to answer the question and an open question would block the wrap. A wrap she started herself (`/wrap-up`, or asking for it in words) is interactive.

### Step 1: Suggest the time (first action)

Skip this step when clock checking is disabled or no valid ID was resolved.

Before reading anything else, run the estimator on this session's clock file:

```bash
python3 scripts/suggest-minutes.py --mark-wrap "/Users/esther/prog/missioncontrol/tracking/.active-clocks/${clock_session_id}.json"
```

In automatic mode add `--auto` to that command (`suggest-minutes.py --mark-wrap --auto ...`). The window then ends at the burst end, which the hook that triggered the wrap stamped on the clock (`auto_wrap_burst`, falling back to `last_activity`, or the pause moment), so neither the quiet wait before the automatic wrap nor the wrap turn itself is billed, and the output carries `"auto": true`. Keep its `suggested_minutes`, `start` and `end` for Step 2.5: they are the only estimate this wrap makes.

If the clock file does not exist, skip to Step 2 and mention the skipped clock-out in the report. If the clock never started (`clock_minutes` and `transcript_minutes` are both 0), skip the time entry the same way.

The script prints `suggested_minutes`, which is the larger of the honest clock (main-thread activity, with quiet stretches counted by the clock's gap rule: up to 60 minutes in full, longer ones minus the stretches the display was off) and the engaged time in the main transcript plus its subagent transcripts. Every pause Esther set on the clock is cut out of the transcript's gaps, so agent work before and after a pause counts and the paused stretch counts nothing. While the clock is paused, `end` is the pause moment. It also prints `span_minutes`, the whole window from `start` to `end` including pauses. The `--mark-wrap` flag stamps `wrap_started_at` on the clock, so a dashboard Stop refuses while this wrap-up runs and the two can never both write a row.

**In automatic mode, do not ask.** Take `suggested_minutes` as the confirmed minutes and the estimator's `start` and `end` as the window, and go on to Step 2. Step 2.5 passes `--auto` to `co`, which writes the row with source `auto-wrap` and a note in its details that the minutes were taken from the clock without asking. The report in Step 6 names the minutes the same way.

**In an interactive wrap,** ask one question with the platform's blocking question tool (`AskUserQuestion` in Claude Code, `request_user_input` in Codex, `ask_user` in Gemini):

- Question: "Log **{suggested_minutes} min** on **{repo}** ({start}–{end})?"
- Options: "{suggested_minutes} min (suggested)", and "{span_minutes} min (whole window, incl. pauses)" when `span_minutes` is more than 15 minutes higher. The user types any other number through the free-text option.

Without a question tool, print the same line and wait for a reply; a bare number is the corrected minutes, and anything affirmative accepts the suggestion. Accept answers like "90", "1h30" or "2 hours" and convert them to minutes.

### Step 2: Gather state

Read these in parallel:

- `/Users/esther/prog/missioncontrol/tracking/{repo}/tasks/index.json` -- current task state
- `/Users/esther/prog/missioncontrol/tracking/{repo}/status.json` -- current briefing
- Run `git status` -- check for uncommitted changes

### Step 2.5: Clock out (this session only)

Skip this step when Step 1 was skipped.

Run the `co` skill flow with `--session-id <resolved-id> --minutes <confirmed-minutes>` (in automatic mode also `--auto --start <start> --end <end>` with Step 1's `start` and `end`, so `co` never estimates again after this turn's tool calls have moved the clock), plus `--project <ref>` when the session touched tasks: get the ref from `python3 /Users/esther/prog/missioncontrol/scripts/attribution.py resolve --repo <repo> --tasks T0NN,T0MM` (its `project` field, the project folder most of those tasks sit under; omit the flag when it is empty). That explicit project is the high-trust path for hours per project and group. Pass `--tasks T0NN,T0MM` as well, so `co` writes the row's `workstream` from the same command's `workstream` field. The row must also carry a real title: the session's main accomplishment in one line, never a placeholder. With `--minutes`, `co` derives session type, title and details from the conversation and writes them without asking, writes the CSV row (with `session_id` set to the resolved ID) and the `history.jsonl` entry with `tasks` listing the tasks this session worked on, and clocks this session out. `co` does all three with one `clock-control.py clock-out` command that writes the row and the history entry and removes only this session's clock under the clock's lock, so a SessionEnd in between cannot add a second row. Treat this as the session entry for Step 4, so `history.jsonl` gets one session entry, not two.

### Step 3: Identify changes

Scan the conversation for tasks worked on, status changes, and any uncaptured work. If there are uncaptured items, note them in the summary rather than blocking for confirmation.

### Step 3.2: Sweep for loose ends

Esther should never have to ask "are there any loose ends?". Go through the whole conversation and the working state once, and list everything that is not finished:

- work the conversation said it would do and did not do, and questions Esther asked that got no answer;
- tests that failed, were skipped or were never run after the last change, and reviews that were planned but not run;
- uncommitted or unpushed changes in every repo the session touched, not only the current one, and worktrees, branches or background processes the session started and left behind;
- decisions that are still open, and findings that contradict a document, plan, prompt or task written earlier.

Handle each loose end without asking. Finish it now when it is a small mechanical step, such as a commit, a one-line fix to a file the session wrote, or removing a worktree whose branch is merged. Otherwise record it: a leftover becomes a task in Step 3.6, and a finding that changes earlier work goes to Step 3.7. Keep the list with what happened to each item for the report in Step 6. When the sweep finds nothing, the report says so in one line.

### Step 3.5: Check for an existing task before creating one

Before creating any task, look through the repo's open tasks and its tasks updated in the last 30 days (from the index read in Step 2), and the tasks in the folder where the new task would go (`python3 /Users/esther/prog/missioncontrol/scripts/tree_outline.py --project "<title>"` lists them). When the new item is an update of an existing task, update that task instead of creating a duplicate: change its title, description or status where needed and append a dated note to its file, then say in the report which task was updated and why. Never ask about this. When it is unclear whether the item duplicates an existing task, create the new task and name the possible duplicate in the report. The rule is "Check for an existing task first" in `/Users/esther/prog/missioncontrol/docs/tracking-protocol.md`.

### Step 3.6: Link every starter prompt and every leftover to a task

Every starter prompt this conversation wrote (a file in some repo's `docs/prompts/`), and every piece of work it left for later without a prompt, such as a clean-up of problems the session created, ends this wrap-up as a task. Esther cannot tell from a prompt which task it belongs to, and a prompt without a task gets lost. For each one:

- When an open task already is this work (Step 3.5), set its follow-up fields. Otherwise create a task in the repo the work belongs to, with status `todo`, and place it (Step 4.1).
- The follow-up fields, in the frontmatter and the index entry alike: `starter_prompt` (the prompt's path, absolute or relative to the code repo's root), `start_in` (the absolute folder to open the conversation in, only when it is not the repo's root, for example a worktree), `model` and `effort` (what the next conversation should start with: the prompt's own choice, else `opus` with `high` for orchestration, design or open diagnosis, and `opus` with `medium` for a well-defined build from a written plan), and `follows` (the qualified ref `<repo>:T0NN` of the task the work came out of, usually the task this session worked on). Also set `depends_on` to every unfinished task that must be done before the follow-up can start (`"T0NN"` for the same repo, `"repo:T0NN"` across repos), so the dashboard's order of work shows what to start first.
- A prompt that replaces an earlier prompt of the same series moves the task's `starter_prompt` to the new file, so one task holds one current prompt.
- A new task's title, description and done-when rest only on what this session measured or decided. Write an inference as one, with what it rests on, and never let it set the title or the goal. When the session can check it in about ten minutes with tools already at hand, check it now and write the result; otherwise make that check the task's first step, with a stop rule. The rule is "Keep what was measured apart from what was inferred" under "Starter prompts" in the global instructions.

A deferred Platform component is a leftover too. When this conversation decided or recorded that a component which should be a Platform block is built, kept or extended inside one app while the block waits, such as Esther approving a plan's departure from the component map, create or update that component's task in `tracking/platform/` with `follows`, `depends_on`, `size` and `esther_time`, place it, and name its ref in the plan's departure line and in the map's candidate entry. A decision not to do something at all leaves no task. The rule is "Deferred Platform components" in `/Users/esther/prog/missioncontrol/docs/tracking-protocol.md`.

The dashboard's Follow-ups tab lists these tasks with the line to paste. The fields and the rule are in "Follow-up sessions" in `/Users/esther/prog/missioncontrol/docs/tracking-protocol.md`.

### Step 3.7: Carry today's findings into open prompts and tasks

A finding from today is lost when the prompt that starts the next conversation still describes the old situation. Find the open tasks this session's findings affect: the tasks it worked on, the tasks that list them in `follows` or `depends_on`, and any other open task in the index whose description or starter prompt the findings contradict or complete. For each one, without asking:

- Append a dated note to the task file that states the finding and what it changes for the task. Update its title, description, `depends_on` or status when the finding changes them.
- When the task has a `starter_prompt`, read that prompt and edit it so it is correct again: correct facts, paths and steps that no longer hold, mark steps that are now done, and add the decision or finding the next conversation needs. Keep the prompt short, and do not rewrite parts the findings do not touch. A prompt that needs a different next step altogether gets a new file, and the task's `starter_prompt` moves to it (Step 3.6).
- When an edit adds something this session inferred rather than measured, write it in the prompt's "Inferred, not yet checked" section, as the same global rule requires, never as a fact under the prompt's context.
- Append a `task_updated` line to the repo's `history.jsonl` for each task changed.

Record each change for the report: the task, the prompt when one was edited, and one line on what changed and why.

### Step 4: Update tracking files

Two rules come first, because other sessions write the same files while this one runs:

- **Read `tasks/index.json` fresh just before writing it**, not the copy from Step 2. Merge your changes into that fresh copy, change only the entries you touch, and keep the file's encoding (escaped `\uXXXX` or raw UTF-8) and indent.
- **Allocate each new task ID as one more than the highest ID found in `tasks/index.json` or among the `tasks/T*.md` files on disk.** A concurrent session may have written a task file before its index entry. If the file for the chosen ID appears before you write it, take the next one.

Then write these in parallel:

- Update each modified task's `tasks/T00N.md` frontmatter (status, updated date)
- Update `tasks/index.json` with matching changes (and any new task entries)
- Append to `history.jsonl`: `status_change` entries + `task_created` entries, plus a session entry only when Step 2.5 did not write one. A `task_created` line for a task that Step 4.1 places carries `placed_in` (write the task first, place it, then append its line).
- Write `status.json`: curated briefing with summary, highlights, active/blocked/upcoming tasks

### Step 4.1: Place every new task in the tree

Every task this wrap-up creates gets placed in the portfolio tree, in automatic mode too. Esther never files tasks by hand; a task left unplaced shows in the inbox at the top of the Finder. This step never asks a question and never blocks the wrap-up. The full rule is "Placing tasks in the tree" in `/Users/esther/prog/missioncontrol/docs/tracking-protocol.md`.

Skip this step when the wrap-up created no task. A new subtask added under an existing task already has its parent and needs no placement.

1. **Look at the folders.** Run `python3 /Users/esther/prog/missioncontrol/scripts/tree_outline.py --folders-only --repo {repo}`. It prints the projects that hold this repo's tasks, with their folders, `portfolio:T0NN` keys and rollups; when no project holds the repo's tasks yet, it prints every folder. Use `--project "<title>"` instead when this session's work clearly belongs to one project. If the script reports that there is no portfolio tree yet, leave every new task unplaced and say so in one line.
2. **Choose the folder from the task's content and this session's context.** Pick the deepest folder that fits inside the right project, or the project folder itself when none of its folders fits; a folder marked `ongoing` also counts. A task that is a step of an existing task in this repo goes under that task instead (add its bare ID to the parent's `subtasks`, merged from the parent's file). Never place a task in the root, a group folder or a kind folder (Apps, Tools, Engines, Biomorphic design), and never in an archived or trashed folder.
3. **Write the placement, with the same atomic rules as task writes.**
   - Read the folder's file `/Users/esther/prog/missioncontrol/tracking/portfolio/tasks/T0NN.md` fresh. Append `"{repo}:T0NN"` (qualified and double-quoted) to the end of its `subtasks` list, or add `subtasks: ["{repo}:T0NN"]` on the line after `tags` when it has none. Set `updated` to today in the quoting the file already uses.
   - Read `/Users/esther/prog/missioncontrol/tracking/portfolio/tasks/index.json` fresh and give the folder's entry the same `subtasks` list and `updated` date. Edit only that entry, by an exact text edit, so the file keeps its encoding and indent.
   - Ensure `/Users/esther/prog/missioncontrol/tracking/portfolio/history.jsonl` ends with a newline, then append `{"type": "node_moved", "node": "{repo}:T0NN", "from_parent": null, "to_parent": "portfolio:T0NN", "position": <index in the new list>, "date": "YYYY-MM-DD", "timestamp": "YYYY-MM-DDTHH:MM:SS"}`.
   - Put `"placed_in": "portfolio:T0NN"` on the task's `task_created` line in this repo's history (the parent task's `{repo}:T0NN` for a placement under a task).
4. **When no folder fits with confidence, leave the task unplaced.** Do not guess, and do not create a folder. If a folder seems to be missing, name it in the summary as a suggestion.
5. **Record each placement for the report:** the task, the folder's path and key (for example `lytr:T046 → Lytr › Product (portfolio:T031)`), or one line per task left in the inbox with the reason.

### Step 4.2: Check the tracking writes

Run `python3 /Users/esther/prog/missioncontrol/scripts/rebuild-index.py {repo} --dry-run`, and `python3 /Users/esther/prog/missioncontrol/scripts/rebuild-index.py portfolio --dry-run` when Step 4.1 placed a task in a folder. Both should report "already in sync". If one does not and the difference is in an entry this wrap-up wrote, fix that entry so it matches its task file; otherwise mention the drift in the report and leave it.

### Step 4.5: Repo-specific wrap-up steps

If the repo's `CLAUDE.md` or `AGENTS.md` has a section `## Bij wrap-up` or `## At wrap-up`, carry out those steps now, before the commit. They hold work that only that repo needs at the end of a session, such as keeping a project index up to date. Repos without such a section skip this step.

### Step 5: Commit

If there are uncommitted changes in the current repo, stage and commit with a clear message. Commit tracking file changes in missioncontrol separately if needed.

### Step 6: Report

Show a brief summary of what was updated, starting with the logged time entry (minutes, session type, title). If the clock check was skipped, include that fact and the reason. List where each new task was placed (Step 4.1), and give one line for each task left in the Finder inbox. Name each existing task that was updated instead of duplicated, and each possible duplicate that was created anyway (Step 3.5).

Then report what the wrap-up did on its own, so Esther can check it without asking:

- **Loose ends** (Step 3.2): one line per item, saying what it was and what happened to it (finished now, became task `<repo>:T0NN`, or left open with the reason). Say "No loose ends found" when the sweep found none.
- **Updated with today's findings** (Step 3.7): one line per task and prompt changed, with what changed.
- **Ready to start**: for every task that has a `starter_prompt` and was created or changed in this wrap-up, one or two lines saying what that conversation will do, which task it works on, the model and effort to start with, and what it waits on (or that it can start now). List them in the order to start them. Follow each with a fenced block holding the line to paste:

  ```
  Read <absolute path of the prompt> and continue from its next step. This conversation works on <repo>:T0NN: set it to in progress when you start and complete it at wrap-up. Act as an orchestrator, and use cheaper subagents for building when tasks are well defined.
  ```

  Leave out tasks whose `depends_on` names an unfinished task, but mention them in one line as waiting.

## Rules

- **Only this conversation's clock is in scope.** Sibling sessions' clock files in `.active-clocks/` are owned by their conversations.
- **Ask only about time, and in automatic mode not even that.** Session type, title and details are derived, not confirmed; the user can correct them afterwards or in the evening reconcile. An automatic wrap takes the clock's own suggestion and says so in the row.
- **Update instead of duplicating, without asking.** A new item that updates an existing task changes that task; when unsure, create the task and mention the possible duplicate.
- **No prompt and no leftover without a task.** Step 3.6 links each one to an existing task or a new one, without asking.
- **No stale prompt.** Step 3.7 brings every open prompt and task that today's findings touch up to date, and the report names each change.
- **Report what was done unasked.** Loose ends, updated tasks and prompts, and the paste lines all appear in the report, so Esther never has to ask for them.
- **Placement never asks.** Each new task is placed from its content and the session's context, or left in the Finder inbox when no folder fits with confidence. Folders are never created by the wrap-up.
- **Session IDs are optional for wrap-up.** A skipped clock check must be reported, but it does not block tracking updates, repo-specific steps, or commits.
