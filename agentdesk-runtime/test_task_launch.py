import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app/src/main/assets"))
import runner
import task_launch_probe

class TaskLaunchTests(unittest.TestCase):
    def test_full_offline_http_job(self):
        with tempfile.TemporaryDirectory() as d:
            task_launch_probe.probe(Path(d))
    def test_failed_persistence_does_not_block_next_job(self):
        with tempfile.TemporaryDirectory() as d:
            engine=runner.Coordinator(Path(d))
            choice={"provider":"codex","model":""}
            spec={"repo":"example/project","branch":"main","objective":"fixture","workers":[choice],"planner":choice,"reviewer":choice}
            try:
                with patch.object(engine,"save",side_effect=OSError("fixture storage failure")):
                    with self.assertRaisesRegex(runner.DeskError,"salvar"):
                        engine.launch(spec)
                self.assertEqual(engine.list(),[])
                self.assertEqual(list(engine.jobs_dir.iterdir()),[])
                self.assertEqual(engine.events,{})
                with patch.object(engine.pool,"submit",side_effect=RuntimeError("fixture queue failure")):
                    with self.assertRaisesRegex(runner.DeskError,"enfileirar"):
                        engine.launch(spec)
                self.assertEqual(engine.list(),[])
                self.assertEqual(list(engine.jobs_dir.iterdir()),[])
                self.assertEqual(engine.processes,{})
            finally:engine.pool.shutdown(wait=True)
