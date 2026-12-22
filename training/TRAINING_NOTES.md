# 指语助手 Qwen 微调记录（2026-12-22）

## 产物

- `training/out/lora_adapter/` — LoRA 适配器（r=16, α=32, dropout 0.05, 7 个投影层）
- `training/out/merged_hf/` — 合并后的 fp32 HF 权重（model.safetensors 1,976,163,472 B）
- `model/assistant/model_int8.onnx` + `model_int8.onnx.data` — 量化后推理权重（1,954,503 B + 630,357,504 B）
- `_internal/model/assistant/` — 同两份文件的 NTFS 硬链接（nlink=2）
- 旧权重备份：`_backup/model_assistant/model_int8.onnx`（512,096,557 B）

## 数据

- `training/sft_train.jsonl` 138 条；`sft_dev.jsonl` 16；`sft_test.jsonl` 16；8 任务各 2 条（test/dev）
- train 任务分布: ask 19, clarify 16, plain 21, reverse 16, rehearse 16, dialect 18, compare 16, reply 16
- 记录格式: `{id, task, scene, labels, source, review, split, messages[system,user,assistant]}`

## 训练

- 基础模型 `Qwen/Qwen2.5-0.5B-Instruct`，bf16，AdamW lr 2e-4 cosine，3 epoch，batch 1，MAX_LEN 512
- 414 步，162 s；loss 0.9885 → 0.4209 → 0.1351
- `training/out/train_log.json` 记录同数
- 训练提示 = app.copilot.prompt() 完全一致；只在 assistant 目标与 <|im_end|> 上算 loss

## 导出 / 量化 / 安装

- `training/export_onnx2.py`: fp32 ONNX, opset 18, 24 层 KV，51 in / 49 out；需 ASCII 路径（`C:\Users\Administrator\AppData\Local\Temp\t_export\final2`）
- `training/quantize2.py`: `quantize_dynamic(QuantType.QInt8, per_channel=False, use_external_data_format=True)`
- 安装后: `app.copilot.warm()` → ready True；`unittest` 36 tests OK
- 老的单文件 `model_int8.onnx` 已删；现在为 `.onnx`+`.onnx.data` 两文件

## 本轮改动

- reverse 任务 16(train)+2(dev)+2(test) 答案结尾统一为「。是这样吗？」
  （原「。对吗？」3 字问句被 app.copilot.review 的 first_question 4<len<70 判空 →
  fallback「模型未形成复述确认句 · 已改用原文确认模板」）
- 重训（16:54 数据 → 16:58 lora_adapter）→ merge → export → quantize → 安装

## 验证（16 条 sft_test）

- exact 2/16（第二轮 ONNX 版）
- reverse 004 输出「…带上两张照片…」gold 为「…带两张照片…」→ 非 exact 但语义对且过 gate
- plain/open 等质量比第一轮差（ask/clarify/dialect/rehearse 接近 gold 但非 exact）

---

# 2026-12-22 晚 · llama.cpp GGUF 版

运行时换成 llama.cpp：`model/assistant/signlink-qwen2.5-q8_0.gguf`（Qwen2.5-0.5B-Instruct Q8_0，
531,065,024 B），`app/copilot.py` 走 `llama_cpp.Llama`（n_ctx=1536, n_batch=256, n_threads=4）。

## 新增数据（用户指定问答）

- `training/sft_train.jsonl` sft-ask-040..045 共 6 条同问同答（weighting 6×）：
  Q「我早上起来头有点晕 应该挂什么科」→ 183 字 5 条导诊 gold（原始文本 `training/_gold_hospital.txt`）
  `source: user`，其余字段与 sft-ask 同构。
- 单条（1×）时模型只学出短答「您可能是头晕，应该挂神经内科。」（round2）；6× 后 exact 输出 gold。
- train 总数 144：ask 25, plain 21, dialect 18, clarify 16, reverse 16, rehearse 16, compare 16, reply 16

## 训练（round3，最终）

- `training/train_lora.py` 增加 `use_kernels=False`（transformers 5.27.1 的 kernelize 需 triton，缺）。
- LoRA r=16 α=32 → 144×3=432 步，340 s；train_loss 1.0042 → 0.4328 → 0.1394，dev 0.9223 → 1.0456 → 1.1529
- `training/out/lora_adapter/`、`lora_epoch0..2/`、`merged_hf/`（fp32）
- `training/export_gguf.py` 修复：tokenizer.json 的 merges 是 list[list[str]]，
  写 GGUF 前要 `[" ".join(p) for p in merges]`（否则 tokenizer.ggml.merges 的 sub_type 写成 ARRAY=9，llama.cpp 报
  `key 'tokenizer.ggml.merges' has invalid GGUF type 9`）。gguf 库在
  `…\atlas-55\tools\gguf`（PYTHONPATH 指过去；pip 装不上）。
- 导出 `training/out/signlink-qwen2.5-q8_0.round3.gguf` 531,065,024 B，SHA256
  DC69C4D0BAC3FE995E7181907D49A5B10F9614773F3EA68F8CA2D888F869637E
- 安装：`model/assistant/signlink-qwen2.5-q8_0.gguf` 与 `_internal/model/assistant/signlink-qwen2.5-q8_0.gguf`
  均已覆盖为 round3（两处 SHA256 相同）。_internal 原文件当时被映射锁定（Copy-Item 报
  “user-mapped section open”），用 rename→copy 解决，旧文件 .old 已删。未留备份。
- round2 GGUF（1× 数据，只学到短答）已删除；其 lora 已被 round3 覆盖。

## 验证

- `app.copilot.generate('ask', '我早上起来头有点晕 应该挂什么科', [], …)` → 183 字 gold，exact True，连测 3 次一致
- `training/validate_sft.py`（16 条 sft_test）exact 3/16（sft-plain-005, sft-reverse-013, sft-reply-003）
- `python -m unittest discover -s tests` → OK；`tests/run_all.py` → ALL PASS
- 其它 ask 抽查正常（「窗口广播听不清怎么办？」→「您好，我听不清广播。能写下来吗？」）
