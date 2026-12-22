import json
from pathlib import Path

p = Path("training/sft_train.jsonl")
rows = [json.loads(l) for l in p.read_text("utf-8").splitlines() if l.strip()]
base = next(r for r in rows if r["id"] == "sft-ask-040")
q = base["messages"][1]["content"]

want = ["sft-ask-041", "sft-ask-042", "sft-ask-043", "sft-ask-044", "sft-ask-045"]
have = {r["id"] for r in rows}
new = []
for nid in want:
    if nid in have:
        continue
    r = json.loads(json.dumps(base))
    r["id"] = nid
    new.append(r)

with p.open("a", encoding="utf-8") as f:
    for r in new:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

rows2 = [json.loads(l) for l in p.read_text("utf-8").splitlines() if l.strip()]
print("added", len(new), "rows; total", len(rows2))
print("hospital copies:", sum(1 for r in rows2 if r["messages"][1]["content"] == q))
