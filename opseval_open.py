"""Prepare and aggregate offline OpsEval open-answer reviews."""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

from opseval import question_choices, read_predictions

DIMENSIONS = ("fluency", "accuracy", "evidence")
LABEL_LIKE = re.compile(r"[A-Ha-h]{1,8}(?:[\s,;、，/]+[A-Ha-h]{1,8})*[\s,;、，./]*")


def load_open(data_dir, split):
    # Start with a verified mixed-format domain, not every row missing choices.
    path = data_dir / split / "Log Analysis.json"
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected a JSON array")
    cases = {}
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        source_id, question, reference = (row.get(k) for k in ("id", "question", "answer"))
        if (not all(isinstance(v, str) and v.strip() for v in (source_id, question, reference))
                or question_choices(row, question)
                or LABEL_LIKE.fullmatch(reference.strip())):
            skipped += 1
            continue
        uid = f"{split}/{path.stem}/{source_id}"
        if uid in cases:
            raise ValueError(f"duplicate question ID: {uid}")
        cases[uid] = ({"id": uid, "domain": path.stem, "question": question}, reference)
    if not cases:
        raise ValueError(f"no eligible open-answer cases in {path}")
    return cases, skipped


def load_candidates(path, cases):
    candidates = read_predictions(path, cases)
    for uid, answer in candidates.items():
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"{uid}: candidate answer must be nonempty text")
    return candidates


def judge_packets(cases, candidates):
    for uid, (question, reference) in cases.items():
        if uid in candidates:
            yield {**question, "reference": reference, "candidate": candidates[uid]}


def load_ratings(path, candidates):
    ratings = {}
    with path.open(encoding="utf-8-sig") as handle:
        for i, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"ratings line {i}: {error}") from error
            uid = row.get("id") if isinstance(row, dict) else None
            if not isinstance(uid, str) or uid not in candidates:
                raise ValueError(f"ratings line {i}: no matching candidate ID")
            if uid in ratings:
                raise ValueError(f"ratings line {i}: duplicate ID {uid!r}")
            values = {key: row.get(key) for key in DIMENSIONS}
            if any(type(v) is not int or not 0 <= v <= 3 for v in values.values()):
                raise ValueError(f"ratings line {i}: each dimension must be an integer in [0, 3]")
            ratings[uid] = values
    return ratings


def aggregate(cases, candidates, ratings):
    by_domain = defaultdict(list)
    for uid, (case, _) in cases.items():
        by_domain[case["domain"]].append(uid)

    def summarize(ids):
        judged = [ratings[uid] for uid in ids if uid in ratings]
        submitted = sum(uid in candidates for uid in ids)
        means = {key: mean(row[key] for row in judged) if judged else None for key in DIMENSIONS}
        return {
            "eligible": len(ids),
            "submitted": submitted,
            "judged": len(judged),
            "missing_candidate": len(ids) - submitted,
            "missing_rating": submitted - len(judged),
            "coverage": len(judged) / len(ids),
            "mean": means,
            "mean_total_out_of_9": sum(means.values()) if judged else None,
        }

    return {
        "overall": summarize(list(cases)),
        "by_domain": {name: summarize(ids) for name, ids in sorted(by_domain.items())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("export", "prepare-judge", "score"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--data-dir", required=True, type=Path)
        sub.add_argument("--split", required=True, choices=("dev", "test"))
        if command != "export":
            sub.add_argument("--candidates", required=True, type=Path)
        if command == "score":
            sub.add_argument("--ratings", required=True, type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        cases, skipped = load_open(args.data_dir, args.split)
        if args.command == "export":
            for question, _ in cases.values():
                print(json.dumps(question, ensure_ascii=False))
            print(f"{args.split}: {len(cases)} exported; {skipped} excluded", file=sys.stderr)
        else:
            candidates = load_candidates(args.candidates, cases)
            if args.command == "prepare-judge":
                for packet in judge_packets(cases, candidates):
                    print(json.dumps(packet, ensure_ascii=False))
                print(f"{args.split}: {len(candidates)} judge packets, {len(cases) - len(candidates)} missing candidates",
                      file=sys.stderr)
            else:
                ratings = load_ratings(args.ratings, candidates)
                report = aggregate(cases, candidates, ratings)
                report.update(split=args.split, rubric="open-rubric-v1", excluded=skipped)
                print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    main()
