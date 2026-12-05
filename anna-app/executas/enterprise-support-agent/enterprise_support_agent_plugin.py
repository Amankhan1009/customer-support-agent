"""Anna Executa stdio plugin wrapping the LangGraph Customer Support Agent."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import uuid
from pathlib import Path

# Prefer bundled self-contained packages inside the Executa directory
PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

import routers.llm_classifier as llm_classifier_module
from graph.builder import build_graph
from schemas.routing import IntentClassification

DB_DIR = Path(__file__).resolve().parent / ".data"
DB_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = os.getenv("ANNA_SUPPORT_DB_PATH", str(DB_DIR / "enterprise_support_agent.db"))

MANIFEST = {
    "name": "tool-dev-enterprise-support-agent",
    "version": "0.1.0",
    "description": (
        "Stateful LangGraph Customer Support Agent with hybrid routing, "
        "Billing/Technical/Account/General subgraphs, and Human-in-the-Loop approvals."
    ),
    "tools": [
        {
            "name": "ping",
            "description": "Smoke-test method.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "submit_support",
            "description": (
                "Submit a customer support message for a given thread_id. "
                "Returns status='completed' with response, or status='human_review_required' "
                "with interrupt_data when sensitive escalation requires human confirmation."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "thread_id": {"type": "string"},
                    "message": {"type": "string"},
                },
                "required": ["thread_id", "message"],
                "additionalProperties": False,
            },
        },
        {
            "name": "resume_support",
            "description": (
                "Resume an interrupted support workflow with the human reviewer's decision "
                "and return the final execution feedback."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "thread_id": {"type": "string"},
                    "human_response": {"type": "string"},
                },
                "required": ["thread_id", "human_response"],
                "additionalProperties": False,
            },
        },
        {
            "name": "get_history",
            "description": "Retrieve conversation history and pending human review state for a thread_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "thread_id": {"type": "string"},
                },
                "required": ["thread_id"],
                "additionalProperties": False,
            },
        },
    ],
}


def _request_reverse_sampling(system_prompt: str, user_prompt: str) -> str | None:
    """Send a JSON-RPC sampling/createMessage request to the Anna host over stdout/stdin."""
    req_id = f"sample-{uuid.uuid4().hex[:12]}"
    payload = {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "sampling/createMessage",
        "params": {
            "messages": [
                {
                    "role": "user",
                    "content": {"type": "text", "text": user_prompt},
                }
            ],
            "systemPrompt": system_prompt,
            "maxTokens": 80,
            "temperature": 0.0,
        },
    }
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()

    raw = sys.stdin.readline()
    if not raw:
        return None
    resp = json.loads(raw.strip())
    if "error" in resp:
        return None
    result = resp.get("result", {})
    content = result.get("content", {})
    if isinstance(content, dict):
        return content.get("text", "")
    return str(content)


class AnnaReverseSamplingLLM:
    """Adapter exposing .with_structured_output() backed by Anna reverse sampling (with Groq fallback)."""

    def with_structured_output(self, schema_cls):
        def _run(prompt_val):
            messages = getattr(prompt_val, "messages", [])
            system_text = messages[0].content if len(messages) > 0 else ""
            user_text = messages[-1].content if len(messages) > 0 else str(prompt_val)

            system_with_format = (
                f"{system_text}\n\n"
                "Respond with ONLY one word from: billing, technical, account, general, unknown."
            )

            # 1. Prefer Anna Reverse Sampling when running inside Anna host
            if os.getenv("ANNA_EXECUTION_MODE", "host") != "standalone":
                try:
                    raw_text = _request_reverse_sampling(system_with_format, user_text)
                    if raw_text:
                        match = re.search(
                            r"\b(billing|technical|account|general|unknown)\b",
                            raw_text.lower(),
                        )
                        if match:
                            return schema_cls(intent=match.group(1))
                except Exception:
                    pass

            # 2. Fallback to Groq if GROQ_API_KEY is configured
            if os.getenv("GROQ_API_KEY"):
                from config.llm import get_llm as get_groq_llm

                return get_groq_llm().with_structured_output(schema_cls).invoke(prompt_val)

            return schema_cls(intent="unknown")

        return RunnableLambda(_run)


# Inject Anna Reverse Sampling LLM into the LangGraph classifier without altering core repo files
llm_classifier_module.get_llm = lambda: AnnaReverseSamplingLLM()

_CONN = sqlite3.connect(DB_PATH, check_same_thread=False)
_CHECKPOINTER = SqliteSaver(_CONN)
_GRAPH = build_graph(checkpointer=_CHECKPOINTER)


def _get_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _build_response(thread_id: str, result: dict) -> dict:
    snapshot = _GRAPH.get_state(_get_config(thread_id))
    if snapshot.interrupts:
        return {
            "thread_id": thread_id,
            "status": "human_review_required",
            "response": None,
            "interrupt_data": snapshot.interrupts[0].value,
            "intent": result.get("intent"),
            "routing_source": result.get("routing_source"),
        }
    return {
        "thread_id": thread_id,
        "status": "completed",
        "response": result.get("response"),
        "interrupt_data": None,
        "intent": result.get("intent"),
        "routing_source": result.get("routing_source"),
    }


def invoke(method: str, args: dict) -> dict:
    if method == "ping":
        return {"success": True, "data": {"pong": True}}

    if method == "submit_support":
        thread_id = str(args.get("thread_id", "")).strip()
        message = str(args.get("message", "")).strip()
        if not thread_id or not message:
            return {"success": False, "error": "thread_id and message are required."}

        config = _get_config(thread_id)
        snapshot = _GRAPH.get_state(config)
        if snapshot.interrupts:
            return {
                "success": False,
                "error": "This ticket is awaiting human confirmation. Please review and resume it first.",
            }

        result = _GRAPH.invoke({"customer_message": message}, config=config)
        return {"success": True, "data": _build_response(thread_id, result)}

    if method == "resume_support":
        thread_id = str(args.get("thread_id", "")).strip()
        human_response = str(args.get("human_response", "")).strip()
        if not thread_id or not human_response:
            return {"success": False, "error": "thread_id and human_response are required."}

        config = _get_config(thread_id)
        snapshot = _GRAPH.get_state(config)
        if not snapshot.values:
            return {"success": False, "error": "Conversation thread not found."}
        if not snapshot.interrupts:
            return {"success": False, "error": "This conversation is not waiting for human review."}

        result = _GRAPH.invoke(Command(resume=human_response), config=config)
        return {"success": True, "data": _build_response(thread_id, result)}

    if method == "get_history":
        thread_id = str(args.get("thread_id", "")).strip()
        if not thread_id:
            return {"success": False, "error": "thread_id is required."}

        snapshot = _GRAPH.get_state(_get_config(thread_id))
        if not snapshot.values:
            return {
                "success": True,
                "data": {
                    "thread_id": thread_id,
                    "messages": [],
                    "waiting_for_human": False,
                    "interrupt_data": None,
                },
            }

        formatted = []
        for msg in snapshot.values.get("messages", []):
            if hasattr(msg, "type"):
                role = "user" if msg.type == "human" else "assistant"
                content = str(msg.content)
            elif isinstance(msg, dict):
                role = "user" if msg.get("type") == "human" or msg.get("role") == "user" else "assistant"
                content = str(msg.get("content", ""))
            else:
                continue
            formatted.append({"role": role, "content": content})

        return {
            "success": True,
            "data": {
                "thread_id": thread_id,
                "messages": formatted,
                "waiting_for_human": bool(snapshot.interrupts),
                "interrupt_data": snapshot.interrupts[0].value if snapshot.interrupts else None,
            },
        }

    return {"success": False, "error": f"unknown method: {method}"}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        try:
            if req.get("method") == "describe":
                result = MANIFEST
            elif req.get("method") == "health":
                result = {"status": "ready"}
            elif req.get("method") == "invoke":
                result = invoke(req["params"]["tool"], req["params"].get("arguments", {}))
            else:
                raise ValueError(f"unknown rpc: {req.get('method')}")
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}) + "\n")
        except Exception as e:  # noqa: BLE001
            sys.stdout.write(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": req.get("id"),
                        "error": {"code": -32601, "message": str(e)},
                    }
                )
                + "\n"
            )
        sys.stdout.flush()


if __name__ == "__main__":
    main()
