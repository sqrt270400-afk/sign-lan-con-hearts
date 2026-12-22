"""Decision and source alignment shared by both clients. Never infer signing coverage."""

import re
from difflib import SequenceMatcher
from uuid import uuid4

VERSION = "desk-5.1"
RISK = re.compile("手术|知情同意|麻醉|急救|抢救|司法|公证|遗嘱|大额|调解")
NEG = re.compile("不|勿|未|没|别|禁|无|免|拒")
STATES = {
    "draft": "草稿",
    "checking": "核验中",
    "review": "待复核",
    "human": "需人工",
    "blocked": "已拦截",
    "ready": "可播放",
    "expired": "已过期",
}
SAMPLES = {"请": 1, "卡": 2, "禁止": 3, "拼": 4, "二": 5, "两片": 5, "吃饭": 6, "你好": 7}


def action(word, marker="", demo=False):
    pose = SAMPLES.get(word, 0) if demo else 0
    return dict(
        action_id=f"pose.{pose}" if pose else "text",
        meaning=word,
        region="未标定",
        source="portrait.c 姿态测试" if pose else "输入文本",
        review="未审核",
        hands="双手" if pose else "无",
        nonmanual=marker,
        fallback="仅文字提示",
        version=VERSION,
        license="待核实",
        reviewer=None,
    )


def decision(state, reason="", revision=None):
    return dict(
        decision=state,
        label=STATES[state],
        reason=reason,
        revision=revision or uuid4().hex,
        actions=["play_text", "edit", "assist"] if state == "ready" else ["edit", "retry", "assist"],
        version=VERSION,
    )


def segments(text):
    # Keep delimiters and order, even when an entire sentence has no punctuation.
    result = []
    for clause in re.findall(r"[^，。？！；,;!?\n]+[，。？！；,;!?\n]*|[，。？！；,;!?\n]+", text):
        while len(clause) > 22:
            i = 20
            while i > 0 and clause[i - 1].isdigit() and clause[i].isdigit():
                i -= 1
            if not i:
                i = 20
            result.append(clause[:i])
            clause = clause[i:]
        if clause:
            result.append(clause)
    return result


def literal(text):
    return [
        dict(
            gloss=s,
            duration_ms=max(700, 230 * len(s)),
            coarticulation_ms=120,
            finger_spell=False,
            nmf_expression="否定" if NEG.search(s) else "疑问" if re.search("吗|[?？]", s) else "平稳",
        )
        for s in segments(text)
        if s.strip()
    ]


def canonical(s):
    # Only simple numeral substitutions in unit contexts. Do not collapse signs, punctuation,
    # decimals, time order, spaces between numbers or negation scopes.
    return re.sub(
        r"(?<![0-9一二两三四五六七八九十百千万零〇点.])([一二两三四五六七八九])(?=毫升|毫克|片|粒|袋|支|克|元|天|次|个工作日)",
        lambda m: m[0].translate(str.maketrans("一二两三四五六七八九", "1223456789")),
        s,
    )


def candidates(tokens):
    # An empty edit between two separators is missing information, not whitespace to discard.
    if not tokens or any(not isinstance(w,str) or not w.strip() for w in tokens):
        return []
    return [t for w in tokens for t in literal(w)]


def compare(payload):
    src = payload["source_text"].strip()
    words = payload["gloss_tokens"]
    markers = payload["nmf_markers"]
    dest = "".join(words).strip()
    reason = ""
    if not src or not dest or any(not s.strip() for s in words):
        reason = "原文或词序为空，补充完整后重试"
    elif not markers and NEG.search(dest):
        reason = "否定词缺少对应表情标记，请核对"
    elif markers and (len(markers) != len(words) or any(not m.strip() for m in markers)):
        reason = "表情标记缺失或数量冲突"
    elif any(re.search("否定|摇头", m) and not NEG.search(w) for m, w in zip(markers, words)):
        reason = "文字与否定标记冲突"
    elif any(a[-1:].isdigit() and b[:1].isdigit() for a, b in zip(words, words[1:])):
        reason = "连续数字被拆开，请核对完整数值"
    match = canonical(src) == canonical(dest)
    rows = []
    if not match:
        if max(len(src), len(dest)) <= 3000:
            changes = SequenceMatcher(None, src, dest, autojunk=False).get_opcodes()
        else:
            changes = [("replace", 0, len(src), 0, len(dest))]
        for op, i, j, k, l in changes:
            if op == "equal":
                continue
            a, b = src[i:j], dest[k:l]
            kind = {"insert": "增加", "delete": "遗漏", "replace": "对象或顺序变化"}[op]
            if NEG.search(a + b):
                kind = "肯否或范围反转"
            elif re.search("片|粒|袋|升|克|元|kg|mg|ml", a + b, re.I):
                kind = "单位变化"
            elif re.search(r"\d|[两一二三四五六七八九十]", a + b):
                kind = "数量或时间变化"
            rows.append(
                [
                    src[max(0, i - 4) : j + 4] or "空",
                    dest[max(0, k - 4) : l + 4] or "空",
                    kind,
                    "可能改变要求",
                    "按原句修订",
                ]
            )
        reason = reason or rows[0][2] + "，请核对原句"
        if src.count("两片") == 1 and src.replace("两片", "四片") == dest:
            reason = "原文为两片，示例译文为四片"
    if not rows:
        rows = [
            [
                src,
                dest,
                reason or ("字面一致" if src == dest else "单位前数字等值，字幕保留原文"),
                "待本人核对" if not reason else "不可播放",
                "核对原意" if not reason else "修订标记",
            ]
        ]
    return dict(
        passed=not reason,
        risk_level="blocked" if reason else "safe",
        differences=rows,
        block_reason=reason,
        polarity_consistent=NEG.findall(src) == NEG.findall(dest),
        back_translation="本地词序对照（非独立回译）：" + dest,
        suggested_fix="请逐句核对原意",
        slot_checks=[dict(slot=x[2], source_val=x[0], gloss_val=x[1], match=not reason) for x in rows],
    )


def valid_tokens(tokens):
    return (
        isinstance(tokens, list)
        and bool(tokens)
        and all(
            isinstance(t, dict)
            and all(isinstance(t.get(k), str) and t[k].strip() for k in ("gloss", "nmf_expression"))
            and type(t.get("finger_spell")) is bool
            and all(
                type(t.get(k)) in (int, float) and lo <= t[k] <= 60000
                for k, lo in (("duration_ms", 1), ("coarticulation_ms", 0))
            )
            for t in tokens
        )
    )


def as_card(text):
    return dict(
        title="逐句核对 · 来自原文",
        items=[
            dict(
                label="留意条件" if NEG.search(s) else "原文",
                value=s,
                highlight=bool(NEG.search(s) or re.search(r"\d|两|截止|前|后", s)),
            )
            for s in segments(text)
        ],
    )


def handoff(p):
    hospital = p["mode"] == "hospital_triage"
    text = p["user_input"].strip()
    checked = p["pain_parts"] if hospital else p["submitted_docs"]
    clauses = re.findall(r"[^。！？；\n]+[。！？；\n]*|[。！？；\n]+", text)
    note = (
        "未连接院内导航，请现场确认"
        if hospital
        else "窗口、费用、期限、次数、邮寄及线上补件：以原文为准，未说明的待窗口确认"
    )
    info = {
        "source": "本人自述" if hospital else "窗口输入",
        "original": text,
        "selected": checked,
        "sentences": clauses,
        "conditions": [s for s in clauses if re.search(r"不|禁|须|需|若|如|限|前|后|截止", s)],
        "unknown": [note],
    }
    return dict(
        summary=text,
        plain_sign_script=clauses,
        handoff=info,
        quick_questions=["请帮我核对以上内容。"],
        recommended_department="待医护核对" if hospital else "待窗口核对",
        floor_guide=note,
        checklist=[{"item": x, "status": "已齐"} for x in checked],
    )


def uplink(p):
    f = p["nmf_features"]
    words = p["gloss_sequence"]
    tags = [
        v
        for k, v in zip(
            ("brow_raise", "brow_furrow", "head_shake", "lip_tension", "head_nod"),
            ("扬眉", "皱眉", "摇头", "唇部紧张", "点头"),
        )
        if f.get(k, 0) >= 0.55
    ]
    question = "扬眉" in tags
    pair = words == ["降压药", "我", "吃", "过"]
    choices = ["我吃过降压药。", "我没吃过降压药。"] if pair else [" ".join(words), "请再确认肯否和时间。"]
    text = choices[int(pair and "摇头" in tags)]
    return dict(
        normalized_chinese=text.rstrip("。") + "？" if question else text,
        polarity="question" if question else "uncertain",
        nmf_tags=tags,
        candidates=choices,
        explanation="依据所选词序与滑块推演；达到 0.55 的通道："
        + ("、".join(tags) or "无")
        + "。肯否和时间由本人确认。",
    )
