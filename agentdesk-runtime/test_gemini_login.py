import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ASSETS=Path(__file__).resolve().parents[1]/"app/src/main/assets"
sys.path.insert(0,str(ASSETS))
import gemini_login as g

AUTH_URL="https://accounts.google.com/o/oauth2/v2/auth?client_id=test&state=test&code_challenge=test&redirect_uri=https%3A%2F%2Fcodeassist.google.com%2Fauthcode"
FAKE=r'''
import json,os,pathlib,sys,time
mode=sys.argv[1]
url=sys.argv[2]
print(url,flush=True)
sys.stdout.write("\x1b[32mEnter the author");sys.stdout.flush()
time.sleep(.1)
sys.stdout.write("ization code: \x1b[0m");sys.stdout.flush()
code=input()
if code!="fixture-code":sys.exit(4)
# Simulate the official CLI echoing sensitive input in its terminal.
print("echo "+code,flush=True)
if mode=="success":
    home=pathlib.Path(os.environ["HOME"])/".gemini"
    (home/"oauth_creds.json").write_text(json.dumps({"refresh_token":"fixture-private-token"}))
    print("Authentication succeeded",flush=True)
else:
    print("Failed to authenticate with authorization code: invalid_grant",flush=True)
'''
class GeminiCodeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.home=self.root/"home"
        self.work=self.root/"work"
        self.fake=self.root/"cli.py"
        self.fake.write_text(FAKE)
        g.STOP=False
    def tearDown(self):self.temp.cleanup()
    def run_fixture(self,mode,code=b"fixture-code\n",old=False):
        if old:
            g.configure_google(self.home)
            (self.home/".gemini/oauth_creds.json").write_text(json.dumps({"refresh_token":"old-fixture-token"}))
        rd,wr=os.pipe()
        try:
            os.write(wr,code);os.close(wr);wr=-1
            events=[]
            rc=g.run_login([sys.executable,str(self.fake),mode,AUTH_URL],self.home,self.work,rd,6,events.append)
            self.assertNotIn("fixture-code","\n".join(events))
            self.assertNotIn("fixture-private-token","\n".join(events))
            self.assertNotIn("old-fixture-token","\n".join(events))
            return rc,events
        finally:
            os.close(rd)
            if wr>=0:os.close(wr)
    def test_code_round_trip_private_pty(self):
        rc,events=self.run_fixture("success")
        self.assertEqual(rc,0,events)
        self.assertLess(events.index("AGENTDESK_CODE_REQUIRED"),events.index("AGENTDESK_CODE_SENT"))
        self.assertLess(events.index("AGENTDESK_CODE_SENT"),events.index("AGENTDESK_AUTH_OK"))
    def test_rejected_code_not_authenticated(self):
        rc,events=self.run_fixture("error",old=True)
        self.assertNotEqual(rc,0)
        self.assertNotIn("AGENTDESK_AUTH_OK",events)
    def test_reject_commands_as_codes(self):
        rc,events=self.run_fixture("success",b"command; echo invalid\n")
        self.assertNotEqual(rc,0)
        self.assertNotIn("AGENTDESK_CODE_SENT",events)
    def test_official_redirect_only(self):
        self.assertTrue(g.official_url(AUTH_URL))
        self.assertFalse(g.official_url(AUTH_URL.replace("accounts.google.com","accounts.google.com.evil.invalid")))
        self.assertFalse(g.official_url(AUTH_URL.replace("codeassist.google.com","example.invalid")))
        self.assertFalse(g.official_url(AUTH_URL.replace("&state=test","")))
    def test_preserve_unrelated_settings(self):
        p=self.home/".gemini/settings.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"ui":{"theme":"custom"},"security":{"auth":{"selectedType":"other"},"other":True}}))
        g.configure_google(self.home)
        obj=json.loads(p.read_text())
        self.assertEqual(obj["ui"]["theme"],"custom")
        self.assertTrue(obj["security"]["other"])
        self.assertEqual(obj["security"]["auth"]["selectedType"],"oauth-personal")

if __name__=="__main__":unittest.main()
