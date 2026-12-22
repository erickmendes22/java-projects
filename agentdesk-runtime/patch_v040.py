from pathlib import Path
import shutil
root=Path("AgentDesk");src=Path("agentdesk-runtime")
assets=root/"app/src/main/assets"
for a,b in (("runner_v040.py","runner.py"),("index_v040.html","index.html"),("local_agent.py","local_agent.py"),("agy_agent.py","agy_agent.py"),("hardware_lab.py","hardware_lab.py"),("agentdesk-lab","agentdesk-lab")):
    shutil.copy2(src/a,assets/b)
java=root/"app/src/main/java/com/agentdesk/mobile"
shutil.copy2(src/"HardwareLab.java",java/"HardwareLab.java")
shutil.copy2(src/"test_v040.py",root/"tests/test_v040.py")
p=root/"app/build.gradle";s=p.read_text()
assert "versionCode 10" in s
s=s.replace("versionCode 10","versionCode 12").replace("versionName '0.3.5'","versionName '0.4.1'")
p.write_text(s)

shutil.copy2(src/"test_v041.py",root/"tests/test_v041.py")
