"""LoRA SFT on Qwen2.5-0.5B-Instruct for the 指语连心 on-device assistant.

Input : training/sft_{train,dev,test}.jsonl (built by build_sft_data.py)
Base  : Qwen/Qwen2.5-0.5B-Instruct (fp32/bfloat16), NOT the int8 ONNX inference pack.
Output: training/out/lora_adapter/ (peft save_pretrained)
        training/out/train_log.json

Training prompt == app/copilot.prompt(): system = SYSTEM+TASKS[task].prompt,
then the per-task one-shot SHOTS[task] pair, then the user question, then the
assistant target.  Loss is computed only on the assistant target + <|im_end|>.
"""
from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, get_peft_model

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from app import copilot as c  # noqa: E402

BASE = "Qwen/Qwen2.5-0.5B-Instruct"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)

MAX_LEN = 512
EOS = 151645  # <|im_end|>
rng = random.Random(20261222)


def load_rows(split: str):
    return [json.loads(l) for l in (HERE / f"sft_{split}.jsonl").read_text("utf-8").splitlines() if l.strip()]


class _LlamaTokAdapter:
    """Adapt HF fast tokenizer to app.copilot.prompt()'s llama.cpp tokenize() signature."""

    def __init__(self, fast_tok):
        self._tok = fast_tok

    def tokenize(self, data: bytes, add_bos: bool = False, special: bool = True):
        return self._tok.encode(data.decode("utf-8"), add_special_tokens=special).ids


def build_ids(tok: _LlamaTokAdapter, fast_tok, row):
    """Reproduce app.copilot.prompt() exactly, then append the assistant target."""
    task = row["task"]
    prompt_ids = c.prompt(tok, task, row["messages"][1]["content"], [])
    ans = fast_tok.encode(row["messages"][2]["content"], add_special_tokens=False).ids
    return prompt_ids + ans + [EOS, 198], len(prompt_ids)


def main():
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("device", dev, torch.cuda.get_device_name(0) if dev.type == "cuda" else "CPU", flush=True)

    tok = AutoTokenizer.from_pretrained(BASE)
    tkfast = tok.backend_tokenizer
    tk_adapter = _LlamaTokAdapter(tkfast)

    model = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.bfloat16, use_kernels=False)
    model.to(dev)
    model.config.use_cache = False

    cfg = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        bias="none",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, cfg)
    model.print_trainable_parameters()

    train_rows = load_rows("train")
    dev_rows = load_rows("dev")
    samples = []
    for r in train_rows:
        ids, plen = build_ids(tk_adapter, tkfast, r)
        assert len(ids) <= MAX_LEN
        samples.append((ids, plen))
    dev_samples = [build_ids(tk_adapter, tkfast, r) for r in dev_rows]

    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=2e-4, weight_decay=0.01)
    EPOCHS = 3
    BATCH = 1
    steps_per_epoch = math.ceil(len(samples) / BATCH)
    total_steps = EPOCHS * steps_per_epoch
    warm = max(1, total_steps // 10)

    def lr_at(step):
        if step < warm:
            return step / warm
        q = (step - warm) / max(1, total_steps - warm)
        return max(0.05, 0.5 * (1 + math.cos(math.pi * q)))

    log = []
    global_step = 0
    t0 = time.time()
    for ep in range(EPOCHS):
        order = list(range(len(samples)))
        rng.shuffle(order)
        model.train()
        ep_loss = 0.0
        for s in order:
            ids, prompt_len = samples[s]
            x = torch.tensor([ids], dtype=torch.long, device=dev)
            labels = x.clone()
            labels[:, :prompt_len] = -100
            out = model(input_ids=x, labels=labels)
            loss = out.loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
            lr = 2e-4 * lr_at(global_step)
            for g in opt.param_groups:
                g["lr"] = lr
            opt.step()
            opt.zero_grad(set_to_none=True)
            global_step += 1
            ep_loss += loss.item()
            if global_step % 20 == 0 or global_step == total_steps:
                print(f"step {global_step}/{total_steps} loss {loss.item():.4f} lr {lr:.2e} "
                      f"elapsed {time.time()-t0:.0f}s", flush=True)
        model.eval()
        dev_loss = 0.0
        with torch.no_grad():
            for ids, prompt_len in dev_samples:
                x = torch.tensor([ids], dtype=torch.long, device=dev)
                labels = x.clone()
                labels[:, :prompt_len] = -100
                dev_loss += model(input_ids=x, labels=labels).loss.item()
        avg_train = ep_loss / len(samples)
        avg_dev = dev_loss / max(1, len(dev_samples))
        print("epoch", ep, "train loss", round(avg_train, 4), "dev loss", round(avg_dev, 4), flush=True)
        log.append({"epoch": ep, "train_loss": avg_train, "dev_loss": avg_dev, "step": global_step})
        model.save_pretrained(str(OUT / f"lora_epoch{ep}"))

    model.save_pretrained(str(OUT / "lora_adapter"))
    (OUT / "train_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), "utf-8")
    print("saved", OUT / "lora_adapter", flush=True)


if __name__ == "__main__":
    main()
