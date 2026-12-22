"""Opt-in, local-only assistant. No configured providers, persistent transcripts or business writes."""
import asyncio
import json
import threading
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import copilot
from app.privacy_audit import privacy_manager

router = APIRouter(prefix="/api/assistant")


class Exchange(BaseModel):
    question: str = Field(max_length=1400)
    answer: str = Field(max_length=1800)


class Query(BaseModel):
    task: str = Field(max_length=24)
    question: str = Field(min_length=1, max_length=1400)
    history: list[Exchange] = Field(default_factory=list, max_length=3)
    local_only: Literal[True]


@router.get("/tasks")
def tasks():
    return {
        "tasks": [{"key": key, "title": item.title, "example": item.example}
                  for key, item in copilot.TASKS.items()],
        "guides": copilot.GUIDES,
        "engine": copilot.ENGINE,
    }


@router.post("/warm")
def warm(request: Request):
    """Prepare shared weights only when a user opens a communication surface."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "请在应用内打开助手")
    copilot.warm()
    return {"ready": copilot.ready(), "engine": copilot.ENGINE}


@router.post("/answer")
async def answer(query: Query, request: Request):
    # The explicit local-only send action applies to this request, never external calls.
    if query.task not in copilot.TASKS or not query.question.strip():
        raise HTTPException(400, "请选择任务并填写问题")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "请在应用内提问")
    epoch = privacy_manager.epoch
    stopped = threading.Event()
    events = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def cancelled():
        return stopped.is_set() or epoch != privacy_manager.epoch

    def push(kind, text, note=""):
        if not stopped.is_set() and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(events.put_nowait, dict(kind=kind, text=text, note=note))
            except RuntimeError:
                pass

    def generate():
        try:
            result, note = copilot.generate(
                query.task, query.question.strip(),
                [(item.question, item.answer) for item in query.history],
                lambda text: push("partial", text), cancelled,
            )
            push("answer", result, note)
        except InterruptedError:
            push("error", "对话已停止")
        except OverflowError:
            push("error", "原文超过模型容量，请分段发送。")
        except Exception:
            push("error", "本机生成失败，请检查模型文件或重新提问。")

    async def stream():
        worker = asyncio.create_task(asyncio.to_thread(generate))
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(events.get(), timeout=.25)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        return
                    if not cancelled():
                        continue
                    msg = {}
                if cancelled():
                    msg = {"kind": "error", "text": "会话或授权已变更，本次生成已停止。"}
                yield json.dumps(msg, ensure_ascii=False) + "\n"
                if msg["kind"] != "partial":
                    break
        finally:
            stopped.set()
            if not worker.done():
                worker.cancel()

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store"})
