import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app/src/main/assets"))
import account_status as a

class AccountStatusTests(unittest.TestCase):
    def setUp(self):a._CACHE=None
    def test_confirm_only_real_usage(self):
        good={"status":"SUCCESS","num_turns":0,"command":{"data":{"groups":[{"buckets":[{"remaining_fraction":0.5}]}]}}}
        self.assertEqual(a.classify_usage(0,json.dumps(good),"")["state"],"connected")
        self.assertEqual(a.classify_usage(1,json.dumps(good),"")["state"],"check")
        self.assertEqual(a.classify_usage(0,'{"status":"SUCCESS","response":"OK"}',"")["state"],"check")
        self.assertEqual(a.classify_usage(0,"1.5.22","")["state"],"check")
        self.assertEqual(a.classify_usage(0,'{"status":"SUCCESS","command":{"data":{"groups":[]}}}',"")["state"],"check")
    def test_unavailable_or_unauthenticated_never_connects(self):
        for err in ("authentication required","eligibility check failed","keyring locked","could not resolve host","403 Forbidden","429 rate limit"):
            r=a.classify_usage(1,"",err+" fixture-private-value")
            self.assertEqual(r["state"],"check")
            self.assertNotIn("fixture-private-value",r["detail"])
    def test_cache_keeps_verified_status(self):
        self.assertEqual(a.cached_status("1.5.22")["state"],"installed")
        a.remember_status({"state":"connected","detail":"confirmed"})
        self.assertEqual(a.cached_status("1.5.22")["state"],"connected")
        a.remember_status({"state":"check","detail":"expired"})
        self.assertEqual(a.cached_status("1.5.22")["state"],"check")
    def test_independent_process_verification(self):
        with tempfile.TemporaryDirectory() as d:
            fixture=Path(d)/"cli.py"
            fixture.write_text('import json; print(json.dumps({"status":"SUCCESS","command":{"data":{"groups":[{"buckets":[]}]}}}))')
            result=a.verify_agy(command=[sys.executable,str(fixture)],cwd=d)
            self.assertEqual(result["state"],"connected")
            self.assertEqual(a.cached_status("1.5.22")["state"],"connected")

if __name__=="__main__":unittest.main()
