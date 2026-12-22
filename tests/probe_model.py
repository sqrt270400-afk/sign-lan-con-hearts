"""Run each real local Qwen mode; no network and no business data."""
from pathlib import Path
import sys,time,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import copilot as c
out=[]
for key,task in c.TASKS.items():
    t=time.perf_counter()
    first=[]
    def emit(x):
        if not first:first.append(round(time.perf_counter()-t,3))
    reply,notice=c.generate(key,task.example,[],emit,lambda:False)
    print(key,first,round(time.perf_counter()-t,2),reply,notice,flush=True)
    assert first and reply and c.ready()
    out.append(dict(task=key,example=task.example,first=first[0],seconds=round(time.perf_counter()-t,3),reply=reply,notice=notice))
assert len(out)==8
if len(sys.argv)>1:
    p=Path(sys.argv[1])
    with p.open('x',encoding='utf8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    assert json.loads(p.read_text('utf8'))==out
