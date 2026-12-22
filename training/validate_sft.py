"""Validate the local Qwen GGUF against training/sft_test.jsonl through app.copilot."""
import json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import copilot as c


rows = [json.loads(l) for l in (ROOT / "training" / "sft_test.jsonl").read_text("utf-8").splitlines() if l.strip()]
t0 = time.time()
ok = 0
for r in rows:
    q = r["messages"][1]["content"]
    a, st = c.generate(r["task"], q, [], lambda s: None, lambda: False)
    gold = r["messages"][2]["content"]
    exact = a.strip() == gold.strip()
    ok += exact
    print(f"[{r['id']}] {r['task']} exact={exact} status={st!r}")
    print("   Q:", q.replace("\n", " / ")[:80])
    print("   A:", a.replace("\n", " | ")[:200])
    if not exact:
        print("   G:", gold.replace("\n", " | ")[:200])
print(f"exact {ok}/{len(rows)} in {time.time()-t0:.1f}s")
