import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from opseval_run import endpoint, prompt, read_questions, request_answer


class LocalRunnerTest(unittest.TestCase):
    def test_endpoint_accepts_loopback_only(self):
        self.assertEqual(endpoint("http://127.0.0.1:8080/v1"), ("127.0.0.1", 8080))
        for url in ("https://api.example.org/v1", "http://192.168.0.2:8080/v1",
                    "http://127.0.0.1:8080/v1?x=1", "http://127.0.0.1:8080/else"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                endpoint(url)

    def test_reference_bearing_input_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "questions.jsonl"
            path.write_text(json.dumps({"id": "x", "question": "Why?", "reference": "private"}))
            with self.assertRaisesRegex(ValueError, "answer-free"):
                read_questions(path, "open")

    def test_prompt_does_not_repeat_inline_choices(self):
        row = {"question": "Choose\nA. One\nB. Two", "choices": {"A": "One", "B": "Two"}}
        self.assertEqual(prompt(row, "mc")[-1]["content"], row["question"])
        row["question"] = "Choose"
        self.assertIn("B. Two", prompt(row, "mc")[-1]["content"])

    def test_local_transport_and_no_redirect(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                if seen[-1][1]["model"] == "redirect":
                    self.send_response(307)
                    self.send_header("Location", "http://127.0.0.1:1/v1/chat/completions")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":" A,C "},"finish_reason":"stop"}]}')

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                self.assertEqual(request_answer(server.server_address, "model", [], 24, 3), ("A,C", "stop"))
                self.assertEqual(seen[0][0], "/v1/chat/completions")
                self.assertEqual(seen[0][1]["temperature"], 0)
                with self.assertRaisesRegex(ValueError, "HTTP 307"):
                    request_answer(server.server_address, "redirect", [], 24, 3)
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
