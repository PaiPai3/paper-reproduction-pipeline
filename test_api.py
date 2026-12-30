import os
import unittest
from unittest.mock import patch

from repro.api import Chat, endpoint, parse_reply
from repro.report import analyze
from repro.store import key


class ApiTest(unittest.TestCase):
    def test_credentials_stay_out_of_urls(self):
        for base in ("http://bad/v1", "https://user:pass@bad/v1", "https://host/v1?q=x"):
            with patch.dict(os.environ, REPRO_API_BASE=base), self.assertRaises(ValueError):
                endpoint()

    def test_inference(self):
        ok = dict(model="m", choices=[dict(message=dict(content="code"), finish_reason="stop")],
                  usage=dict(prompt_tokens=4, completion_tokens=1))
        url = "https://example.org/v1"
        with patch.dict(os.environ, REPRO_API_BASE=url), patch("repro.api.request", return_value=ok) as send:
            engine = Chat("alias", dict(name="m", endpoint_digest=key(url)))
            result, = engine.generate([[dict(role="user", content="hi")]], 10)
            self.assertEqual(result["response"], "code")
            self.assertEqual(send.call_args.args[1]["max_tokens"], 10)
        for bad in (dict(ok, model="other"), dict(ok, choices=[]), dict(ok, usage={}),
                    dict(ok, choices=[dict(message=dict(content=""), finish_reason="length")])):
            with self.assertRaises(ValueError):
                parse_reply(bad, "m")

    def test_coverage_distinct_from_change(self):
        spec = dict(models=["a", "b"], arms=["direct", "new"], repeats=1)
        rows = [dict(task=t, model=m, arm=a, repeat=0, score=int(t < n))
                for m,a,n in [("a","direct",1), ("a","new",2), ("b","direct",3), ("b","new",4)]
                for t in range(4)]
        report = analyze(spec, range(4), rows)
        self.assertEqual(report["coverage_pp"], 25)
        self.assertEqual(report["upgrade_pp"], 50)
        self.assertEqual(report["change_pp"], 0)
