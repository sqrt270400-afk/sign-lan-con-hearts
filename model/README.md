# 指语连心 · model 目录说明

本目录是《指语连心》的本地模型交付目录：**7 个成品模型 + 统一推理运行时 + 全套测试 + 本说明书**。

`api.json -> ai_services` 的 6 个 AI 协同服务（上行手语解码、下行手语词序编排、译文校验、导诊与政策解读、方言词条适配、隐私与合规评估）原先只配置了 Ollama 接口模板、没有模型名，走的是代码内本地回退规则。这里为每个服务训练了一个可离线加载的本地模型，文件名与服务 key 一一对应。第 7 个模型是上一轮训练的实时手语字母视觉模型。

```
python model/test_all_models.py     # 91/91 checks passed, exit 0
```

---

## 1. 文件清单

| 文件 | 类型 | 作用 |
|---|---|---|
| `sign_language_mobilenet_v3_small.pt` | 视觉 TorchScript 模型 | 摄像头 / 视频逐帧识别 26 个手语字母（A–Z），供 `realtime_sign_language.py` 使用 |
| `sign_nmf_translator.pt` | 文本模型 | `api.json` → `sign_nmf_translator`：上行手语 Gloss + NMF 微表情 → 规范中文主诉 / 政务诉求 |
| `medical_gov_gloss_engine.pt` | 文本模型 | `api.json` → `medical_gov_gloss_engine`：窗口口语 → 下行手语 Gloss 序列、时间轴与结构化告知卡 |
| `anti_hallucination_auditor.pt` | 文本模型 | `api.json` → `anti_hallucination_auditor`：播报前逐槽位校验原话与 Gloss，拦截漏译 / 剂量漂移 / 否定翻转 |
| `triage_policy_copilot.pt` | 文本模型 | `api.json` → `triage_policy_copilot`：医院分诊导诊 + 政务政策白话手语转译 |
| `dialect_fewshot_adapter.pt` | 文本模型 | `api.json` → `dialect_fewshot_adapter`：地方自然手语词条 → 国家通用手语标准 Gloss + LoRA 适配方案 |
| `privacy_pia_compliance_ai.pt` | 文本模型 | `api.json` → `privacy_pia_compliance_ai`：PIA 合规研判 + 高危场景真人译员兜底判定 |
| `model_runtime.py` | 推理帮助模块 | 6 个文本模型的加载、特征化、概率计算与 JSON 输出解码（`predict_*` 系列函数） |
| `test_all_models.py` | 测试脚本 | 7 个模型的冒烟 + 契约测试，共 91 条断言 |
| `README.md` | 说明文档 | 本文件 |

模型文件之外的 `.pt` 内部结构（6 个文本模型）：`torch.save` 的 dict，含 `model_id / arch / feat_dim / hidden / class_names / class_meta / state_dict / metrics`。加载必须经 `model_runtime.load_checkpoint()`（内用 `BytesIO`，绕开 Windows 中文路径的 C++ fopen 限制）。

---

## 2. 模型作用总览

| 模型 | 服务名（api.json） | 一句话作用 | 输入 → 输出 |
|---|---|---|---|
| `sign_language_mobilenet_v3_small.pt` | —（`realtime_sign_language.py` 的视觉入口） | 实时手语字母识别：摄像头或视频帧 → 字母文本 | 128×128 RGB 帧（float32, 0–1）→ 26 类 logits → A–Z |
| `sign_nmf_translator.pt` | 上行手语解码服务 | 把连续手语 Gloss 候选 + 52 维 ARKit 非手动特征合成一句规范中文，判句法极性 | `gloss_sequence` + `nmf_features` + `scene` → `normalized_chinese` / `polarity` / `nmf_tags` / `confidence` / `explanation` |
| `medical_gov_gloss_engine.pt` | 下行手语词序编排服务 | 把工作人员口语医嘱 / 政务答复条目化拆成 3D 数字人手语 Gloss token、NMF 时间轴、告知卡 | `spoken_text` + `scene` + `graphrag_terms` → `gloss_tokens[]` / `nmf_timeline` / `structured_card` |
| `anti_hallucination_auditor.pt` | 译文校验服务 | 播报前安全闸门：逐项核对源文与 Gloss 的实体槽、剂量、否定极性，异常阻断 | `source_text` + `gloss_tokens` + `nmf_markers` → `passed` / `risk_level` / `slot_checks[]` / `block_reason` / `suggested_fix` |
| `triage_policy_copilot.pt` | 导诊与政策解读服务 | 医疗：主诉 → 科室 + 楼层 + 追问话术；政务：公文 → 白话短句 + 一次性告知单 | `mode` + `user_input` + `pain_parts` + `pain_level` + `submitted_docs` → `recommended_department` / `plain_sign_script[]` / `checklist[]` |
| `dialect_fewshot_adapter.pt` | 方言词条适配服务 | 地方自然手语新词 → 标准 Gloss 映射 + 原型特征摘要 + 数据增强 + LoRA 配置 | `term_name` + `region_dialect` + `sample_count` + `gesture_description` + `nmf_notes` → `canonical_gloss` / `dialect_aliases[]` / `lora_config` |
| `privacy_pia_compliance_ai.pt` | 隐私与合规评估服务 | 会话摘要 → PIA 合规结论、PII 风险、是否转接持证真人手语译员 | `session_summary` + `disk_audit` + `consent_signed` + `validation_failures` → `pia_compliant` / `pii_leak_risk` / `escalate_to_human_interpreter` |

> 软件里实际被调用的“其他模型”就是 `api.json -> ai_services` 这 6 个服务。文档中提到的 RTMW/DWPose、ARKit 52 维 Blendshape、CoSign-2s、DeepFilterNet2、FunASR、TTS 只是设想 / 推荐数据源，代码里没有对应服务调用点，也没有模型文件；本目录不虚构这些模型。

---

## 3. 逐个模型

### 3.1 `sign_language_mobilenet_v3_small.pt` — 实时手语字母视觉模型

- **作用**：`realtime_sign_language.py` 的逐帧识别后端。把摄像头 / 视频画面缩成 128×128 RGB，输出 A–Z 26 个字母类别的 logits，取 argmax 即识别字母；CLI 维护手语字母文本串。
- **结构 / 格式**：TorchScript (`torch.jit.script`) `SignLanguageNet`；MobileNetV3-Small 主干 + Classifier：Linear(576,1024) → GELU → Dropout → Linear(1024,26)；1,544,506 参数；6,483,834 字节。模块自带 `labels = ['A'..'Z']`、`input_size = 128`、`mean/std`（ImageNet），前向内部完成归一化。
- **输入**：`torch.Tensor[1,3,128,128]`，float32 RGB ∈ [0,1]（`realtime_sign_language.py::preprocess` 做 BGR→RGB + resize + /255，别自己再做 normalization）。
- **输出**：`Tensor[1,26]` 未归一 logits；softmax 得各类概率，`labels[argmax]` 为识别字母。
- **训练**：ASL Alphabet 数据集 `Marxulia/asl_sign_languages_alphabets_v03`（10,873 张 128×128 图，26 类 A–Z）；分层切分 8,697 / 1,088 / 1,088；MobileNetV3-Small 预训练权重、RandomAffine / RandomColorJitter、AdamW 3e-4、CosineAnnealing、12 epoch、CrossEntropy（label_smoothing=0.1）。**验证 99.17% / 测试 99.26%（1,080 / 1,088）**；最弱类 Q 94.7%。
- **测试**：`test_all_models.py::test_vision`（7 check：文件、labels、input_size、前向形状、finite、softmax 和、参数量）。

### 3.2 `sign_nmf_translator.pt` — 上行手语解码服务（`api.json` key: `sign_nmf_translator`）

- **作用**：接收上行 133 点骨骼识别出的连续手语 Gloss 候选序列 + 52 维 ARKit Blendshape 微表情（`brow_raise / brow_furrow / head_shake / lip_tension`），做话题前置语序重排与句法极性判定，输出规范医疗主诉或政务业务诉求。对应 call point「双屏主控台 → 听障群众端 → 连续手语实时识别与同手势异表情解码」。
- **输入**：`{"gloss_sequence":["降压药","我","吃","过"], "nmf_features":{"brow_raise":0.12,"brow_furrow":0.08,"head_shake":0.05,"head_nod":0.78,"lip_tension":0.22}, "scene":"hospital|government", "dialect_hints":[]}`。
- **输出**：`normalized_chinese / polarity(statement|question|negation|urgent_question) / nmf_tags[] / confidence / explanation`（另附 `predicted_class`）。
- **类别（9）**：`bp_neg_question`（同手势＋摇头扬眉 → 我没吃过降压药，现在需要吃吗？）、`bp_negation`、`bp_statement`、`chest_fever_question`、`insurance_question`、`generic_neg_question`、`generic_negation`、`generic_question`、`generic_statement`（后 4 类用 `{base}` 拼回 gloss）。
- **训练**：4,504 条合成语料（4 条 api 示例 + 9 类模板变体）；3,603 / 450 / 451；70 epoch；**测试 100%**；`feat_dim=1024 + 4 个 NMF 数值 = 1028`，hidden 96。
- **调用**：`model_runtime.predict_sign_nmf(payload)` 或 `predict("sign_nmf_translator", payload)`。

### 3.3 `medical_gov_gloss_engine.pt` — 下行手语词序编排服务（`medical_gov_gloss_engine`）

- **作用**：接收窗口工作人员经降噪 + 流式 ASR 转写后的口语医嘱 / 政务答复，按中国手语「话题前置、省冗余虚词、延迟否定绑定」规则生成 3D 手语数字人的结构化 Gloss 序列、ARKit NMF 表情指令、电子告知卡。call point「窗口工作人员端 → 语音/文本驱动 3D 手语数字人播报」。
- **输入**：`spoken_text`、`scene`（`hospital|government`）、`graphrag_terms[]`、`semantic_cache_hint`。
- **输出**：`gloss_tokens[{gloss,duration_ms,coarticulation_ms,finger_spell,nmf_expression}]`、`nmf_timeline{total_ms,tracks[{index,gloss,start_ms,end_ms,nmf_expression}]}`、`structured_card{title,items[{label,value,highlight}]}`、`causal_negation_checked`；另附 `semantic_cache_hit / graphrag_matched / intent / confidence`。
- **类别（8）**：`med_amoxicillin / med_fasting / med_allergy_ask / gov_medicare / gov_cert_renew / surgery_consent / hospital_general / government_general`。checkpoint 内嵌 `semantic_cache`（3 条 `app.domain_data.SEMANTIC_CACHE` 原文），命中时 `semantic_cache_hit=True` 返回缓存 gloss_tokens + 卡片。
- **训练**：840 条（672 / 84 / 84）、70 epoch、hidden 96、**测试 100%**；非缓存句子走 `_simple_gloss_tokens` / `_structured_card` 规则组装 Gloss token 与时间轴。
- **调用**：`model_runtime.predict_gloss(payload)` 或 `predict("medical_gov_gloss_engine", payload)`。

### 3.4 `anti_hallucination_auditor.pt` — 译文校验服务（`anti_hallucination_auditor`）

- **作用**：3D 数字人播报前的强制安全拦截。逐项核对原话与 Gloss 的高风险实体槽位（药名、单次剂量、给药频次、禁忌症、金额、截止日期、证件名），并校验否定极性是否翻转；任何异常给出阻断与修正。call point「3D 数字人播报前强制校验闸门」。
- **输入**：`{"source_text":"...", "gloss_tokens":["..."], "nmf_markers":["..."], "scene":"hospital"}`。
- **输出**：`passed:boolean / risk_level:safe|warning|blocked / back_translation / polarity_consistent / slot_checks[{slot,source_val,gloss_val,match}] / block_reason / suggested_fix`，另附模型二分类 `model_passed` 与 `audit_confidence`。
- **类别（2）**：`blocked` / `safe`（下标 0 / 1）。`passed` 来自 `_local_anti_audit` 的确定性槽位规则（否定词、剂量 `_extract_doses`、核心实体 青霉素/阿莫西林/降压药/空腹/医保），模型 `model_passed` 是第二道神经置信票。
- **训练**：586 条（468 / 58 / 60）、hidden 64、70 epoch；**train 98.72% / val 96.55% / test 96.67%**。正例为 6 条 staff 快速模板 × 20 次重复，负例含剂量漂移、否定缺失、实体缺失。
- **调用**：`model_runtime.predict_anti_hallucination(payload)` 或 `predict("anti_hallucination_auditor", payload)`。

### 3.5 `triage_policy_copilot.pt` — 导诊与政策解读服务（`triage_policy_copilot`）

- **作用**：医疗模式：听障患者主诉 + 疼痛点选 + 疼痛等级 → 规整主诉、推荐科室与楼层、医生高频追问、就诊 checklist。政务模式：医保异地备案 / 慢特病申报 / 残疾人证换领 / 两项补贴公文 → 白话短句手语话术 + 已齐/待补《一次性告知单》。
- **输入**：`mode`（`hospital_triage|gov_policy`）、`user_input`、`pain_parts[]`、`pain_level`、`submitted_docs[]`。
- **输出**：`summary / recommended_department / floor_guide / plain_sign_script[] / quick_questions[] / checklist[{item,status}]`，另附 `intent / confidence`。
- **类别（12）**：`hospital_cardio / hospital_resp / hospital_gi / hospital_ortho / hospital_neuro / hospital_derm / hospital_default`；`gov_medicare / gov_chronic / gov_disability / gov_subsidy / gov_default`。
- **训练**：2,135 条、1,708 / 213 / 214、hidden 96、70 epoch、**测试 100%**。`submitted_docs` 会在 checklist 中把该 `item` 标 `已齐`，其余 `待补`。
- **调用**：`model_runtime.predict_triage(payload)` 或 `predict("triage_policy_copilot", payload)`。

### 3.6 `dialect_fewshot_adapter.pt` — 方言词条适配服务（`dialect_fewshot_adapter`）

- **作用**：地方自然手语 / 医院新设专科词的 Few-Shot 热适配：5–16 条脱敏示范 → 与《国家通用手语常用词表》对齐的 `canonical_gloss`、方言别名、原型网络摘要、视角/速度增强计划、零推理延迟 LoRA（ΔW=B·A）配置、预计耗时。
- **输入**：`term_name`、`region_dialect`、`sample_count`（5–16）、`gesture_description`、`nmf_notes`。
- **输出**：`canonical_gloss / dialect_aliases[] / prototype_summary / augmentation_plan[] / lora_config{rank,alpha,trainable_param_ratio,target_modules,merge_zero_latency,merge_formula} / estimated_minutes`，另附 `intent / confidence`。
- **类别（11）**：`registration / insurance_pool / insurance_remote / chronic_application / disability_renewal / two_subsidies / amoxicillin / blood_pressure / glycated_hb / fasting_blood / general`。例：`挂号（粤语区自然打法）→ 挂号-取号`、`医保统筹（川渝地方变体）→ 医保-国家报销`。
- **训练**：1,320 条、1,056 / 132 / 132、hidden 64、70 epoch、**测试 100%**。
- **调用**：`model_runtime.predict_dialect(payload)` 或 `predict("dialect_fewshot_adapter", payload)`。

### 3.7 `privacy_pia_compliance_ai.pt` — 隐私与合规评估服务（`privacy_pia_compliance_ai`）

- **作用**：对单次窗口交互的脱敏摘要做《个人信息保护法》第 28 条 / GB/T 40660-2021 合规核验：识别 PII 泄漏风险（`zero_retention_verified` 是否通过）、研判是否涉及手术知情同意 / 急救抢救 / 司法调解 / 大额财产公证等高危场景，自动给出是否呼叫持证真人手语译员的裁决与 PIA 审计摘要。
- **输入**：`session_summary`、`disk_audit{zero_retention_verified}`、`consent_signed`、`validation_failures`。
- **输出**：`pia_compliant / pii_leak_risk(none|low|high) / escalate_to_human_interpreter / escalation_reason / audit_recommendations[] / retention_note` + `confidence`。
- **类别（2）**：`normal` / `escalate`。规则：`HIGH_RISK` 关键词（手术、知情同意、急救、抢救、司法、调解、公证、遗嘱、大额）、`validation_failures>=2`、模型 escalate → 真人译员兜底；`pii_leak_risk` 看 `zero_retention_verified`；`pia_compliant = consent_signed and pii_leak_risk=='none'`。
- **训练**：1,480 条、1,184 / 148 / 148、hidden 64、50 epoch、**测试 100%**。
- **调用**：`model_runtime.predict_privacy(payload)` 或 `predict("privacy_pia_compliance_ai", payload)`。

---

## 4. 统一调用方式

```python
import sys
sys.path.insert(0, r"model")        # 或绝对路径 ...\sign-lan-con-hearts\model
import model_runtime as rt

out = rt.predict_sign_nmf({
    "gloss_sequence": ["降压药", "我", "吃", "过"],
    "nmf_features": {"brow_raise": 0.12, "brow_furrow": 0.08,
                     "head_shake": 0.05, "head_nod": 0.78, "lip_tension": 0.22},
    "scene": "hospital", "dialect_hints": [],
})
print(out["normalized_chinese"], out["polarity"])   # 我吃过降压药。 statement

# 统一入口（model_id 必须等于 api.json ai_services 的 key）：
out2 = rt.predict("triage_policy_copilot", {"mode": "hospital_triage", "user_input": "我胸闷两天了",
                                             "pain_parts": ["胸口"], "pain_level": 4,
                                             "submitted_docs": []})
print(out2["recommended_department"])               # 心血管内科（胸痛优先分诊）

print(rt.MODEL_FILES)  # 7 个文件的短名→文件名映射
```

视觉模型仍走 `realtime_sign_language.py`（`python realtime_sign_language.py` 默认摄像头 0；`--source 1` 或 `--source a.mp4`；`q/Esc` 退出，`r` 清屏，`Backspace` 删字）。它内部用 `torch.jit.load(io.BytesIO(...))` 加载并调用 `model_runtime.MODEL_FILES["sign_language_vision"]` 的同一文件。

## 5. 训练数据与评估摘要

6 个文本模型共用 `arch = hashed_char_mlp_v1`：输入 1024 维 L2 归一化「字 unigram + 字 bigram」哈希特征（`zlib.crc32(bucket) % 1024`，log1p 后 L2），`Linear(1024,H) → ReLU → Linear(H,C)`，`H=96`（anti/dialect/privacy=64），AdamW，70 epoch（privacy 50），按验证集选最佳。合成语料由 `api.json` 的 `training_guide` 输入/输出契约 + `app/domain_data.py` 的 4 条 UPLINK_DEMO_PRESETS 与 6 条 STAFF_QUICK_TEMPLATES 生成（同分布留出）。

| 模型 | n_total | train / val / test | hidden | test_acc |
|---|---:|---|---:|---:|
| sign_nmf_translator | 4,504 | 3,603 / 450 / 451 | 96 | 100.00% |
| medical_gov_gloss_engine | 840 | 672 / 84 / 84 | 96 | 100.00% |
| anti_hallucination_auditor | 586 | 468 / 58 / 60 | 64 | 96.67% |
| triage_policy_copilot | 2,135 | 1,708 / 213 / 214 | 96 | 100.00% |
| dialect_fewshot_adapter | 1,320 | 1,056 / 132 / 132 | 64 | 100.00% |
| privacy_pia_compliance_ai | 1,480 | 1,184 / 148 / 148 | 64 | 100.00% |
| sign_language_vision (MobileNetV3-Small) | 10,873 图 | 8,697 / 1,088 / 1,088 | — | 99.26% (1,080/1,088) |

以上 6 个文本模型训练耗时合计约 11.5 s（CPU），检查点里的 `metrics` dict 原样保存了上述数字；`val_acc` 为快照：sign 1.0、gloss 1.0、anti .9655、triage 1.0、dialect 1.0、privacy 1.0。

**能力边界**（模型用途说明的一部分）：6 个文本模型是在 `api.json` 字段契约与领域样例上训练的分类 / 结构化解码模型，能覆盖上面的 class 集与同分布说法；超出这 9/8/2/12/11/2 个类的自由文本、多轮对话、超长公文不保证正确，接口返回 `confidence` 请当相对把握度。视觉模型只识别静态手语字母 A–Z，不做连续词句翻译。

## 6. 测试

```powershell
python model/test_all_models.py
# RESULT 91/91 passed in 0.7s   (exit 0)
```

分组：test_vision 7；test_sign_nmf_translator 8；test_gloss_engine 31；test_anti_hallucination 8；test_triage_policy 25；test_dialect 8；test_privacy 4。
覆盖：文件存在、TorchScript 加载 / labels / forward 形状 / softmax / 参数；4 条 UPLINK demo 的 normalized_chinese + polarity 精确匹配；6 条 staff 模板的 intent 与 gloss token / nmf_timeline / structured_card 契约；6 条 safe 与 1 条漏否定/漏剂量的 blocked 检查；12 条 triage 的 intent + checklist；4 条方言映射；4 条 privacy 决策。

## 7. 模型文件校验（SHA-256）

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| sign_language_mobilenet_v3_small.pt | 6,483,834 | `3E4DAA062D3072F21EDB5D7C2D8E0D20FC67A6EC555C826BCC5EEC10B69B9EDC` |
| sign_nmf_translator.pt | 402,077 | `9EC137BE674FFD7977C84B363612E3A82070E6041DBB1D7573E6FBFDAFCEEB8D` |
| medical_gov_gloss_engine.pt | 400,733 | `CF0E2DD5F2707813C4457584120B720AC1EAEED220CE94F5885EE7B4A7608E1E` |
| anti_hallucination_auditor.pt | 265,629 | `7B497F73EFF4FC7BE992B97A49A17DC8FF3D679EADF9598CC37F23287D7BDA0C` |
| triage_policy_copilot.pt | 401,181 | `A5A1881D7EBCAFCA7964138DDB08933431960F6F29F97C9D00CE81B990CC6157` |
| dialect_fewshot_adapter.pt | 268,637 | `D98CA36A93017A3F60FA1B223F7E519E1C8C6A1EE672F10ACF78DC67BFA067CD` |
| privacy_pia_compliance_ai.pt | 265,629 | `D6FE6F14E7C8A2577C8493A8187E4B52A427089BAAE284590345E2A505D9DA45` |

依赖：Python 3.13 + torch 2.15.0+cpu + numpy（验证环境）；无网络、无 GPU 依赖。训练用临时脚本和中间数据已按前一轮要求删除，本目录只保留模型、测试和说明。

## 8. 软件接入

- `app/local_model_bridge.py`：把 `api.json -> ai_services` 的 6 个 key 映射到本目录同名 `.pt`；`predict_local_model(service_id, payload)` 动态加载 `model_runtime.py` 执行推理。`is_local_model_available()` 供 bootstrap / 桌面状态栏 / 配置页显示「本地模型」。
- `app/ollama_client.py::invoke_ollama_service`：已签知情同意且未配置 Ollama endpoint/model（或处于离线模式）时直接返回 `mode: "local_model"`、`mode_notice: "已通过本地成品模型 xxx.pt 推理"`，数据字段与 api.json 契约完全一致；Ollama 请求失败时若本地模型可用，自动改走 `local_model_fallback`。未同意授权仍返回 `simulation_fallback`（隐私门控不变）；原有 `offline_edge_engine` / `ollama_live` 路径保留。
- `app/server.py`：`/api/bootstrap` 的每个 service 增加 `local_model_available` / `local_model_file`；新增 `POST /api/ai/vision-recognize`，请求 `{"image": "data:image/jpeg;base64,..."}`，返回 `{"ok": true, "data": {"label": "A", "confidence": 0.99, "top3": [...], "model": "sign_language_mobilenet_v3_small.pt", "input_size": 128}}`（`app/vision_recognizer.py` 负责字节→PIL 128×128→TorchScript）。译文校验的本地模型结论同样进入原来的否定词 / 槽位闸门。
- 网页 `web/index.html` + `web/app.js`：双向手语工作台新增「实时手语字母识别 · MobileNetV3」条（`#vision-letter` / `#vision-conf` / `#vision-status`）；点「开启摄像头预览」后每 800 ms 取 `hidden-camera-video` 当前帧（canvas 缩 128×128 JPEG dataURL）调 `/api/ai/vision-recognize` 更新字母和置信度。`modeLabel/updateServiceModePill` 增加「本地模型 / 本地模型回退」。
- 桌面 `desktop_app/main_window.py`、`desktop_app/components.py`、`desktop_app/pages/page_ollama_config.py`：服务状态模式表增加 `local_model`（「本地模型」success），配置页在无 Ollama 配置时显示「本地模型已就绪」。
- `build_exe.ps1` 已加 `--add-data model;model`，`指语连心.exe` 重打包后内置 7 个 .pt + model_runtime.py。
- 验收：`python -m pytest -q`（25 项原测试 + 新增 `tests/test_local_model_integration.py` 全过）；`python model/test_all_models.py` → `RESULT 91/91 passed`。
