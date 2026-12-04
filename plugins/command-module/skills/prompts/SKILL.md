---
name: prompts
description: 'Write the starter prompts for every next conversation this session leads to, link each to a task, and give per prompt a short description and a line to paste into a new conversation. Use when the user says "/prompts", "write the prompts", "write the next prompts", "give me the prompts and paste lines", "prompts for the next steps", or asks for several follow-up conversations at once. For a single handoff at a workflow transition, the handoff skill fits better.'
argument-hint: "[optional: focus, e.g. a workstream or task ref]"
---

# /prompts -- Starter prompts and paste lines for the next conversations

Write one starter prompt for each next conversation this session leads to, link each prompt to a task, and end with a short list: per prompt one or two lines on what that conversation does, followed by the line to paste. This replaces the request "write the prompts and per prompt give me a line or two with a link that I can copy and paste into a new conversation".

The handoff skill writes one prompt and shows it in full. This skill writes as many prompts as there are next conversations, shows none of them in full, and does not ask for confirmation.

## Phase 0 -- Find the next conversations

If `$ARGUMENTS` names a focus (a workstream, a task ref, a plan), limit the prompts to that focus.

Read the conversation and list the work that should continue in a new conversation: the next step of the task this session worked on, follow-ups and leftovers it named, and reviews, tests or decisions it planned but did not run. Split the work where separate conversations can run independently or need a different model or effort, and keep it together where one conversation would otherwise have to wait on another for most of its work. One conversation per prompt.

Then check the tracking data so no prompt duplicates one that exists. Resolve the repo with `python3 /Users/esther/prog/missioncontrol/scripts/attribution.py resolve --cwd "$PWD"` and read `/Users/esther/prog/missioncontrol/tracking/<repo>/tasks/index.json`. For each piece of work:

- When an open task already has a `starter_prompt` for this work, update that prompt with what this session found instead of writing a new one. Write a new file only when the next step is a different one, and move the task's `starter_prompt` to it.
- When an open task covers the work but has no prompt, write the prompt and link it to that task.
- Otherwise write the prompt and create a task for it.

When the conversation shows no work to continue, say so in one line and stop. Do not invent work to fill a prompt.

## Phase 1 -- Write each prompt

Read the handoff skill's `SKILL.md` (a sibling skill in this plugin) for its prompt template (Phase 1) and its rules for the file name, the target folder and the task link (Phase 2). Follow them for each prompt, with three differences:

- Skip its confirmation step and its closing; this skill's closing replaces them.
- Make every prompt self-contained: a fresh conversation reads only the prompt and the files it names. Use only file paths that appear in the conversation or that were checked on disk.
- Set `depends_on` on each task to the unfinished tasks it must wait for, including the tasks of the other prompts written in this run when one has to finish before another can start.

Write prompts in the repo the work belongs to, which may differ from the current one.

## Phase 2 -- Check

Before the closing, check that each prompt file exists at the path that will be shown, and that each linked task's frontmatter and index entry carry the same `starter_prompt`. When tracking could not be written for a prompt, say so in that prompt's lines.

## Closing

Print a numbered list in the order to start the conversations. For each prompt:

```
N. <Title of the prompt>: <one or two sentences on what the conversation does and what it delivers>.
   Task <repo>:T0NN (<new | existing | prompt updated>), start with <model> at <effort> effort<, in <folder> when not the repo root>. <Can start now | Waits for <repo>:T0NN (<what>) | Can run in parallel with N>.
```

Follow each entry with a fenced block holding only the line to paste, so it can be copied in one go:

```
Read <absolute path of the prompt> and continue from its next step. This conversation works on <repo>:T0NN: set it to in progress when you start and complete it at wrap-up. Act as an orchestrator, and use cheaper subagents for building when tasks are well defined.
```

End with one line naming any work that was not given a prompt and why (for example because it waits on Esther's decision), or nothing when there is none.

## Rules

- **Never ask.** The prompts, the task links and the order are derived from the conversation and the tracking data. Esther corrects them afterwards if needed.
- **One current prompt per task.** Update a prompt in place, or move the task to the new file; never leave two prompts for one task.
- **Absolute paths in the paste lines,** so they work from any folder.
- **Measured apart from inferred.** Follow the handoff skill's rule: an inference sits under "Inferred, not yet checked", never sets a task's title or done-when, and is checked before the prompt is written when that takes about ten minutes.
