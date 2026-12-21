import tempfile,unittest,json,threading,time
from pathlib import Path
import runner,hardware_lab as lab,local_agent as local

class v040(unittest.TestCase):
    def test_thermal_comparison(self):
        before={"thermal":0,"battery_c":30.0}
        def sample(ms):return {"ms":ms,"checksum":"same","before":dict(before),"after":dict(before)}
        trials=[{"workload":"heavy-1","baseline":sample(25),"candidate":sample(22)} for _ in range(12)]
        trials.append({"workload":"heavy-1","baseline":sample(25),"candidate":sample(1)})
        trials[-1]["candidate"]["after"]["thermal"]=3
        trials.append({"workload":"heavy-1","baseline":sample(25),"candidate":sample(1)})
        trials[-1]["candidate"]["checksum"]="wrong"
        r=lab.compare(trials)
        self.assertEqual(r["accepted"],12);self.assertEqual(r["excluded"],2);self.assertAlmostEqual(r["gain_ms"],3)
    def test_native_rpc(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"hardware").mkdir()
            def serve():
                for _ in range(100):
                    for req in (root/"hardware").glob("*.request"):
                        self.assertEqual(req.read_text(),"gpu")
                        req.with_suffix(".result").write_text('{"ms":2,"test":"fixture"}')
                        return
                    time.sleep(.01)
            t=threading.Thread(target=serve);t.start()
            self.assertEqual(lab.native_test(root,"gpu",2)["ms"],2);t.join()
    def test_model_catalog(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mid="a"*32
            (root/(mid+".gguf")).write_bytes(b"GGUFfixture")
            (root/(mid+".json")).write_text('{"name":"test"}')
            self.assertEqual(local.model_path(mid,root).name,mid+".gguf")
            with self.assertRaises(ValueError):local.model_path("../bad",root)
    def test_conversation_followup_and_restore(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            def fake(job,role,agent,cwd,prompt,ro):
                calls.append(prompt)
                if len(calls)==1:c.user_message(job["id"],{"target":role,"text":"Use p99"})
                return "test answer"
            c=runner.Coordinator(d,fake)
            job={"id":"a"*16,"status":"working","created":1,"updated":1}
            c.jobs[job["id"]]=job;c.events[job["id"]]=threading.Event();c.save(job)
            c.conversation_turn(job,"worker-1",{},Path(d),"objective",False)
            self.assertEqual(len(calls),2);self.assertIn("Use p99",calls[-1])
            events=c.conversation(job["id"],0)["events"]
            self.assertEqual([x["seq"] for x in events],list(range(1,len(events)+1)))
            self.assertTrue(any(x["role"]=="user" for x in events))
            restored=runner.Coordinator(d,fake)
            self.assertEqual(restored.lookup(job["id"])["status"],"interrupted")
            self.assertEqual(restored.conversation(job["id"],0)["events"],events)
            c.pool.shutdown();restored.pool.shutdown()
if __name__=="__main__":unittest.main()
