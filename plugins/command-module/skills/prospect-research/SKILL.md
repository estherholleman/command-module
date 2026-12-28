---
name: prospect-research
description: "Find organisations that could become clients for any business or product, check every claim against its source, and keep the list up to date. Works from a short brief per business: what is sold, who fits, which events signal a need, where to look and whom to leave out. Use when the user says 'find potential clients', 'find prospects', 'who could we sell this to', 'which companies might need X', 'update the prospects', 'is this prospect list still accurate', or wants a sourced shortlist to send to a sales partner. For what people say about their problems, use audience-research instead."
argument-hint: "[business or path to its brief] [find | refresh | import | shortlist]"
---

# Prospect Research

Find organisations that may need what a business sells, and say why now. The method in this skill is the same for every business. Everything specific to one business sits in its **brief**, so a new business needs a new brief and no change to the method.

| Input | Output |
|---|---|
| `docs/prospects/brief.md` in the business's own repo | `docs/prospects/prospects.jsonl` (the record), `docs/prospects/research/<date>/` (reports), and a dated shortlist when the user wants to share one |

Audience research records what people *say*. Prospect research records what organisations *do*: open a route, raise money, advertise a job.

## Core principles

1. **Try to disprove, then report.** A first search produces leads. In the trial run of this method, a check ten weeks later found that the top prospect had cancelled its launch and another had stopped trading. No organisation reaches the shortlist before a separate check has tried to prove its entry wrong.
2. **Every claim has a source and a date.** A search summary is a lead, never proof. A closed source makes a claim unconfirmed, not false.
3. **Known contacts come first.** Presenting an organisation as new when the business already spoke to it costs more trust than a missed prospect.
4. **The record only grows.** Never edit or delete a line. A correction is a new finding that replaces the old one, which keeps visible what changed.
5. **Organisations only.** Never store names, e-mail addresses or phone numbers of people.
6. **Public sources only.** Never bypass a login, paywall or bot block, create an account, submit a form, contact anyone or spend money. Repeat this rule in every subagent prompt.
7. **An empty result is a result.** Say when nothing changed or when no good prospect exists. Never pad the list.

## Support files

- `references/brief-template.md` -- the brief to fill in for a new business. Read it when no brief exists.
- `references/research-method.md` -- what to search for, how to check, which mistakes to expect, and the subagent prompts. Read it before any search.
- `scripts/prospects.py` -- writes and reads the record, refuses incomplete lines and contact details, and warns about similar names. Its opening comment documents the line types and commands.

## Step 1: Ground

1. **Find the brief.** Use the path the user gave, else `docs/prospects/brief.md` in the repo of the business. If the business has no brief, fill in the template from its strategy documents first, then ask the user only for what is missing, with the platform's blocking question tool (`AskUserQuestion` in Claude Code, `request_user_input` in Codex, `ask_user` in Gemini) or in chat. Show the brief before searching, because it steers everything.
2. **Check where results will land.** Prospects are commercially sensitive. If the repo is public, stop and ask for a private place.
3. **Collect known contacts.** Search the text of the places that the brief names for earlier talks. The `match` command only knows the record, so it does not replace this search. Add organisations that the business already spoke to with verdict `known` or `client`. One that said no is also `known`, with the refusal as the reason.
4. **Choose the mode.** Use `find` when the user wants new names, `refresh` when a record exists, `import` when research exists but no record, and `shortlist` when the user wants to share the result.

## Step 2: Find

Read `references/research-method.md`. Split the brief's sectors into lanes that do not overlap, at most three or four, and run one research subagent per lane in parallel, or one after another where parallel dispatch is not available. Give each the brief's path, its lane and the rules above. Each writes its full report to `docs/prospects/research/<date>/<lane>.md` and returns a summary.

Give each finder the names that are already in the record or known, so that it does not spend its search on them. Set a limit per lane, by default 40 searches and page fetches, and keep about a third of the total for the check.

Tell the user the number of lanes and the limit before starting. Research subagents use many tokens, so keep a small question to one lane or do it inline.

## Step 3: Check

1. **Match every name** against the record with the `match` command, and against the places that the brief names, including other spellings. A startup may have been written down under a misheard name.
2. **Give the leads to a different subagent** than the one that found them, with the instruction to disprove them. Use the check prompt in `references/research-method.md`. Its report is a file of its own, `<lane>-check.md`, so the first findings stay readable. Where the two differ, the check wins.
3. **Check what is about to be approached or kept for later.** A drop needs one confirmed reason from the finder and no separate check.
4. **Reopen the main sources.** For every organisation that is about to get verdict `approach`, open the pages behind its main claims again. Do not rely on a subagent's summary for a claim that the user will repeat to someone else.

## Step 4: Record

Pass the lines to the script as JSON. It writes all of them or none.

```bash
python3 scripts/prospects.py --db <repo>/docs/prospects/prospects.jsonl add < lines.json
```

Record the claims that carry the verdict, not every detail of the report. Give each organisation one verdict per run: `approach`, `later`, `drop`, `known`, `client` or `partner`. Leave competitors and suppliers in the report. State the reason in one sentence that a colleague would understand, and give an `approach` a first question to ask. When the script warns about a similar name, find out whether it is the same organisation before continuing. Add a name that turns up later with an `alias` line.

To record a claim that proved wrong, add it as it was first found, with its original date and check `wrong` or `outdated`, and add the corrected fact with today's date, check `confirmed` and `replaces`.

Finish with the `check` command. It names every verdict that rests on no confirmed finding. Find the evidence, or tell the user that those verdicts are weak.

**Import** turns existing research into a first record without repeating the research. Include every organisation that the reports name, date each finding to the day it was made, and let the newest checked document decide where documents differ. A shortlist that the user approved overrules the reports.

## Step 5: Refresh

1. List what needs a recheck with `stale --days 60`. Add every organisation with verdict `approach`, whatever its age.
2. Check the existing claims before searching for new names, and search for news since the last check.
3. Record corrections with `replaces`, and a new verdict even when it stays the same, so that the date of the last check is visible.
4. Look for new names only in lanes where the brief's signals may have occurred since.
5. Report with `changes --since <date of the previous run>`, and add `--summary` when many organisations changed.

## Step 6: Report

Lead with what changed and what to do: new prospects worth approaching, prospects that got stronger or weaker, and prospects that dropped out. Name what could not be confirmed.

**For a shortlist that goes to someone else**, load the `writing-foundations` skill, write in the language and voice that the reader is used to, and save it as `docs/prospects/<date>-<name>.md`. Include per organisation why it fits, the sourced signal and the first question. Put organisations the reader already knows under a separate heading. Only include claims with check `confirmed`, or say in the text that a claim is uncertain. Open every link before handing over the document. Never send it.

End by asking whether anyone acted on the previous list. If nobody did, say so plainly: a fresher list does not solve that. Do not set up a recurring run unless the user asks for one.
