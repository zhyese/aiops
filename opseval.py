"""Offline multiple-choice evaluation for the public OpsEval snapshot."""
import argparse
import json
import re
import string
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

LABELS = string.ascii_uppercase
INLINE = re.compile(r"(?m)^[ \t]*([A-Z])[.．、:：)）][ \t]*\S")
LABEL_FORMAT = re.compile(r"[A-Z]+(?:[\s,;、]+[A-Z]+)*")


def answer_labels(value):
    if not isinstance(value, str):
        return None
    token = unicodedata.normalize("NFKC", value).upper().strip()
    if not LABEL_FORMAT.fullmatch(token):
        return None
    letters = re.findall("[A-Z]", token)
    if len(letters) != len(set(letters)):
        return None
    return frozenset(letters)


def question_choices(row, question):
    choices = row.get("choices")
    if isinstance(choices, list) and 2 <= len(choices) <= len(LABELS):
        if all(isinstance(choice, str) and choice.strip() for choice in choices):
            return dict(zip(LABELS, choices))
    explicit = {letter: row[letter] for letter in LABELS if letter in row}
    if len(explicit) >= 2 and list(explicit) == list(LABELS[:len(explicit)]):
        if all(isinstance(choice, str) and choice.strip() for choice in explicit.values()):
            return explicit
    matches = list(INLINE.finditer(question))
    labels = [m.group(1) for m in matches]
    if len(labels) >= 2 and labels == list(LABELS[:len(labels)]):
        # Preserve the original stem (including inline options) separately.
        return {
            m.group(1): question[m.start():matches[i + 1].start() if i + 1 < len(matches) else len(question)]
            .lstrip()[2:].strip()
            for i, m in enumerate(matches)
        }
    return {}


def load_questions(data_dir, split):
    directory = data_dir / split
    files = sorted(directory.glob("*.json"))
    if not files:
        raise ValueError(f"no JSON files found in {directory}")
    questions = {}
    skipped = Counter()
    for path in files:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError(f"{path}: expected a JSON array")
        for row in rows:
            if not isinstance(row, dict):
                skipped["malformed_row"] += 1
                continue
            question, source_id = row.get("question"), row.get("id")
            if not isinstance(question, str) or not question.strip() or not isinstance(source_id, str) or not source_id.strip():
                skipped["missing_question_or_id"] += 1
                continue
            choices = question_choices(row, question)
            if not choices:
                skipped["no_parseable_options"] += 1
                continue
            reference = row.get("answer")
            if isinstance(reference, str):
                # Some published labels have a trailing comma and whitespace.
                reference = reference.strip().rstrip(",，").strip()
            key = answer_labels(reference)
            if not key or not key.issubset(choices):
                skipped["invalid_reference"] += 1
                continue
            uid = f"{split}/{path.stem}/{source_id}"
            if uid in questions:
                raise ValueError(f"duplicate question ID: {uid}")
            questions[uid] = (
                {"id": uid, "domain": path.stem, "question": question, "choices": choices}, key
            )
    if not questions:
        raise ValueError(f"no scoreable multiple-choice questions in {directory}")
    return questions, skipped


def read_predictions(path, questions):
    predictions = {}
    with path.open(encoding="utf-8-sig") as handle:
        for i, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"predictions line {i}: {error}") from error
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                raise ValueError(f"predictions line {i}: expected an object with a string id")
            uid = row["id"]
            if uid not in questions:
                raise ValueError(f"predictions line {i}: unknown ID {uid!r}")
            if uid in predictions:
                raise ValueError(f"predictions line {i}: duplicate ID {uid!r}")
            predictions[uid] = row.get("answer")
    return predictions


def summary(counts):
    total = sum(counts.values())
    return {
        "total": total,
        **{k: counts[k] for k in ("correct", "incorrect", "missing", "invalid")},
        "accuracy": counts["correct"] / total if total else None,
    }


def score(questions, predictions):
    groups = defaultdict(Counter)
    total = Counter()
    for uid, (question, reference) in questions.items():
        if uid not in predictions:
            outcome = "missing"
        else:
            predicted = answer_labels(predictions[uid])
            if predicted is None or not predicted.issubset(question["choices"]):
                outcome = "invalid"
            else:
                outcome = "correct" if predicted == reference else "incorrect"
        groups[question["domain"]][outcome] += 1
        total[outcome] += 1
    return {"overall": summary(total), "by_domain": {domain: summary(c) for domain, c in sorted(groups.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for command in ("export", "score"):
        subparser = subcommands.add_parser(command)
        subparser.add_argument("--data-dir", required=True, type=Path, help="directory containing dev/ and test/")
        subparser.add_argument("--split", choices=("dev", "test"), default="test")
        if command == "score":
            subparser.add_argument("--predictions", required=True, type=Path)
    args = parser.parse_args()
    # UTF-8 is required by JSONL, including on Windows terminals.
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        questions, skipped = load_questions(args.data_dir, args.split)
        if args.command == "export":
            for question, _ in questions.values():
                print(json.dumps(question, ensure_ascii=False))
            print(f"{args.split}: {len(questions)} exported; skipped {dict(skipped)}", file=sys.stderr)
        else:
            predictions = read_predictions(args.predictions, questions)
            report = score(questions, predictions)
            report.update(split=args.split, skipped=dict(skipped))
            print(json.dumps(report, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    main()
