"""Private on-device assistant. No network, config, clipboard, file logs or business writes."""
import re
import sys
import threading
from dataclasses import dataclass
from functools import lru_cache
from app.config_manager import get_bundle_root

# Single source for the model instructions, UI choices and later training documentation.
@dataclass(frozen=True)
class Task:
    title: str
    prompt: str
    example: str
    metric: str

TASKS = {
    "ask": Task("自由问答","直接回答用户的问题。先说结论，必要时用一个具体例子。允许自然追问。","我听不清窗口广播，怎样礼貌地请对方写下来？","盲评相关性、事实正确率、追问指代准确率"),
    "clarify": Task("歧义探针","找出最容易误解的指代、时间或数量。只问一句最有用的澄清问题，不猜答案。","他说下周去那边找他领材料，哪一点最值得先问清？","命中人工标注的待补槽位，未确认事实新增率"),
    "plain": Task("短句分屏","将原文改成适合小屏逐行阅读的短句，每行一件事，保留数字、单位、条件、否定，不加解释。","周五下午三点前请带两份原件，不需要复印件。","逐句覆盖率、数字与否定保真率、行长"),
    "reverse": Task("换位复述","用接收者的第一人称复述原意，结尾请对方确认。不要替人承诺或假定双方同意。","请在二号窗口等候，不要排一号窗口。","视角转换准确率、主客体颠倒率、确认句覆盖"),
    "rehearse": Task("窗口彩排","扮演用户指定的对话对象，模拟下一轮，只说一句自然的提问，等用户答。不要编造办理要求。","我想练习向车站工作人员问路，你来扮演工作人员。","单轮问题比例、角色一致性、虚构规定率"),
    "dialect": Task("方言桥接","针对方言给出可能的普通话意思，标明不确定处，再给一句向本人求证的问题。不要声称某个手势是标准手语。","广东话里“唔该”是什么意思？不同语境怎么确认？","含义候选召回、地域误判率、求证句有效率"),
    "compare": Task("双句找差","对比用户给出的原句和转述，只说含义发生变化的地方，特别看数字、期限、否定和人物。不得宣布已核验通过。","原句：明天不用带两张照片。转述：明天要带两张照片。","差异定位 F1、关键变化漏报率、误报率"),
    "reply": Task("回应卡片","根据情境，为沟通者拟三句短回复：确认、请重说、补充问题。每行一句，避免替对方做决定。","对方说需要换个时间再来，我还没有听清具体时间。","三类意图完整率、可直接使用率、越俎代庖率"),
}
GUIDES = {
    "overview": ("ask","我想用文字和别人交流，怎么开始？"),
    "uplink-sign": ("clarify","对方只写了“明天，带，卡”，怎么问清楚是哪一种卡？"),
    "downlink-asr": ("plain","请把这句话拆成两行：先到二楼登记，然后回一楼等候。"),
    "avatar-stage": ("reverse","我看到的字幕是“今天暂时不用提交”，怎么复述给对方确认？"),
    "medical-triage": ("reply","我在排队，听不清叫号，请帮我写三句沟通用语。"),
    "gov-plain": ("rehearse","我想练习咨询补办证件，请你扮演窗口工作人员。"),
    "anti-hallucination": ("compare","原句：周一前不用交。转述：周一前必须交。"),
    "dialect-studio": ("dialect","粤语里“等阵先”是什么意思？我该怎么确认？"),
    "privacy-audit": ("ask","我给别人看手机之前，怎么遮住个人信息？"),
    "ollama-config": ("ask","请用通俗的话解释本地推理和联网推理的区别。"),
}
SYSTEM = "你是中文AI助手，名叫指语助手。你没有真实姓名、身体或年龄。用简洁、友善的中文，控制在120字内。不要编造事实。不提供诊断、用药或审批结论。不确定时请用户找现场人员确认。"
# Synthetic exemplars teach the response format, not the answers to the UI examples.
SHOTS={
 "ask": ("听不见通知怎么办？","可以向工作人员出示这句话：“您好，我听不见通知，请把通知的内容写给我看，谢谢。”"),
 "plain": ("下午两点先取号，再去楼上等候，不要进大厅。","下午两点先取号。\n再去楼上等候。\n不要进大厅。"),
 "reverse": ("请明天去三楼办理，不用交照片。","我的理解是，我明天去三楼办理，不用交照片。是这样吗？"),
 "clarify": ("他说一会儿在门口见。","你说的“一会儿”是几点？"),
 "rehearse": ("我想练习在图书馆借书，你是管理员。","您好，请问您要借哪本书？"),
 "compare": ("原句：九点开门。转述：十点开门。","原句是“九点”，转述是“十点”，开门时间不同，请向本人核对。"),
 "dialect": ("粤语的“听日”指哪天？","可能指明天。可以问：“你是说明天吗？”"),
 "reply": ("我听不清要去的地址。","确认：您说的是这个地址吗？\n请重说：麻烦再说一次地址。\n补充：能把地址写给我看吗？"),
}

# Context cues, not certified sign-language equivalents. Ask for confirmation rather than
# presenting a guess from the small model as an authoritative dialect translation.
GLOSSARY={
    '唔该':('请、劳驾；也可用于致谢','您是想请我帮忙，还是在道谢？'),
    '等阵先':('先等一下','大概还要等多久？'),
    '听日':('明天','您说的是明天吗？'),
    '而家':('现在','您说的是现在吗？'),
    '唔使':('不用、不必','您的意思是不需要吗？'),
}

def first_question(text):
    return next((v.strip() for v in re.findall(r'[^。！？!?\n]+[?？]',text) if 4<len(v)<70),'')

# Only carry a request across clearly related follow-ups, never an arbitrary short turn.
_KIND = re.compile(r'(?:哪一?[种类张份件本]|什么类型的|什么样的|什么(?=卡|材料|证件|文件|表格))([\u4e00-\u9fff]{1,8}?)(?=[呢呀啊吗]?(?:[？?，,。！!；;”」\s]|$))')
_ROLE = re.compile(r'(?:(?:对方|他|她|我)?是)?(?:患者|病人|对方|家属|医生|护士|老师|同学|本人|工作人员|办事人|申请人|来访者)')
_PERSON_QUERY = re.compile(r'哪位|谁|哪个人|哪一位|什么人|叫什么名字')
_KIND_QUERY = re.compile(r'哪一?[种类张份件本]|什么|名称|全名|具体是|怎么称呼')


def clarification_context(question,history):
    """Return the user request, its explicit object and an optional follow-up detail."""
    focus = _KIND.search(question)
    if focus:
        return question,focus[1],''
    detail = question.strip(' \n，。！!？?')
    role = _ROLE.fullmatch(detail)
    for prior,_ in reversed(history[-3:]):
        match = _KIND.search(prior)
        if match and not guard(prior):
            target = match[1]
            if role:
                return prior,target,detail
            # A proposed value (e.g. 医保卡) calls for confirmation, not another type question.
            if re.fullmatch(r'[\u4e00-\u9fff]{1,5}'+re.escape(target),detail.removeprefix('是')) and not re.search(
                    r'哪|什么|不|别|带|拿|需要|怎么|还是|或者|这|那|吗|几|要',detail):
                return prior,target,detail
            break
        if not _ROLE.fullmatch(prior.strip(' \n，。！!？?')):
            break
    return question,'',''


def clarify(question,answer,*,target='',detail='',previous=()):
    candidate=first_question(answer)
    if not target:
        target=clarification_context(question,())[1]
    if target:
        if detail and not _ROLE.fullmatch(detail):
            value=detail.removeprefix('是')
            return f'请问，您说的“{target}”是指{value}吗？','本地复述 · 请本人确认'
        # An explicit object outranks incidental pronouns such as the speaker of a quote.
        # Do not let a previous incorrect question become the new topic.
        if (target in candidate and _KIND_QUERY.search(candidate)
                and not _PERSON_QUERY.search(candidate) and not re.search('怎么问|如何问|哪一点',candidate)
                and candidate not in previous):
            return candidate,'模型生成 · 需本人确认'
        options = [
            f'请问，您说的“{target}”具体是哪一种？',
            f'能麻烦您把{target}的全名写下来吗？',
            f'请问，您指的{target}具体叫什么？',
        ]
        if detail or any(target in turn for turn in previous):
            options[0],options[1]=options[1],options[0]
        return next((s for s in options if s not in previous),options[0]),'本地澄清措辞 · 按原问题求证'
    if _ROLE.fullmatch(question.strip(' \n，。！!？?')) and (not candidate or _PERSON_QUERY.search(candidate)):
        return '您想向对方确认什么事？请把原话发给我。','本地提示 · 缺少待确认的原话'
    if candidate and candidate not in previous and not re.search('哪一点|怎么问',candidate):
        return candidate,'模型生成 · 需本人确认'
    cues=(('那边|那里|这边|此处','具体在哪个位置？'),
          ('过会|一会儿|等下|稍后|下周','具体是哪一天、几点？'),
          ('几份|一些|几个','确切数量是多少？'))
    for pattern,check in cues:
        found=re.search(pattern,question)
        if found:
            text=f'您说的“{found.group()}”，{check}'
            if text not in previous:
                return text,'本地歧义提示 · 建议向对方求证'
    return '请问您能把最重要的要求再写一遍吗？','本地澄清模板 · 需本人确认'


def dialect(question,answer):
    candidate=re.sub(r"^(?:可以问|可以这样问|请问)[：:]\s*", "", first_question(answer)).strip('“”"')
    for term,(meaning,check) in GLOSSARY.items():
        if term in question:
            use_ai=bool(candidate and any(x in candidate for x in re.split('[、；，]',meaning)) and '应该' not in candidate)
            return f'“{term}”可能表示：{meaning}。\n可以问：'+(candidate if use_ai else check), (
                '本地词条 + 模型追问 · 请本人确认' if use_ai else '本地参考词条与求证模板 · 非标准手语译法')
    if candidate:
        return '这个说法暂无可核对的本地词条。\n可以问：'+candidate,'模型拟问 · 不把猜测当译文'
    return '请对方用普通话写下这个说法，并补一句当时的上下文。','无匹配词条 · 本地求证模板'

def reply_cards(question,answer):
    slots=('确认','请重说','补充')
    topic=next((x for x in ('时间','地点','地址','材料','号码','窗口','费用','日期','路线','叫号') if x in question),'要求')
    lines=[f'我想确认一下您说的{topic}。','可以麻烦您再说一遍吗？',f'能把具体{topic}写给我看吗？']
    used=0
    for row in answer.splitlines():
        for i,label in enumerate(slots):
            m=re.match(r'\s*'+label+r'(?:问题)?[:：](.{3,48})$',row)
            if m and not set(anchors(m[1]))-set(anchors(question))-{'一','一次','一遍','一下'}:
                lines[i]=m[1]
                used+=1
    return '\n'.join(f'{k}：{v}' for k,v in zip(slots,lines)),(
        '模型生成 · 请核对' if used==3 else '模型草稿 + 本地模板补齐 · 请核对' if used else '格式不符 · 已用本地沟通模板')

def review(question, answer, task, *, target='', detail='', previous=()):
    """Keep a separate, auditable literal check; never issue a verification pass."""
    if task=='clarify':return clarify(question,answer,target=target,detail=detail,previous=previous)
    if task=='dialect':return dialect(question,answer)
    if task=='reply':return reply_cards(question,answer)
    status=note(question,answer,task)
    if task in ('plain','reverse'):
        missing=any(a not in answer for a in anchors(question))
        additions=set(anchors(answer))-set(anchors(question))
        if missing or additions or status.startswith('出现'):
            draft=re.sub(r'(?<=[，,；;。！？])\s*', '\n',question).strip()
            if task=='reverse':draft='我的理解是：“'+question+'”\n请问是这样吗？'
            return draft,"模型改动了关键词，已改用原文排版 · 请人工核对"
        if task=='reverse' and ('我' not in answer or not first_question(answer)):
            return '我理解的是：“'+question+'”\n请问我理解得对吗？','模型未形成复述确认句 · 已改用原文确认模板'
        if task=='plain' and '\n' not in answer:
            answer=re.sub(r'(?<=[，,；;。！？])\s*','\n',answer).strip()
    if task=='compare':
        pair=re.search(r'原句[:：](.+?)转述[:：](.+)',question,re.S)
        if pair:
            a,b=map(anchors,pair.groups())
            left='、'.join(x for x in a if x not in b)
            right='、'.join(x for x in b if x not in a)
            # Reject invented facts even when the model also found a real change.
            added=set(anchors(answer))-set(a)-set(b)
            if added:
                summary="仅原句有："+(left or "—")+"；仅转述有："+(right or "—")
                return summary+"。请对照两句原文。","模型新增关键词，已舍弃草稿 · 仅显示字面差异"
            if left or right:
                line="关键词仅见于  原句："+(left or '—')+"  /  转述："+(right or '—')
                return line+'\n模型草稿：'+answer,'首行为字面差异，不代表语义结论 · 请对照原句'
    return answer,status

WEIGHT="signlink-qwen2.5-q8_0.gguf"
ENGINE="Qwen2.5 · llama.cpp"
LIMIT=768
_model_lock=threading.Lock()
_generation=threading.Lock()
_ready=threading.Event()

def ready():
    return _ready.is_set()

def allowed(policy):
    return bool(policy.device_only or policy.consent_signed)

def anchors(text):
    return list(dict.fromkeys(re.findall(r"(?:[0-9０-９]+(?:[.:：/-][0-9０-９]+)*|[零一二三四五六七八九十百千万两]+)(?:个|份|人|次|张|元|楼|号|天|周|点|年|月|日|时|分|秒|件|克|片|毫升|mg|kg|ml|%)?|(?:星期|周)[一二三四五六日天]|不得|不要|不用|不必|不需要|不能|禁止|未|没有|无需|不可|必须|除非|如果|否则|仅限|之前|以后|截至|明天|今天|后天",text,re.I)))

def guard(text):
    return bool(re.search(r"诊断|剂量|加药|停药|处方|服药|吃[几多]少?[片粒]|用药|药量|手术同意|签署同意|急救|是否患|什么病|开药|能否获批|冒签",text))

def note(text,answer,task):
    if task not in ("plain","reverse","compare","reply"):
        return "模型生成 · 如需用于现场沟通，请先核对原文"
    keys=anchors(text)
    nums=set(re.findall(r"\d+(?:\.\d+)?",answer))-set(re.findall(r"\d+(?:\.\d+)?",text))
    if nums:return "出现原文外数字："+"、".join(sorted(nums)[:5])+"。请勿直接采用。"
    lost=[s for s in keys if s not in answer]
    if lost:return "需核对原文："+"、".join(lost[:6])+"。仅字面提醒。"
    return "请核对数字、条件与否定词 · 不代替译文校验"

def clean(s):
    return str(s).replace("<|","＜｜").replace("|>","｜＞").replace("\x00","")

@lru_cache(maxsize=1)
def _load():
    # Heavy imports live here; application startup never initializes the language model.
    folder=get_bundle_root()/"model"/"assistant"
    if not getattr(sys,"frozen",False):
        vendor=str(get_bundle_root()/"vendor")
        if vendor not in sys.path:sys.path.insert(0,vendor)
    from llama_cpp import Llama
    runtime=Llama(model_path=str(folder/WEIGHT),n_ctx=1536,n_batch=256,
                  n_threads=4,n_threads_batch=4,n_gpu_layers=0,verbose=False)
    if runtime.token_eos()!=151645 or runtime.tokenize(
            b"<|im_start|>",add_bos=False,special=True)!=[151644]:
        runtime.close()
        raise ValueError("Wrong Qwen tokenizer")
    # Release before the binding clears its ctypes function references on interpreter exit.
    import atexit
    def shutdown():
        with _generation:
            _ready.clear()
            runtime.close()
    atexit.register(shutdown)
    _ready.set()
    return runtime

def model():
    with _model_lock:
        return _load()

def warm():
    try:model()
    except Exception:pass  # ask() surfaces a recoverable, user-facing error on demand.

def prompt(tok,task,question,history):
    def chat(role,text):return f"<|im_start|>{role}\n{clean(text)}<|im_end|>\n"
    policy=SYSTEM+TASKS[task].prompt
    if task=='dialect':
        for term,(meaning,_) in GLOSSARY.items():
            if term in question:policy+=f'已知“{term}”可能表示{meaning}。只写求证问题。'
    system=chat('system',policy)
    q0,a0=SHOTS[task]
    system+=chat("user",q0)+chat("assistant",a0)
    tail=chat("user",question)+"<|im_start|>assistant\n"
    def encode(s):return tok.tokenize(s.encode("utf8"),add_bos=False,special=True)
    ids=encode(system+tail)
    if len(ids)>LIMIT:raise OverflowError("input")
    for q,a in reversed(history[-3:]):
        more=chat('user',q)+chat('assistant',a)+tail
        attempt=encode(system+more)
        if len(attempt)>LIMIT:break
        ids,tail=attempt,more
    return ids

def generate(task,question,history,on_text,cancelled,limit=160):
    """Greedy CPU decode. KV state is private to this request; only weights are reused."""
    if task not in TASKS or not question.strip():raise ValueError('empty')
    if len(question)>1400:raise OverflowError("input")
    if cancelled():raise InterruptedError()
    if guard(question):
        return "这件事需要现场专业人员确认。我可以帮你整理想问的问题，请保留原话，并请对方写下说明。","本地风险提醒 · 未调用生成模型"
    with _generation:
        if cancelled():raise InterruptedError()
        runtime=model()
        context={}
        if task=='clarify':
            request,target,detail=clarification_context(question,history)
            context=dict(target=target,detail=detail,previous=[a for _,a in history[-3:]])
            if target:
                # Re-ground on the user's words. A wrong assistant turn is not evidence.
                history=[]
                question=request
                if detail:
                    question+='\n补充信息：'+detail+'。请围绕“'+target+'”写一句确认问题。'
        ids=prompt(runtime,task,question,history)
        if cancelled():raise InterruptedError()
        output=[]
        answer=""
        if task in ("clarify","dialect","rehearse"):limit=min(limit,64)
        limit=min(limit,256)
        runtime.reset()
        stream=runtime.generate(ids,temp=0,repeat_penalty=1.08)
        try:
            for token in stream:
                if cancelled():raise InterruptedError()
                if token>=151643:break
                output.append(int(token))
                if len(output)>=16 and output[-8:]==output[-16:-8]:
                    output=output[:-8]
                    answer=runtime.detokenize(output).decode("utf8","ignore").strip()
                    break
                decoded=runtime.detokenize(output).decode("utf8","ignore").strip()
                if decoded and decoded!=answer:
                    answer=decoded
                    if task in ("ask","rehearse"):on_text(answer)
                if len(output)>=limit:break
        finally:
            stream.close()
            runtime.reset()
            # This pinned binding keeps a process-wide context. Drop all previous KV cells.
            runtime._ctx.kv_cache_clear()
        if cancelled():raise InterruptedError()
        if not answer:raise ValueError("empty reply")
        answer,status=review(question,answer,task,**context)
        if task not in ("ask","rehearse"):on_text(answer)
        if len(output)==limit:status="回答可能未完 · "+status
        return answer,ENGINE+" · "+status
