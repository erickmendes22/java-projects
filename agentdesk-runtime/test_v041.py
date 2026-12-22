import json
import unittest
from unittest.mock import patch
import agy_agent as agy

class Antigravity(unittest.TestCase):
    @patch("agy_agent.help_text",return_value="--no-server stream-json --print-timeout")
    def test_current_command(self,_):
        args=agy.command({"model":"gemini-4-neon-high"},"prompt",True,"/tmp/attachments")
        self.assertEqual(args[:2],["agy","--no-server"])
        self.assertEqual(args[args.index("--mode")+1],"plan")
        self.assertIn("stream-json",args)
        self.assertNotIn("--dangerously-skip-permissions",args)
    @patch("agy_agent.help_text",return_value="")
    def test_old_cli(self,_):
        args=agy.command({},"prompt",False)
        self.assertIn("json",args)
        self.assertNotIn("--no-server",args)
    def test_stream(self):
        delta={"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"hello"}}
        result={"event":"result","result":{"status":"SUCCESS","response":"hello"}}
        self.assertEqual(agy.events(json.dumps(delta)),[("delta","hello")])
        self.assertEqual(agy.answer(json.dumps(delta)+"\n"+json.dumps(result)),"hello")
    def test_json_multiline(self):
        self.assertEqual(agy.answer(json.dumps({"status":"SUCCESS","response":"ok"},indent=2)),"ok")
    def test_invalid_model(self):
        with self.assertRaisesRegex(ValueError,"Modelo"):
            agy.answer('{"status":"ERROR","error":"invalid model selection"}')
    def test_auth(self):
        self.assertIn("Sessão Google",agy.detail("authentication required"))
    def test_quota(self):
        self.assertIn("Limite",agy.detail("HTTP 429"))
    def test_invalid_result(self):
        with self.assertRaises(ValueError):agy.answer('{"status":"WAITING","response":"partial"}')

class LocalChoice(unittest.TestCase):
    def test_hidden_planner_does_not_block_solo(self):
        import runner,tempfile
        with tempfile.TemporaryDirectory() as d:
            c=runner.Coordinator(d,lambda *a:"fixture")
            choice={"provider":"codex","model":""}
            spec={"repo":"example/test","branch":"main","objective":"test","workers":[choice],"planner":{"provider":"local","model":""},"reviewer":choice}
            try:
                with patch.object(c.pool,"submit"):
                    self.assertEqual(c.launch(spec)["status"],"queued")
            finally:c.pool.shutdown()
    def test_imported_only_model_is_pinned(self):
        import runner,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"models").mkdir()
            mid="a"*32
            (root/"models"/(mid+".gguf")).write_bytes(b"GGUFfixture")
            (root/"models"/(mid+".json")).write_text('{"name":"local"}')
            c=runner.Coordinator(d,lambda *a:"fixture")
            choice={"provider":"local","model":""}
            spec={"repo":"example/test","branch":"main","objective":"test","workers":[choice],"planner":choice,"reviewer":choice}
            try:
                with patch.object(c.pool,"submit"),patch("runner.shutil.which",return_value="/bin/llama-cli"):
                    job=c.launch(spec);self.assertEqual(job["workers"][0]["model"],mid);self.assertEqual(job["parallelism"],1)
            finally:c.pool.shutdown()
