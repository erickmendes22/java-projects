import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("auth_bridge", Path(__file__).resolve().parents[1]/"app/src/main/assets/auth_bridge.py")
bridge=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

FAKE = r'''
import json, pathlib, os, sys
mode=sys.argv[1]
hello=json.loads(input())
assert hello["method"]=="initialize"
methods=[] if mode=="unsupported" else [{"id":"oauth-personal","name":"Log in with Google"}]
print(json.dumps({"jsonrpc":"2.0","id":hello["id"],"result":{"protocolVersion":1,"authMethods":methods}}),flush=True)
if mode in ("unsupported","probe"):
    sys.exit(0)
auth=json.loads(input())
assert auth["method"]=="authenticate" and auth["params"]["methodId"]=="oauth-personal"
print("https://accounts.google.com/o/oauth2/v2/auth?client_id=test&redirect_uri=http%3A%2F%2Flocalhost%3A8000",file=sys.stderr,flush=True)
if mode=="error":
    print(json.dumps({"jsonrpc":"2.0","id":auth["id"],"error":{"code":-32000,"message":"private-token-must-not-leak"}}),flush=True)
else:
    root=pathlib.Path(os.environ["GEMINI_CLI_HOME"])/".gemini"
    root.mkdir(parents=True,exist_ok=True)
    if mode=="success":
        (root/"oauth_creds.json").write_text(json.dumps({"refresh_token":"private-token-must-not-leak"}))
        (root/"settings.json").write_text(json.dumps({"security":{"auth":{"selectedType":"oauth-personal"}}}))
    print(json.dumps({"jsonrpc":"2.0","id":auth["id"],"result":{}}),flush=True)
try: input()
except EOFError: pass
'''

class AuthBridgeTests(unittest.TestCase):
    def call(self,mode,probe=False,timeout=4):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);fake=p/"fake.py";fake.write_text(FAKE)
            log=io.StringIO()
            bridge.STOP.clear()
            with contextlib.redirect_stdout(log):
                code=bridge.run_auth([sys.executable,str(fake),mode],timeout=timeout,home=p/"home",cwd=p/"work",probe=probe)
            return code,log.getvalue(),bridge.credential_present(p/"home")
    def test_success_requires_persisted_oauth(self):
        code,log,saved=self.call("success")
        self.assertEqual(code,0)
        self.assertTrue(saved)
        self.assertIn("AGENTDESK_AUTH_OK",log)
        self.assertNotIn("private-token-must-not-leak",log)
    def test_error_is_not_success(self):
        code,log,saved=self.call("error")
        self.assertNotEqual(code,0)
        self.assertFalse(saved)
        self.assertNotIn("AGENTDESK_AUTH_OK",log)
        self.assertNotIn("private-token-must-not-leak",log)
    def test_missing_credentials_is_not_success(self):
        code,log,saved=self.call("missing",timeout=1)
        self.assertNotEqual(code,0)
        self.assertFalse(saved)
        self.assertNotIn("AGENTDESK_AUTH_OK",log)
    def test_unsupported_auth_fails(self):
        code,log,saved=self.call("unsupported")
        self.assertNotEqual(code,0)
        self.assertFalse(saved)
    def test_probe_does_not_authenticate(self):
        code,log,saved=self.call("probe",probe=True)
        self.assertEqual(code,0)
        self.assertIn("ACP_INIT_OK",log)
        self.assertFalse(saved)

if __name__=="__main__":unittest.main()
