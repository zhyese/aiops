"""Generate OpsEval predictions using a local OpenAI-compatible server."""
import argparse
import http.client
import ipaddress
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
OPTION_MARKER = re.compile(r"(?:^|\s)([A-Z])[.．、:：)）](?=\s|\S)", re.MULTILINE)
PROMPT_VERSION = "local-answer-v1"

SYSTEM = {
    "mc": "Answer the IT operations question. Reply with only the option letters, comma-separated if more than one is correct. Do not add explanation or punctuation.",
    "open": "Answer the IT operations question in the question's language. State key facts and what supports them. If information is insufficient, say what you would need. Do not execute any commands.",
}


def endpoint(url):
    parts = urlsplit(url)
    if (parts.scheme != "http" or parts.username is not None or parts.password is not None
            or parts.query or parts.fragment or parts.path.rstrip("/") != "/v1"):
        raise ValueError("endpoint must look like http://127.0.0.1:8080/v1")
    try:
        host = ipaddress.ip_address(parts.hostname or "")
        port = parts.port
    except ValueError as error:
        raise ValueError("endpoint must use a numeric loopback address and a valid port") from error
    if not host.is_loopback or not port:
        raise ValueError("endpoint must use a numeric loopback address and an explicit port")
    return str(host), port


def read_questions(path, mode):
    rows = []
    known_ids = set()
    with path.open(encoding="utf-8-sig") as handle:
        for n, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"questions line {n}: {error}") from error
            if not isinstance(row, dict):
                raise ValueError(f"questions line {n}: expected a JSON object")
            allowed = {"id", "domain", "question"} | ({"choices"} if mode == "mc" else set())
            if row.keys() - allowed:
                raise ValueError(f"questions line {n}: expected answer-free export, not a judge packet")
            uid, question = row.get("id"), row.get("question")
            if not all(isinstance(x, str) and x.strip() for x in (uid, question)):
                raise ValueError(f"questions line {n}: id and question must be nonempty text")
            if uid in known_ids:
                raise ValueError(f"questions line {n}: duplicate ID")
            if mode == "mc":
                options = row.get("choices")
                if not isinstance(options, dict) or len(options) < 2 or any(
                    re.fullmatch(r"[A-Z]", key) is None or not isinstance(value, str) or not value.strip()
                    for key, value in options.items()
                ):
                    raise ValueError(f"questions line {n}: invalid choices")
            known_ids.add(uid)
            rows.append(row)
    if not rows:
        raise ValueError("no questions to run")
    return rows


def prompt(row, mode):
    question = row["question"]
    if mode == "mc":
        options = row["choices"]
        if OPTION_MARKER.findall(question) != list(options):
            question += "\n\nOptions:\n" + "\n".join(f"{key}. {value}" for key, value in options.items())
    return [{"role": "system", "content": SYSTEM[mode]}, {"role": "user", "content": question}]


def request_answer(address, model, messages, max_tokens, timeout):
    body = {
        "model": model, "messages": messages,
        "temperature": 0, "max_tokens": max_tokens, "stream": False,
    }
    # A direct HTTP connection neither uses proxy settings nor follows redirects.
    conn = http.client.HTTPConnection(*address, timeout=timeout)
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(body).encode("utf-8"),
                     {"Content-Type": "application/json", "Accept": "application/json"})
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError(f"local model server returned HTTP {response.status}")
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("local model response exceeds the size limit")
        try:
            result = json.loads(raw)
            choice = result["choices"][0]
            answer = choice["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ValueError("unexpected chat completion response") from error
        if not isinstance(answer, str):
            raise ValueError("chat completion content must be text")
        return answer.strip(), choice.get("finish_reason")
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", required=True, type=Path)
    parser.add_argument("--mode", choices=("mc", "open"), required=True)
    parser.add_argument("--model", required=True, help="model ID configured on the local server")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--max-tokens", type=int, help="defaults: 24 for MC, 256 for open answers")
    parser.add_argument("--timeout", type=int, default=90, help="seconds per request")
    args = parser.parse_args()
    max_tokens = args.max_tokens if args.max_tokens is not None else (24 if args.mode == "mc" else 256)
    if max_tokens < 1 or args.timeout < 1 or not args.model.strip():
        parser.error("model ID, timeout and max tokens must be nonempty/positive")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        address = endpoint(args.endpoint)
        rows = read_questions(args.questions, args.mode)
        predictions = []
        truncated = 0
        times = []
        for index, row in enumerate(rows, 1):
            start = time.monotonic()
            try:
                answer, finish = request_answer(address, args.model, prompt(row, args.mode), max_tokens, args.timeout)
            except (OSError, ValueError, http.client.HTTPException) as error:
                raise ValueError(f"question {index}/{len(rows)}: {error}") from error
            times.append(time.monotonic() - start)
            if args.mode == "open" and not answer:
                raise ValueError(f"question {index}/{len(rows)}: model returned no open answer")
            truncated += finish == "length"
            predictions.append({"id": row["id"], "answer": answer})
    except (OSError, ValueError) as error:
        parser.exit(2, f"error: {error}\n")
    for row in predictions:
        print(json.dumps(row, ensure_ascii=False))
    print(json.dumps({
        "model": args.model, "mode": args.mode, "prompt_version": PROMPT_VERSION,
        "temperature": 0, "max_tokens": max_tokens, "predictions": len(predictions),
        "length_limited": truncated, "mean_seconds": round(sum(times) / len(times), 3),
    }, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
