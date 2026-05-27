"""OpenAI-compatible `/v1/chat/completions` wrapper around `claude -p`.

LiveAvatar Custom LLM Integration : enregistré côté LiveAvatar comme
llm_configuration, ce service est appelé par LiveAvatar pendant les
sessions FULL Mode pour générer les réponses de l'avatar.

Auth : LiveAvatar passe un Bearer token (le secret enregistré côté
LiveAvatar via /v1/secrets). On l'ignore — claude -p s'authentifie via
la session Max Pro de l'utilisateur (OS-level, pas via API key).

Lancement :
  uv venv && uv pip install fastapi uvicorn
  uv run uvicorn main:app --host 0.0.0.0 --port 8000

Puis tunnel Cloudflare pour exposer en HTTPS :
  cloudflared tunnel --url http://localhost:8000
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import time
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "low")
CLAUDE_TIMEOUT_S = int(os.getenv("CLAUDE_TIMEOUT_S", "60"))
WRAPPER_SECRET = os.getenv("WRAPPER_SECRET", "")
DEFAULT_SYSTEM = (
    "Tu es un avatar conversationnel parlé. Réponds toujours en français, "
    "en 1-2 phrases courtes, langage naturel parlé. "
    "INTERDIT : emoji, markdown, gras, listes à puces, titres, code, URL. "
    "Réponds uniquement avec du texte qui se lit à voix haute naturellement."
)

app = FastAPI(title="live-avatar Claude LLM wrapper")


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "model": CLAUDE_MODEL}


def build_prompt(messages: list[dict[str, str]]) -> tuple[str, str]:
    """Compose un (system_prompt, user_prompt) à partir des messages OpenAI."""
    system_parts = [m["content"] for m in messages if m.get("role") == "system"]
    convo = [m for m in messages if m.get("role") in ("user", "assistant")]
    if not convo:
        return ("\n\n".join(system_parts), "")
    if len(convo) == 1:
        return ("\n\n".join(system_parts), convo[0].get("content", ""))
    history = "\n".join(
        f'{m["role"].title()}: {m.get("content", "")}' for m in convo[:-1]
    )
    last = convo[-1].get("content", "")
    return (
        "\n\n".join(system_parts),
        f"Conversation jusqu'ici :\n{history}\n\nDernier message utilisateur : {last}\n\nRéponds maintenant en tant qu'assistant.",
    )


def _claude_cmd(system: str, prompt: str, output_format: str) -> list[str]:
    cmd = [
        "claude",
        "-p",
        "--no-session-persistence",
        "--output-format",
        output_format,
        "--model",
        CLAUDE_MODEL,
        "--effort",
        CLAUDE_EFFORT,
    ]
    sys_prompt = (DEFAULT_SYSTEM + "\n\n" + system).strip() if system else DEFAULT_SYSTEM
    cmd += ["--append-system-prompt", sys_prompt]
    if output_format == "stream-json":
        cmd += ["--include-partial-messages", "--verbose"]
    cmd.append(prompt)
    return cmd


async def call_claude(system: str, prompt: str) -> str:
    cmd = _claude_cmd(system, prompt, "json")
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=CLAUDE_TIMEOUT_S)
    except asyncio.TimeoutError:
        proc.kill()
        raise RuntimeError(f"claude -p timed out after {CLAUDE_TIMEOUT_S}s")
    if proc.returncode != 0:
        raise RuntimeError(
            f"claude -p exited {proc.returncode}: {err.decode(errors='replace')[:300]}"
        )
    data = json.loads(out)
    return data.get("result", "").strip()


async def stream_claude_text(system: str, prompt: str):
    """Yield text deltas from claude stream-json, filtering out thinking blocks."""
    cmd = _claude_cmd(system, prompt, "stream-json")
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    current_block_type = None
    try:
        async for raw_line in proc.stdout:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") != "stream_event":
                continue
            inner = ev.get("event", {})
            etype = inner.get("type")
            if etype == "content_block_start":
                current_block_type = inner.get("content_block", {}).get("type")
            elif etype == "content_block_delta":
                delta = inner.get("delta", {})
                if delta.get("type") == "text_delta" and current_block_type == "text":
                    yield delta.get("text", "")
            elif etype == "content_block_stop":
                current_block_type = None
            elif etype == "message_stop":
                break
        await proc.wait()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


def require_bearer(request: Request) -> None:
    if not WRAPPER_SECRET:
        raise HTTPException(503, "WRAPPER_SECRET not configured server-side")
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    token = auth[7:].strip()
    if not hmac.compare_digest(token, WRAPPER_SECRET):
        raise HTTPException(401, "invalid bearer token")


@app.post("/chat/completions")
@app.post("/v1/chat/completions")
async def chat_completions(request: Request) -> Any:
    require_bearer(request)
    body = await request.json()
    # Diagnostic: log full body + path so we see exactly what LiveAvatar sends
    print(f"[chat] path={request.url.path} body_keys={list(body.keys())} full_body={json.dumps(body)[:800]}", flush=True)
    messages = body.get("messages") or []
    stream = bool(body.get("stream", False))
    model = body.get("model") or CLAUDE_MODEL

    last_user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
    t0 = time.time()
    print(f"[chat] incoming msgs={len(messages)} stream={stream} model={model} user={last_user[:100]!r}", flush=True)

    system, prompt = build_prompt(messages)
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created = int(time.time())

    if stream:
        async def event_stream():
            head = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(head)}\n\n"
            first_chunk_at = None
            full_text = []
            try:
                async for piece in stream_claude_text(system, prompt):
                    if not piece:
                        continue
                    if first_chunk_at is None:
                        first_chunk_at = time.time() - t0
                        print(f"[chat] first text chunk at {first_chunk_at:.2f}s", flush=True)
                    full_text.append(piece)
                    chunk = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": model,
                        "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}],
                    }
                    yield f"data: {json.dumps(chunk)}\n\n"
            except Exception as e:
                print(f"[chat] stream error: {e}", flush=True)
            elapsed = time.time() - t0
            joined = "".join(full_text)
            print(f"[chat] stream done in {elapsed:.2f}s, {len(joined)} chars: {joined[:200]!r}", flush=True)
            tail = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield f"data: {json.dumps(tail)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    text = await call_claude(system, prompt)
    elapsed = time.time() - t0
    print(f"[chat] claude (non-stream) responded in {elapsed:.2f}s: {text[:100]!r}", flush=True)
    return JSONResponse(
        {
            "id": completion_id,
            "object": "chat.completion",
            "created": created,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
    )
