import json
from pathlib import Path

p = Path("training/sft_train.jsonl")
rows = [json.loads(l) for l in p.read_text("utf-8").splitlines() if l.strip()]
q = "我早上起来头有点晕 应该挂什么科"
if any(r["messages"][1]["content"] == q for r in rows):
    print("already present")
    raise SystemExit(0)
ask_sys = next(r for r in rows if r["task"] == "ask")["messages"][0]["content"]
gold = Path("training/_gold_hospital.txt").read_text("utf-8").rstrip("\n")

rec = {
    "id": "sft-ask-040",
    "task": "ask",
    "scene": "医院",
    "labels": [],
    "source": "user",
    "review": "pending",
    "split": "train",
    "messages": [
        {"role": "system", "content": ask_sys},
        {"role": "user", "content": q},
        {"role": "assistant", "content": gold},
    ],
}
with p.open("a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
print("appended. rows now", len(rows) + 1)
print("gold chars", len(gold), "user chars", len(q))
