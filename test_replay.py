import json
import unittest
from unittest.mock import patch

from replay import ADAPTERS, HERE, summarize


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.doc, self.dy = json.loads((HERE / "replay.json").read_bytes())

    def test_public_pairs(self):
        results = summarize(self.doc)["results"]
        self.assertEqual([(r["n"], r["b_wins"], r["b_losses"], r["ties"])
                          for r in results.values()], [(114, 5, 16, 93), (114, 3, 12, 99), (114, 3, 9, 102)])

    def test_recall_denominator(self):
        result = next(iter(summarize(self.dy)["results"].values()))
        self.assertEqual((result["n"], result["not_applicable"], result["b_minus_a_pp"]), (8, 7, 18.75))

    def test_wrong_model_mapping(self):
        self.doc["models"]["deepseek_v3_0324"][1] = "N7"
        with self.assertRaisesRegex(ValueError, "提交与配置不符"):
            summarize(self.doc)

    def test_wrong_digest(self):
        self.dy["hashes"]["run"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "文件版本不符"):
            summarize(self.dy)

    def test_unmatched_data(self):
        cases = [
            [("m", ({"t": 1}, {"t": None})), ("n", ({"t": 1}, {"t": 0}))],
            [("m", ({"t": 1}, {"t": 0})), ("n", ({"u": 0}, {"u": 1}))],
            [("m", ({"t": 1}, {"u": 0})), ("n", ({"t": 1}, {"t": 0}))],
        ]
        spec = self.doc | dict(adapter="mock", tasks=1, eligible=1, models={"m": [], "n": []})
        for case in cases:
            with self.subTest(case=case), patch.dict(ADAPTERS, mock=lambda _: case):
                with self.assertRaises(ValueError):
                    summarize(spec)


if __name__ == "__main__":
    unittest.main()
