#!/usr/bin/env python3
"""Benchmark installed local Ollama chat and embedding models on Apple Silicon / M4.

Measures warm TTFT (ms), generation throughput (tokens/s), peak VRAM reported by
`GET /api/ps`, and a 3-trial structured tool-calling pass rate. Prints a Markdown
table suitable for pasting into `docs/architecture/JARVIS_M4_BENCHMARKS.md`.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")


def post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{OLLAMA_HOST}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def bench_chat(model: str) -> dict:
    post(
        "/api/chat",
        {
            "model": model,
            "stream": False,
            "messages": [{"role": "user", "content": "Say ok."}],
            "options": {"num_predict": 8},
        },
    )
    req = urllib.request.Request(
        f"{OLLAMA_HOST}/api/chat",
        data=json.dumps(
            {
                "model": model,
                "stream": True,
                "messages": [
                    {
                        "role": "user",
                        "content": "Explain why WAL mode helps SQLite in 3 concise sentences.",
                    }
                ],
                "options": {"temperature": 0.0, "num_predict": 160},
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    start = time.perf_counter()
    first_tok = None
    last_chunk: dict = {}
    with urllib.request.urlopen(req, timeout=180) as r:
        for line in r:
            if not line.strip():
                continue
            chunk = json.loads(line)
            if first_tok is None and chunk.get("message", {}).get("content"):
                first_tok = time.perf_counter()
            last_chunk = chunk
    eval_count = int(last_chunk.get("eval_count", 0))
    eval_dur_s = (last_chunk.get("eval_duration", 1) or 1) / 1e9
    ttft_ms = round((first_tok - start) * 1000, 1) if first_tok else None
    tps = round(eval_count / eval_dur_s, 1) if eval_dur_s > 0 else 0.0

    ps = json.loads(urllib.request.urlopen(f"{OLLAMA_HOST}/api/ps", timeout=10).read())
    vram_gb = next(
        (
            round(m.get("size_vram", 0) / 1e9, 2)
            for m in ps.get("models", [])
            if m.get("name", "").startswith(model.split(":")[0])
        ),
        None,
    )

    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_service_health",
                "description": "Check health of a DevOS service",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "service": {"type": "string", "enum": ["postgres", "redis", "hermes"]}
                    },
                    "required": ["service"],
                },
            },
        }
    ]
    trials = [
        ("Check whether postgres is healthy.", "postgres"),
        ("Is the redis service up?", "redis"),
        ("Inspect the status of hermes.", "hermes"),
    ]
    passed = 0
    for prompt, expected in trials:
        res = post(
            "/api/chat",
            {
                "model": model,
                "stream": False,
                "messages": [{"role": "user", "content": prompt}],
                "tools": tools,
                "options": {"temperature": 0.0},
            },
        )
        tcs = res.get("message", {}).get("tool_calls") or []
        if tcs and tcs[0].get("function", {}).get("name") == "get_service_health":
            args = tcs[0]["function"].get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}
            if args.get("service") == expected:
                passed += 1

    return {
        "model": model,
        "ttft_ms": ttft_ms,
        "tps": tps,
        "tokens": eval_count,
        "vram_gb": vram_gb,
        "tool_calls": f"{passed}/3",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark local Ollama models on M4.")
    parser.add_argument("models", nargs="*", help="Model names (default: all non-embed installed).")
    args = parser.parse_args()

    tags = json.loads(urllib.request.urlopen(f"{OLLAMA_HOST}/api/tags", timeout=10).read())
    installed = tags.get("models", [])
    targets = args.models or [
        m["name"] for m in installed if "embed" not in m["name"].lower()
    ]
    print("| Model | Warm TTFT (ms) | Tokens/s | Peak VRAM (GB) | Tool Calls |")
    print("|---|---:|---:|---:|---:|")
    for name in targets:
        r = bench_chat(name)
        print(f"| `{r['model']}` | {r['ttft_ms']} | {r['tps']} | {r['vram_gb']} | {r['tool_calls']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
