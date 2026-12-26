import json
import tempfile
import unittest
from pathlib import Path

from opseval_open import aggregate, judge_packets, load_candidates, load_open, load_ratings


class OpenEvalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "test").mkdir()
        path = self.root / "test" / "Log Analysis.json"
        path.write_text(json.dumps([
            {"id": "a", "question": "Why did alerts spike?", "answer": "The retry rate rose after a rollout."},
            {"id": "b", "question": "What supports the claim?", "answer": "Compare pre- and post-change counts."},
            {"id": "c", "question": "What else would you need?", "answer": "Request a longer time window."},
            {"id": "d", "question": "Pick one\nA. x\nB. y", "answer": "A"},
            {"id": "e", "question": "Options unavailable", "answer": "AC"},
        ]), encoding="utf-8")
        self.cases, self.excluded = load_open(self.root, "test")
        self.a, self.b, self.c = self.cases
        self.path = self.root / "records.jsonl"

    def write(self, *rows):
        self.path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    def test_filter_and_reference_separation(self):
        self.assertEqual(self.excluded, 2)
        self.assertNotIn("reference", self.cases[self.a][0])
        self.write({"id": self.a, "answer": "Compare time series."})
        candidates = load_candidates(self.path, self.cases)
        packet, = judge_packets(self.cases, candidates)
        self.assertEqual(packet["candidate"], candidates[self.a])
        self.assertEqual(packet["reference"], self.cases[self.a][1])

    def test_partial_coverage(self):
        candidates = {self.a: "First", self.b: "Second"}
        self.write({"id": self.a, "fluency": 3, "accuracy": 2, "evidence": 1})
        ratings = load_ratings(self.path, candidates)
        stats = aggregate(self.cases, candidates, ratings)["overall"]
        self.assertEqual(stats["mean_total_out_of_9"], 6)
        self.assertEqual(stats["judged"], 1)
        self.assertEqual(stats["coverage"], 1/3)
        self.assertEqual(stats["missing_rating"], 1)
        self.assertEqual(stats["missing_candidate"], 1)
        self.assertIsNone(aggregate(self.cases, candidates, {})["overall"]["mean_total_out_of_9"])

    def test_invalid_and_duplicate_ratings(self):
        candidates = {self.a: "First"}
        valid = {"id": self.a, "fluency": 3, "accuracy": 3, "evidence": 3}
        for rows, error in [
            ([{**valid, "fluency": True}], "integer"),
            ([{**valid, "accuracy": 4}], "integer"),
            ([{**valid, "id": self.b}], "no matching"),
            ([valid, valid], "duplicate"),
        ]:
            with self.subTest(error=error):
                self.write(*rows)
                with self.assertRaisesRegex(ValueError, error):
                    load_ratings(self.path, candidates)

    def test_empty_candidates_are_not_judged(self):
        self.write({"id": self.a, "answer": " "})
        with self.assertRaisesRegex(ValueError, "nonempty"):
            load_candidates(self.path, self.cases)


if __name__ == "__main__":
    unittest.main()
