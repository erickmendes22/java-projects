import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ASSETS=Path(__file__).resolve().parents[1]/"app/src/main/assets"
sys.path.insert(0,str(ASSETS))
import task_features as tf
import runner as r

FAKE_CODEX = r'''
import json
import sys
def receive():return json.loads(input())
def reply(req,result):print(json.dumps({"id":req["id"],"result":result}),flush=True)
hello=receive()
assert hello["method"]=="initialize"
reply(hello,{"userAgent":"fake-test"})
assert receive()["method"]=="initialized"
req=receive()
assert req["method"]=="model/list" and req["params"]["includeHidden"]==False
reply(req,{"data":[{"id":"internal1","model":"test-model","displayName":"Fixture","supportedReasoningEfforts":[{"reasoningEffort":"high"},{"reasoningEffort":"medium"}],"isDefault":True},{"id":"hidden","hidden":True}],"nextCursor":"page-2"})
req=receive()
assert req["params"]["cursor"]=="page-2"
reply(req,{"data":[{"id":"internal2","model":"test-fast","displayName":"Fast"}],"nextCursor":None})
try:input()
except EOFError:pass
'''

class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.aid="a"*32
        self.source=self.root/"imports"/self.aid
        self.source.mkdir(parents=True)
        (self.source/"log.txt").write_text("GPU diagnostic sample")
        self.meta={"id":self.aid,"name":"GPU log.txt","stored":"log.txt","size":21,"mime":"text/plain"}
        self.meta["size"]=(self.source/"log.txt").stat().st_size
        (self.source/"meta.json").write_text(json.dumps(self.meta))
    def tearDown(self):self.temp.cleanup()
    def test_attachment_snapshot_independent_of_import(self):
        entries=tf.attachment_sources(self.root,[self.aid])
        job=self.root/"job";job.mkdir()
        saved=tf.snapshot(job,entries)
        self.assertEqual(saved[0]["name"],"GPU log.txt")
        (self.source/"log.txt").write_text("changed")
        snap=job/"attachments"/self.aid/"log.txt"
        self.assertEqual(snap.read_text(),"GPU diagnostic sample")
        self.assertIn(str(snap),tf.context_prompt(job,saved))
        self.assertEqual(tf.inherited_sources(job,saved)[0][1],snap)
    def test_reject_path_traversal_and_duplicate_attachment(self):
        with self.assertRaises(tf.FeatureError):tf.attachment_sources(self.root,["../secrets"])
        with self.assertRaises(tf.FeatureError):tf.attachment_sources(self.root,[self.aid,self.aid])
        self.meta["stored"]="../bad";(self.source/"meta.json").write_text(json.dumps(self.meta))
        with self.assertRaises(tf.FeatureError):tf.attachment_sources(self.root,[self.aid])
    def test_symlink_rejected(self):
        (self.source/"log.txt").unlink()
        p=self.root/"secret";p.write_text("sensitive")
        (self.source/"log.txt").symlink_to(p)
        with self.assertRaises(tf.FeatureError):tf.attachment_sources(self.root,[self.aid])
    def test_codex_catalog_pagination(self):
        fake=self.root/"codex_fake.py";fake.write_text(FAKE_CODEX)
        items=tf.codex_models([sys.executable,str(fake)],timeout=4)
        self.assertEqual([i["id"] for i in items],["test-model","test-fast"])
        self.assertEqual(items[0]["efforts"],["high","medium"])
    def test_agent_configuration_rejects_invalid_effort(self):
        self.assertEqual(r.valid_agent({"provider":"codex","model":"test-model","effort":"high"})["effort"],"high")
        self.assertEqual(r.valid_agent({"provider":"agy","model":"gemini-test-high","effort":"high"})["provider"],"agy")
        with self.assertRaises(r.DeskError):r.valid_agent({"provider":"gemini","effort":"high"})
        with self.assertRaises(r.DeskError):r.valid_agent({"provider":"codex","model":"bad;command"})
    def test_cli_arguments_and_context(self):
        class Harness(r.Coordinator):
            def __init__(self,root):super().__init__(root);self.calls=[]
            def log(self,*args):pass
            def process(self,job,role,args,cwd=None,input_text=None,agent=False):
                self.calls.append((list(args),input_text))
                if args[0]=="codex":
                    Path(args[args.index("--output-last-message")+1]).write_text("codex result")
                    return ""
                if args[0]=="agy":return json.dumps({"status":"SUCCESS","response":"agy result"})
                return json.dumps({"type":"message","role":"assistant","content":"gemini result"})
        engine=Harness(self.root/"coord")
        try:
            job={"id":"a"*16,"relaxed":False,"attachments":[self.meta]}
            folder=engine.folder(job);folder.mkdir()
            for provider,effort in [("codex","high"),("gemini",""),("agy","medium")]:
                a=r.valid_agent({"provider":provider,"model":"selected-model","effort":effort})
                answer=engine.run_agent(job,provider,a,folder,"check",True)
                self.assertTrue(answer)
                args,prompt=engine.calls[-1]
                self.assertIn("selected-model",args)
                self.assertIn(str(folder/"attachments"),args)
                self.assertIn("GPU log.txt",prompt if prompt is not None else " ".join(args))
                if provider=="codex":self.assertIn('model_reasoning_effort="high"',args)
                if provider=="agy":self.assertIn("medium",args)
        finally:engine.pool.shutdown(wait=True)

if __name__=="__main__":unittest.main()
