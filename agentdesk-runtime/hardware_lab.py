"""Hardware RPC and paired benchmark analysis. Unmatched/throttled trials excluded."""
import json, math, statistics, time, uuid, subprocess, fcntl
from contextlib import contextmanager
from pathlib import Path

@contextmanager
def exclusive(root):
    path=Path(root)/"hardware-exclusive.lock"
    with path.open("a") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        try:yield
        finally:fcntl.flock(f,fcntl.LOCK_UN)

def native_test(root,kind,timeout=60):
    with exclusive(root):return _native_test(root,kind,timeout)

def _native_test(root, kind, timeout=60):
    if kind not in ("cpu","gpu"):raise ValueError("Teste inválido")
    d=Path(root)/"hardware";d.mkdir(exist_ok=True)
    ident=uuid.uuid4().hex; req=d/(ident+".request"); tmp=req.with_suffix(".tmp"); result=d/(ident+".result")
    tmp.write_text(kind);tmp.replace(req)
    try:
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if result.is_file():return json.loads(result.read_text())
            time.sleep(.2)
        raise ValueError("Tempo limite no laboratório Android.")
    finally:req.unlink(missing_ok=True);result.unlink(missing_ok=True)

def telemetry(root):
    p=Path(root)/"hardware"/"thermal.json"
    if not p.is_file() or time.time()-p.stat().st_mtime>5:return {"thermal":-1}
    return json.loads(p.read_text())

def percentile(a,p):
    x=sorted(a); i=(len(x)-1)*p
    return x[math.floor(i)]+(x[math.ceil(i)]-x[math.floor(i)])*(i%1)

def summarize(samples):
    if not samples: return {}
    return {"n":len(samples),"mean":statistics.fmean(samples),"median":statistics.median(samples),"p95":percentile(samples,.95),"p99":percentile(samples,.99)}

def compare(trials):
    """Input: matched blocks containing baseline/candidate ms + thermal before/after."""
    accepted=[];excluded=[]
    for t in trials:
        try:
            a,b=t["baseline"],t["candidate"]
            values=[float(a["ms"]),float(b["ms"])]
            if not all(math.isfinite(v) and v>0 for v in values):raise ValueError("duration")
            states=[a["before"],a["after"],b["before"],b["after"]]
            levels=[int(x["thermal"]) for x in states]
            if any(x<0 or x>=2 for x in levels) or len(set(levels))!=1:raise ValueError("thermal")
            temps=[float(x["battery_c"]) for x in states]
            if not all(math.isfinite(x) for x in temps) or max(temps)-min(temps)>1.5:raise ValueError("temperature")
            if not t.get("workload") or a.get("checksum")!=b.get("checksum") or not a.get("checksum"):raise ValueError("workload/checksum")
            accepted.append(values)
        except (ValueError,KeyError,TypeError,OverflowError) as e:excluded.append(str(e))
    baseline=[p[0] for p in accepted]; candidate=[p[1] for p in accepted]
    return {"accepted":len(accepted),"excluded":len(excluded),"reasons":excluded,"baseline":summarize(baseline),"candidate":summarize(candidate),"gain_ms":statistics.fmean([a-b for a,b in accepted]) if accepted else None,"qualification":"Paired samples only. Wall time is not GPU timestamp. Battery temperature is a proxy; not proof of CPU/GPU clocks. No performance claim for fewer than 10 valid pairs; p99 is exploratory for fewer than 100 samples."}

def run_pair(root,baseline,candidate,cwd,count=12,workload="same"):
    with exclusive(root):return _run_pair(root,baseline,candidate,cwd,count,workload)

def _run_pair(root, baseline, candidate, cwd, count=12, workload="same"):
    """Explicit user-provided executable argument lists, no shell. Alternate AB/BA."""
    if not 2<=count<=40:raise ValueError("count 2..40")
    for args in (baseline,candidate):
        if not isinstance(args,list) or not args or not all(isinstance(x,str) for x in args):raise ValueError("argv required")
    def sample(args):
        before=telemetry(root);start=time.perf_counter()
        p=subprocess.run(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=120,check=True)
        ms=(time.perf_counter()-start)*1000;after=telemetry(root)
        # Benchmarks must print a correctness checksum as their final stdout line.
        return {"ms":ms,"before":before,"after":after,"checksum":p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""}
    trials=[]
    for i in range(count):
        order=(("baseline",baseline),("candidate",candidate)) if i%2==0 else (("candidate",candidate),("baseline",baseline))
        t={"workload":workload}
        for name,args in order:t[name]=sample(args)
        trials.append(t)
    return {"summary":compare(trials),"trials":trials}
