from typing import Any, Dict, List

# 垂域 GraphRAG 医疗 & 政务术语知识图谱（示例精选，支持扩展）
GRAPHRAG_TERMS: List[Dict[str, Any]] = [
    {
        "term": "阿莫西林克拉维酸钾",
        "domain": "hospital",
        "category": "抗生素药品",
        "gloss": "药-消炎-阿莫西林(指拼)",
        "finger_spell": True,
        "risk_level": "high",
        "contraindication": "青霉素过敏禁用",
        "plain_explain": "一种消炎药，对青霉素过敏的人绝对不能吃",
    },
    {
        "term": "降压药",
        "domain": "hospital",
        "category": "慢病药品",
        "gloss": "血压-降低-药",
        "finger_spell": False,
        "risk_level": "medium",
        "contraindication": "不可擅自停药或加倍服用",
        "plain_explain": "控制高血压的药物，需要按时按量服用",
    },
    {
        "term": "糖化血红蛋白",
        "domain": "hospital",
        "category": "检验项目",
        "gloss": "抽血-检查-血糖-三个月平均",
        "finger_spell": True,
        "risk_level": "low",
        "contraindication": "一般无需严格空腹，若同查空腹血糖则需空腹8小时",
        "plain_explain": "抽血检查近3个月的平均血糖水平",
    },
    {
        "term": "空腹抽血",
        "domain": "hospital",
        "category": "检查要求",
        "gloss": "肚子-空-不吃饭-抽血",
        "finger_spell": False,
        "risk_level": "medium",
        "contraindication": "检查前8-12小时禁食，可少量饮白开水",
        "plain_explain": "抽血前不要吃早饭，可以喝几口白开水",
    },
    {
        "term": "医保异地备案",
        "domain": "government",
        "category": "医保政务",
        "gloss": "医保卡-外地-看病-提前登记",
        "finger_spell": False,
        "risk_level": "medium",
        "contraindication": "需提供身份证、医保电子凭证与异地居住/转诊证明",
        "plain_explain": "去外地医院看病报销前，先在手机或窗口登记备案",
    },
    {
        "term": "门诊慢特病申报",
        "domain": "government",
        "category": "医保政务",
        "gloss": "慢性病-看病-报销-申请",
        "finger_spell": False,
        "risk_level": "medium",
        "contraindication": "需近一年二级及以上医院诊断证明与病历复印件",
        "plain_explain": "高血压、糖尿病等慢性病门诊拿药报销资格申请",
    },
    {
        "term": "残疾人证换领",
        "domain": "government",
        "category": "残联政务",
        "gloss": "残疾证-到期-换新",
        "finger_spell": False,
        "risk_level": "low",
        "contraindication": "需带原残疾人证、身份证、2寸白底照片2张",
        "plain_explain": "旧的残疾人证到期或损坏，来窗口免费换新证",
    },
    {
        "term": "两项补贴",
        "domain": "government",
        "category": "民政残联",
        "gloss": "困难-护理-两笔-补助钱",
        "finger_spell": False,
        "risk_level": "medium",
        "contraindication": "困难残疾人生活补贴与重度残疾人护理补贴",
        "plain_explain": "发给困难和重度残疾人朋友的每月生活和护理补贴",
    },
]

# 500句高频本地语义缓存代表条目（命中即压至 ~200ms）
SEMANTIC_CACHE: Dict[str, Dict[str, Any]] = {
    "请出示医保卡": {
        "gloss_tokens": [
            {
                "gloss": "请",
                "duration_ms": 220,
                "coarticulation_ms": 150,
                "finger_spell": False,
                "nmf_expression": "礼貌微笑",
            },
            {
                "gloss": "医保卡",
                "duration_ms": 380,
                "coarticulation_ms": 180,
                "finger_spell": False,
                "nmf_expression": "视线引导",
            },
            {
                "gloss": "拿出来",
                "duration_ms": 300,
                "coarticulation_ms": 160,
                "finger_spell": False,
                "nmf_expression": "手势指向读卡器",
            },
        ],
        "card_title": "请出示医保卡 / 电子凭证",
        "cache_hit": True,
    },
    "空腹抽血在二楼": {
        "gloss_tokens": [
            {
                "gloss": "不吃饭",
                "duration_ms": 340,
                "coarticulation_ms": 170,
                "finger_spell": False,
                "nmf_expression": "轻微摇头强调",
            },
            {
                "gloss": "抽血",
                "duration_ms": 360,
                "coarticulation_ms": 180,
                "finger_spell": False,
                "nmf_expression": "平稳陈述",
            },
            {
                "gloss": "二楼",
                "duration_ms": 280,
                "coarticulation_ms": 160,
                "finger_spell": False,
                "nmf_expression": "扬眉提示方向",
            },
        ],
        "card_title": "检查指引：二楼检验科（需空腹）",
        "cache_hit": True,
    },
    "阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用": {
        "gloss_tokens": [
            {
                "gloss": "阿莫西林克拉维酸钾",
                "duration_ms": 520,
                "coarticulation_ms": 200,
                "finger_spell": True,
                "nmf_expression": "口型清晰+慢速拼打",
            },
            {
                "gloss": "吃饭-之后",
                "duration_ms": 320,
                "coarticulation_ms": 170,
                "finger_spell": False,
                "nmf_expression": "平稳陈述",
            },
            {
                "gloss": "吃药",
                "duration_ms": 280,
                "coarticulation_ms": 160,
                "finger_spell": False,
                "nmf_expression": "口型同步",
            },
            {
                "gloss": "一次-两片",
                "duration_ms": 340,
                "coarticulation_ms": 180,
                "finger_spell": False,
                "nmf_expression": "眼神强调数字",
            },
            {
                "gloss": "青霉素-过敏",
                "duration_ms": 380,
                "coarticulation_ms": 190,
                "finger_spell": False,
                "nmf_expression": "皱眉警示",
            },
            {
                "gloss": "绝对-禁止-吃",
                "duration_ms": 420,
                "coarticulation_ms": 210,
                "finger_spell": False,
                "nmf_expression": "强烈摇头+皱眉否定",
            },
        ],
        "card_title": "处方用药安全核验单",
        "cache_hit": True,
    },
}

# 上行预设：对应同手势、异表情
UPLINK_DEMO_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "same_gesture_statement",
        "label": "同手势 · 平静陈述",
        "scene": "hospital",
        "gloss_sequence": ["降压药", "我", "吃", "过"],
        "nmf_features": {
            "brow_raise": 0.12,
            "brow_furrow": 0.08,
            "head_shake": 0.05,
            "head_nod": 0.78,
            "lip_tension": 0.22,
        },
        "expected_chinese": "我吃过降压药。",
        "expected_polarity": "statement",
    },
    {
        "id": "same_gesture_neg_question",
        "label": "同手势 · 皱眉摇头疑问",
        "scene": "hospital",
        "gloss_sequence": ["降压药", "我", "吃", "过"],
        "nmf_features": {
            "brow_raise": 0.86,
            "brow_furrow": 0.89,
            "head_shake": 0.92,
            "head_nod": 0.04,
            "lip_tension": 0.68,
        },
        "expected_chinese": "我没吃过降压药？",
        "expected_polarity": "urgent_question",
    },
    {
        "id": "hospital_chest_pain",
        "label": "就医挂号：胸闷发热两天询问挂什么科",
        "scene": "hospital",
        "gloss_sequence": ["胸口", "闷", "发烧", "两天", "挂号", "哪个科室"],
        "nmf_features": {
            "brow_raise": 0.81,
            "brow_furrow": 0.64,
            "head_shake": 0.11,
            "head_nod": 0.10,
            "lip_tension": 0.59,
        },
        "expected_chinese": "我胸口闷、发烧两天了，请问应该挂哪个科室？",
        "expected_polarity": "question",
    },
    {
        "id": "gov_medicare_record",
        "label": "政务办事：咨询医保异地备案需要什么材料",
        "scene": "government",
        "gloss_sequence": ["医保卡", "外地", "看病", "备案", "材料", "什么"],
        "nmf_features": {
            "brow_raise": 0.79,
            "brow_furrow": 0.24,
            "head_shake": 0.09,
            "head_nod": 0.15,
            "lip_tension": 0.35,
        },
        "expected_chinese": "请问办理医保异地就医备案需要准备哪些材料？",
        "expected_polarity": "question",
    },
]

UPLINK_DEMO_PRESETS.append(
    dict(
        UPLINK_DEMO_PRESETS[1],
        id="extension",
        label="扩展句 · 现在吃",
        gloss_sequence=["降压药", "我", "吃", "过", "现在", "吃"],
        expected_chinese="我没吃过降压药，现在需要吃吗？",
    )
)

# 下行高频快捷话术模板
STAFF_QUICK_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "med_amox",
        "scene": "hospital",
        "title": "发药医嘱（含过敏禁忌）",
        "text": "阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用",
    },
    {
        "id": "med_fasting",
        "scene": "hospital",
        "title": "检查空腹提醒",
        "text": "明天早上空腹抽血查糖化血红蛋白，请不要吃早饭，在二楼检验科抽血",
    },
    {
        "id": "med_allergy_ask",
        "scene": "hospital",
        "title": "诊室过敏史询问",
        "text": "您对青霉素不过敏吧？每天早晚饭后各吃两粒降压药",
    },
    {
        "id": "gov_medicare",
        "scene": "government",
        "title": "医保异地备案告知",
        "text": "医保异地备案需要身份证和医保电子凭证，线上提交后两个工作日内审核生效",
    },
    {
        "id": "gov_cert_renew",
        "scene": "government",
        "title": "残疾人证换领补件",
        "text": "残疾人证换领目前缺少两寸白底照片两张，请补齐后十个工作日内免费领证",
    },
    {
        "id": "high_risk_surgery",
        "scene": "hospital",
        "title": "手术知情同意 · 需人工",
        "text": "接下来的微创手术存在麻醉与出血风险，需要您签署手术知情同意书",
    },
]

# 默认预置的地方手语方言 Few-Shot 词库（运行时可热添加）
DIALECT_REGISTRY: List[Dict[str, Any]] = [
    {
        "id": "dl_001",
        "term_name": "挂号（粤语区自然打法）",
        "region_dialect": "华南 / 粤语区自然手语",
        "canonical_gloss": "挂号-取号",
        "sample_count": 6,
        "method": "内置映射示例",
        "latency_overhead_ms": 0.0,
        "status": "示例 · 未审核",
    },
    {
        "id": "dl_002",
        "term_name": "医保统筹（川渝地方变体）",
        "region_dialect": "西南 / 川渝地方手语",
        "canonical_gloss": "医保-国家报销",
        "sample_count": 8,
        "method": "内置映射示例",
        "latency_overhead_ms": 0.0,
        "status": "示例 · 未审核",
    },
]


def retrieve_graphrag_terms(text: str) -> List[Dict[str, Any]]:
    hits = []
    for item in GRAPHRAG_TERMS:
        if item["term"] in text or any(k in text for k in item["term"].split()):
            hits.append(item)
    return hits
