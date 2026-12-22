"""Merge the LoRA adapter into the Qwen2.5-0.5B-Instruct base for GGUF export.

Merged fp32 HF checkpoint -> training/out/merged_hf/
Next step: python -B training/export_gguf.py training/out/merged_hf <dst.gguf>
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
BASE = "Qwen/Qwen2.5-0.5B-Instruct"


class _LlamaTokAdapter:
    def __init__(self, fast_tok):
        self._tok = fast_tok

    def tokenize(self, data: bytes, add_bos: bool = False, special: bool = True):
        return self._tok.encode(data.decode("utf-8"), add_special_tokens=special).ids


def main():
    torch.manual_seed(0)
    base = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.float32)
    peft_model = PeftModel.from_pretrained(base, str(OUT / "lora_adapter"))
    merged = peft_model.merge_and_unload()
    merged.eval()

    dest = OUT / "merged_hf"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    merged.save_pretrained(str(dest), safe_serialization=True)
    tok = AutoTokenizer.from_pretrained(BASE)
    tok.save_pretrained(str(dest))
    print("merged saved", dest)

    # quick sanity: argmax the merged model on one dev question
    sys.path.insert(0, str(HERE.parent))
    from app import copilot as c
    tk = tok.backend_tokenizer
    q = "对方说要带材料，我没听清是哪几样。"
    ids = c.prompt(_LlamaTokAdapter(tk), "reply", q, [])
    x = torch.tensor([ids])
    with torch.no_grad():
        out = merged.generate(x, max_new_tokens=64, do_sample=False)
    print("-->", tk.decode(out[0][len(ids):].tolist()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
