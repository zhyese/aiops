import json
import tempfile
import unittest
from pathlib import Path

from opseval import answer_labels, load_questions, read_predictions, score


class OpsEvalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        folder = self.root / "test"
        folder.mkdir()
        (folder / "demo.json").write_text(json.dumps([
            {"id": "one", "question": "Pick one", "choices": ["x", "y"], "answer": "B"},
            {"id": "two", "question": "Pick two\nA. x\nB. y\nC. z", "answer": " A,C,\n"},
            {"id": "three", "question": "Pick one", "A": "x", "B": "y", "answer": "A"},
            {"id": "open", "question": "Explain the incident", "answer": "A"},
            {"id": "bad", "question": "Pick one", "choices": ["x", "y"], "answer": "D"},
        ]), encoding="utf-8")

    def test_formats_and_exclusion(self):
        questions, skipped = load_questions(self.root, "test")
        self.assertEqual(len(questions), 3)
        self.assertEqual(skipped, {"no_parseable_options": 1, "invalid_reference": 1})
        prompt, reference = questions["test/demo/two"]
        self.assertEqual(prompt["choices"], {"A": "x", "B": "y", "C": "z"})
        self.assertNotIn("answer", prompt)
        self.assertEqual(reference, {"A", "C"})

    def test_exact_sets_and_denominators(self):
        questions, _ = load_questions(self.root, "test")
        result = score(questions, {"test/demo/two": "Ｃ、Ａ", "test/demo/one": "C"})
        self.assertEqual(result["overall"], dict(total=3, correct=1, incorrect=0,
                                               missing=1, invalid=1, accuracy=1/3))
        result = score(questions, {"test/demo/two": "A"})
        self.assertEqual(result["by_domain"]["demo"]["incorrect"], 1)
        self.assertIsNone(answer_labels("Answer: A"))
        self.assertIsNone(answer_labels("A,A"))

    def test_prediction_ids_must_be_unique_and_known(self):
        questions, _ = load_questions(self.root, "test")
        path = self.root / "predictions.jsonl"
        for ids, error in [(("ghost",), "unknown ID"), (("test/demo/one",)*2, "duplicate ID")]:
            path.write_text("\n".join(json.dumps({"id": i, "answer": "B"}) for i in ids), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, error):
                read_predictions(path, questions)

    def test_no_data_errors(self):
        with self.assertRaisesRegex(ValueError, "no JSON files"):
            load_questions(self.root, "dev")


if __name__ == "__main__":
    unittest.main()
