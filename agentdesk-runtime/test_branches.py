import unittest
from unittest.mock import patch
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app/src/main/assets"))
import runner

class BranchTests(unittest.TestCase):
    def test_all_pages_and_slash_names(self):
        names=["main"]+["feature/work-"+str(i) for i in range(145)]+["release/1.2"]
        with patch.object(runner,"simple",return_value="\n".join(names+["main",""])) as cli:
            response=runner.remote_branches("example/project")
        self.assertEqual(response["branches"],names)
        self.assertEqual(response["count"],147)
        self.assertIn("--paginate",cli.call_args.args[0])
        self.assertIn("repos/example/project/branches?per_page=100",cli.call_args.args[0])
    def test_invalid_repository(self):
        with patch.object(runner,"simple") as cli:
            with self.assertRaises(runner.DeskError):runner.remote_branches("../invalid")
            cli.assert_not_called()
    def test_no_branches(self):
        with patch.object(runner,"simple",return_value=""):
            self.assertEqual(runner.remote_branches("example/empty"),{"branches":[],"count":0})
