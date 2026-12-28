#!/usr/bin/env python3
"""
prospects.py -- append-only record of prospects and what was found about them.

The record is one JSON object per line. Lines are never edited or removed: a
later finding replaces an earlier one, and the newest verdict is the current one.

Line types (`add` fills in `date` and finding `id` when they are missing, and
prints the ids it gave):

  company  {"type":"company","company":"acme","name":"Acme Rail","aliases":[],
            "country":"DE","sells":"night trains"}
  finding  {"type":"finding","company":"acme","kind":"signal","claim":"...",
            "source":"https://...","source_date":"2026-11-02",
            "check":"confirmed","replaces":"f0003"}
  verdict  {"type":"verdict","company":"acme","verdict":"approach",
            "reason":"...","first_question":"..."}
  alias    {"type":"alias","company":"acme","alias":"Acme Night Liner"}

To replace a finding from the same input, give that finding a temporary
"ref":"a" and write "replaces":"a" in the later one. The ref is not stored.

  kind     signal | fit | status | risk
  check    confirmed | unconfirmed | outdated | wrong
  verdict  approach | later | drop | known | client | partner

Usage:
  python3 prospects.py --db prospects.jsonl add < lines.json
  python3 prospects.py --db prospects.jsonl match "Acme Railways"
  python3 prospects.py --db prospects.jsonl list [--verdict approach]
  python3 prospects.py --db prospects.jsonl changes --since 2026-10-01 [--summary]
  python3 prospects.py --db prospects.jsonl stale --days 60
  python3 prospects.py --db prospects.jsonl check

`add` reads a JSON array, one object, or one object per line. It writes all of
the lines or, when any line is refused, none of them. Exit: 0 = fine,
1 = nothing matched, 2 = refused or damaged. Stdlib only.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys
import unicodedata

KINDS = {"signal", "fit", "status", "risk"}
CHECKS = {"confirmed", "unconfirmed", "outdated", "wrong"}
VERDICTS = {"approach", "later", "drop", "known", "client", "partner"}
FIELDS = {
    "company": ({"type", "company", "name", "date"}, {"aliases", "country", "sells"}),
    "finding": ({"type", "company", "id", "date", "kind", "claim", "check"},
                {"source", "source_date", "replaces"}),
    "verdict": ({"type", "company", "date", "verdict", "reason"}, {"first_question"}),
    "alias": ({"type", "company", "date", "alias"}, set()),
}
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*\Z")
SOURCE_DATE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?\Z")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w+")
# An international number, or a national one of nine to eleven digits.
PHONE = re.compile(r"(?<![\w.,])(?:\+|00)[1-9](?:[\s().-]{0,3}\d){7,13}(?!\d)"
                   r"|(?<![\w.,-])\(?0[1-9](?:[\s().-]{0,2}\d){7,9}(?!\d)")
SIMILAR = 0.76


def is_day(value):
    try:
        return (isinstance(value, str) and len(value) == 10
                and bool(datetime.date.fromisoformat(value)))
    except ValueError:
        return False


def normal(name):
    text = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in text if c.isalnum())


def names_of(company):
    return [company["name"], *company.get("aliases", [])]


def similar(name, companies):
    """(score, company, its matching name) for known names like `name`, best first."""
    want, found = normal(name), []
    for company in companies.values():
        best = (0.0, "")
        for known in names_of(company):
            other = normal(known)
            ratio = difflib.SequenceMatcher(None, want, other).ratio()
            if min(len(want), len(other)) >= 4 and (want in other or other in want):
                ratio = max(ratio, 0.9)
            best = max(best, (ratio, known))
        if best[0] >= SIMILAR:
            found.append((best[0], company, best[1]))
    return sorted(found, key=lambda row: -row[0])


def problems(line, companies, findings):
    """Everything wrong with one line, given the lines before it."""
    if not isinstance(line, dict) or line.get("type") not in FIELDS:
        return ["type must be company, finding, verdict or alias"]
    required, optional = FIELDS[line["type"]]
    out = [f"missing {key}" for key in sorted(required - line.keys())]
    out += [f"unknown field {key}" for key in sorted(line.keys() - required - optional)]
    for key, value in line.items():
        if key == "aliases":
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                out.append("aliases must be a list of names")
        elif not isinstance(value, str) or not value.strip():
            out.append(f"{key} must be text")
    if out:
        return out
    if not is_day(line["date"]):
        out.append("date must be YYYY-MM-DD")
    for key, value in line.items():
        if key == "source":
            continue
        text = " ".join(value) if isinstance(value, list) else value
        if EMAIL.search(text) or PHONE.search(text):
            out.append(f"{key} holds contact details, which do not belong here")
    if line["type"] == "company":
        if not SLUG.match(line["company"]):
            out.append("company must be a short key such as acme-rail")
        if line["company"] in companies:
            out.append(f"company {line['company']} exists already")
        return out
    if line["company"] not in companies:
        out.append(f"company {line['company']} is not in the record")
    if line["type"] == "alias":
        return out
    if line["type"] == "verdict":
        if line["verdict"] not in VERDICTS:
            out.append(f"verdict must be one of {', '.join(sorted(VERDICTS))}")
        return out
    if line["kind"] not in KINDS:
        out.append(f"kind must be one of {', '.join(sorted(KINDS))}")
    if line["check"] not in CHECKS:
        out.append(f"check must be one of {', '.join(sorted(CHECKS))}")
    if line["check"] == "confirmed" and "source" not in line:
        out.append("a confirmed finding needs a source")
    if "source" in line and not re.match(r"https?://\S+\Z", line["source"]):
        out.append("source must be a web address")
    if "source_date" in line and not SOURCE_DATE.match(line["source_date"]):
        out.append("source_date must be YYYY, YYYY-MM or YYYY-MM-DD")
    if line["id"] in findings:
        out.append(f"finding {line['id']} exists already")
    old = line.get("replaces")
    if old and findings.get(old, {}).get("company") != line["company"]:
        out.append(f"replaces {old}, which is not a finding about this company")
    return out


def fold(lines, companies, findings, errors, label):
    for number, line in enumerate(lines, 1):
        found = problems(line, companies, findings)
        if found:
            errors.append(f"{label} {number}: {'; '.join(found)}")
        elif line["type"] == "company":
            companies[line["company"]] = {**line, "aliases": list(line.get("aliases", []))}
        elif line["type"] == "finding":
            findings[line["id"]] = line
        elif line["type"] == "alias":
            companies[line["company"]]["aliases"].append(line["alias"])
        else:
            companies[line["company"]].setdefault("verdicts", []).append(line)


def load(path):
    lines = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            for number, text in enumerate(handle, 1):
                if not text.strip():
                    continue
                try:
                    lines.append(json.loads(text))
                except ValueError:
                    raise SystemExit(refuse([f"line {number}: not valid JSON"]))
    companies, findings, errors = {}, {}, []
    fold(lines, companies, findings, errors, "record")
    if errors:
        raise SystemExit(refuse(errors))
    return companies, findings


def refuse(errors):
    print("REFUSED, nothing was written:", file=sys.stderr)
    for error in errors:
        print(f"  {error}", file=sys.stderr)
    return 2


def read_input(text):
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else [data]
    except ValueError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


def add(path, today):
    companies, findings = load(path)
    try:
        new = read_input(sys.stdin.read())
    except ValueError as error:
        return refuse([f"input is not valid JSON: {error}"])
    if not new:
        return refuse(["the input holds no lines"])
    numbers = [int(i[1:]) for i in findings if re.match(r"f\d+\Z", i)]
    following, refs, warnings, errors = max(numbers, default=0) + 1, {}, [], []
    for number, line in enumerate(new, 1):
        if not isinstance(line, dict):
            continue
        line.setdefault("date", today)
        if line.get("type") != "finding":
            continue
        if "id" not in line:
            line["id"] = f"f{following:04d}"
            following += 1
        if isinstance(line.get("replaces"), str):
            line["replaces"] = refs.get(line["replaces"], line["replaces"])
        if "ref" in line:
            ref = line.pop("ref")
            if not isinstance(ref, str) or ref in refs:
                errors.append(f"input {number}: ref must be text that is used once")
            else:
                refs[ref] = line["id"]
    for number, line in enumerate(new, 1):
        before = dict(companies)
        one = []
        fold([line], companies, findings, one, "x")
        errors += [e.replace("x 1:", f"input {number}:", 1) for e in one]
        if not one and line["type"] in ("company", "alias"):
            for name in names_of(line) if line["type"] == "company" else [line["alias"]]:
                warnings += [f"{name} resembles {known} ({c['company']}, {score:.2f})"
                             for score, c, known in similar(name, before) if c["company"] != line["company"]]
    if errors:
        return refuse(errors)
    text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in new)
    if os.path.exists(path) and os.path.getsize(path):
        with open(path, "rb") as handle:
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                text = "\n" + text
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    print(f"Added {len(new)} lines to {path}.")
    for line in new:
        if line["type"] == "finding":
            print(f"  {line['id']} {line['company']}: {line['claim'][:70]}")
    for warning in dict.fromkeys(warnings):
        print(f"CHECK: {warning}. Is this the same company?")
    return 0


def current(company):
    # The newest date wins; among equal dates the last line does.
    verdicts = company.get("verdicts", [])
    return max(enumerate(verdicts), key=lambda p: (p[1]["date"], p[0]))[1] if verdicts else None


def standing(findings, key):
    replaced = {f["replaces"] for f in findings.values() if "replaces" in f}
    return [f for f in findings.values()
            if f["company"] == key and f["id"] not in replaced and f["check"] not in ("wrong", "outdated")]


def show(finding):
    source = finding.get("source", "no source")
    dated = f", {finding['source_date']}" if "source_date" in finding else ""
    return f"  {finding['id']} {finding['kind']} [{finding['check']}] {finding['claim']} ({source}{dated})"


def totals(companies):
    counts = {}
    for company in companies.values():
        verdict = current(company)
        key = verdict["verdict"] if verdict else "no verdict yet"
        counts[key] = counts.get(key, 0) + 1
    return ", ".join(f"{count} {key}" for key, count in sorted(counts.items()))


def unsupported(companies, findings):
    """Companies whose verdict rests on no confirmed finding."""
    return [c["name"] for key, c in companies.items()
            if current(c) and current(c)["verdict"] not in ("known", "client")
            and not any(f["check"] == "confirmed" for f in standing(findings, key))]


def listing(companies, findings, wanted):
    shown = 0
    for key, company in companies.items():
        verdict = current(company)
        if wanted and (not verdict or verdict["verdict"] != wanted):
            continue
        shown += 1
        label = f"{verdict['verdict']}, {verdict['date']}" if verdict else "no verdict yet"
        print(f"{company['name']} ({key}): {label}")
        if verdict:
            print(f"  {verdict['reason']}")
            if "first_question" in verdict:
                print(f"  First question: {verdict['first_question']}")
        for finding in standing(findings, key):
            print(show(finding))
    print(f"Totals: {totals(companies)}.")
    return 0 if shown else 1


def changes(companies, findings, since, summary):
    shown = 0
    for key, company in companies.items():
        out = ["  new in the record"] if company["date"] >= since else []
        verdicts = company.get("verdicts", [])
        before = current({"verdicts": [v for v in verdicts if v["date"] < since]})
        now = current(company)
        if now and now["date"] >= since:
            old = before["verdict"] if before else None
            change = "still " if old == now["verdict"] else f"{old} -> " if old else ""
            out.append(f"  verdict: {change}{now['verdict']}. {now['reason']}")
        for finding in [] if summary else findings.values():
            if finding["company"] == key and finding["date"] >= since:
                out.append(show(finding))
                if "replaces" in finding:
                    out.append(f"    replaces: {findings[finding['replaces']]['claim']}")
        if out:
            shown += 1
            print(f"{company['name']} ({key})")
            print("\n".join(out))
    print(f"Totals now: {totals(companies)}.")
    return 0 if shown else 1


def stale(companies, findings, days, today):
    limit = (datetime.date.fromisoformat(today) - datetime.timedelta(days=days)).isoformat()
    shown = 0
    for key, company in companies.items():
        verdict = current(company)
        if verdict and verdict["verdict"] in ("drop", "client"):
            continue
        dates = [f["date"] for f in findings.values() if f["company"] == key]
        dates += [v["date"] for v in company.get("verdicts", [])]
        last = max(dates, default=company["date"])
        if last < limit:
            shown += 1
            print(f"{company['name']} ({key}): last checked {last}")
    return 0 if shown else 1


def main():
    parser = argparse.ArgumentParser(description="Append-only record of prospects.")
    parser.add_argument("--db", required=True, help="Path to prospects.jsonl.")
    parser.add_argument("--today", default=datetime.date.today().isoformat(), help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add", help="Add lines from standard input.")
    commands.add_parser("check", help="Check the whole record.")
    commands.add_parser("match", help="Find known companies with a similar name.").add_argument("name")
    commands.add_parser("list", help="Show the current state.").add_argument("--verdict", choices=sorted(VERDICTS))
    change = commands.add_parser("changes", help="Show what changed.")
    change.add_argument("--since", required=True)
    change.add_argument("--summary", action="store_true", help="Leave out the findings.")
    commands.add_parser("stale", help="Show what needs a recheck.").add_argument("--days", type=int, default=60)
    args = parser.parse_args()
    if args.command == "add":
        return add(args.db, args.today)
    if not os.path.exists(args.db):
        print(f"There is no record at {args.db}.", file=sys.stderr)
        return 2
    companies, findings = load(args.db)
    if args.command == "check":
        print(f"The record is sound: {len(companies)} companies, {len(findings)} findings.")
        print(f"Totals: {totals(companies)}.")
        bare = unsupported(companies, findings)
        if bare:
            print(f"Verdict without a confirmed finding ({len(bare)}): {', '.join(bare)}.")
        return 0
    if args.command == "match":
        found = similar(args.name, companies)
        for score, company, known in found:
            verdict = current(company)
            print(f"{known} ({company['company']}, {score:.2f}): {verdict['verdict'] if verdict else 'no verdict yet'}")
        return 0 if found else 1
    if args.command == "list":
        return listing(companies, findings, args.verdict)
    if args.command == "changes":
        if not is_day(args.since):
            parser.error("--since must be YYYY-MM-DD")
        return changes(companies, findings, args.since, args.summary)
    return stale(companies, findings, args.days, args.today)


if __name__ == "__main__":
    raise SystemExit(main())
