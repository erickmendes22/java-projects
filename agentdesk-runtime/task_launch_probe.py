#!/usr/bin/env python3
"""Offline integration fixture: actual HTTP handler, Git, attachments and persistence.
Only invoked by instrumentation; never uses account credentials or remote repos.
"""
import json
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer
import runner

def probe(root):
    origin=root/"origin"
    origin.mkdir()
    for args in (["init","-b","main"],["config","user.name","Fixture"],["config","user.email","fixture@example.invalid"]):
        runner.simple(["git",*args],cwd=origin,timeout=10)
    (origin/"base.txt").write_text("fixture\n")
    runner.simple(["git","add","base.txt"],cwd=origin,timeout=10)
    runner.simple(["git","commit","-m","fixture"],cwd=origin,timeout=10)
    class Fixture(runner.Coordinator):
        def git(self,job,cwd,*args,role="git"):
            if args[0]=="push":raise AssertionError("Unexpected push")
            if args[0]=="clone":
                args=tuple(str(origin) if a=="https://github.com/example/fixture.git" else a for a in args)
            return super().git(job,cwd,*args,role=role)
    def agent(job,role,config,cwd,prompt,read_only):
        if role=="reviewer":
            assert read_only
            assert (cwd/"result.txt").read_text()=="offline fixture\n"
            return json.dumps({"verdict":"approve","summary":"Fixture","findings":[]})
        assert not read_only and role=="worker-1"
        assert config["provider"]=="agy" and config["model"]=="fixture-model"
        entry=job["attachments"][0]
        assert (engine.folder(job)/"attachments"/entry["id"]/entry["stored"]).read_text()=="context\n"
        (cwd/"result.txt").write_text("offline fixture\n")
        return "Fixture done"
    engine=Fixture(root/"data",agent)
    aid="a"*32
    folder=engine.root/"imports"/aid
    folder.mkdir(parents=True)
    file=folder/"context.txt"
    file.write_text("context\n")
    (folder/"meta.json").write_text(json.dumps({"name":"context.txt","stored":"context.txt","size":file.stat().st_size,"mime":"text/plain"}))
    server=ThreadingHTTPServer(("127.0.0.1",0),runner.Handler)
    server.token="a"*64
    server.coordinator=engine
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    def request(path,body=None):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request("http://127.0.0.1:"+str(server.server_port)+path,data=data,
              headers={"Authorization":"Bearer "+server.token,"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=20) as response:return json.load(response)
    try:
        choice={"provider":"agy","model":"fixture-model","effort":"high"}
        spec={"repo":"example/fixture","branch":"main","objective":"Offline fixture","workers":[dict(choice,task="Create result.txt")],
              "planner":choice,"reviewer":choice,"mode":"auto","parallelism":1,"attachments":[aid],"relaxed":False,"test":"test -f result.txt"}
        job=request("/jobs",spec)["job"]
        jid=job["id"]
        assert (engine.folder(job)/"state.json").is_file()
        until=time.monotonic()+55
        while time.monotonic()<until:
            response=request("/jobs/"+jid)
            final=response["job"]
            if final["status"] not in runner.ACTIVE:
                assert final["status"]=="reviewed",str(final.get("error"))+"\n"+response["log"][-3000:]
                assert final["test_result"]=="passed"
                assert request("/jobs")["jobs"][0]["id"]==jid
                restored=runner.Coordinator(engine.root,agent)
                try:assert restored.detail(jid)["job"]["status"]=="reviewed"
                finally:restored.pool.shutdown(wait=True)
                print("TASK_HTTP_GIT_ATTACHMENTS_OK",flush=True)
                return
            time.sleep(.2)
        raise AssertionError("Fixture job did not finish")
    finally:
        server.shutdown();server.server_close()
        thread.join(timeout=5)
        engine.pool.shutdown(wait=True)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="launch-probe-",dir="/opt/agentdesk") as d:
        probe(Path(d))
