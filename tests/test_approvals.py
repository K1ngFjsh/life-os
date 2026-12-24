"""Approval digests must match the watch's own approval engine, which is written in JavaScript."""
import unittest

from app.modules.approvals.repo import GENESIS, RecordError, canonical, digest

EFFECT = {"verb": "pay", "target": '纸灯 "店"\n二行', "amount": 38.5, "currency": "XZD",
          "n": [1e21, 1e-7, 0.000001, -0.0, 100.0, 1.5e300], "é": None, "😀": True, "\uffee": False}


class ApprovalDigestTests(unittest.TestCase):
    def test_digests_match_values_computed_by_the_javascript_engine(self):
        self.assertIn('"n":[1e+21,1e-7,0.000001,0,100,1.5e+300]', canonical(EFFECT))
        self.assertEqual(digest(EFFECT), "9ed63d430f5a64f53cb664c7a6f84c38b1fdcd3939a2bfa9476910964dabfaea")
        record = {"id": "r1", "agent": "纸月", "effect": EFFECT, "digest": digest(EFFECT), "decision": "approved",
                  "by": "user", "at": 1766500000000, "heldMs": 2100, "prev": GENESIS}
        self.assertEqual(digest(record), "07ea39c56d720b234696a4903d2a717aaa70b21f49134a80a8ab23178bc5d275")

    def test_values_without_an_exact_shared_form_are_refused(self):
        for value in (2**53, float("nan"), float("inf"), "\ud800"):
            with self.assertRaises(RecordError):
                digest({"value": value})


if __name__ == "__main__":
    unittest.main()
