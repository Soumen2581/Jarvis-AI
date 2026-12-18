# J.A.R.V.I.S. M4 Local Model Benchmarks

- **Host:** Apple MacBook Air M4, 16 GB unified memory
- **Storage:** External Samsung T7 SSD (`OLLAMA_MODELS=/Volumes/Brainwavez/OllamaModels`, `~800 GiB` free)
- **Runtime:** Shared loopback Ollama daemon (`http://127.0.0.1:11434`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`)
- **Measured on:** 2026-12-17 via `scripts/benchmark_m4_ollama.py` (temperature `0.0`, 3-trial structured tool-calling check)

## Chat & Reasoning Models

| Model | Size (GB) | Quant | Warm TTFT (ms) | Tokens/s | Peak VRAM (GB) | Tool-Call Pass Rate | Status |
|---|---:|---|---:|---:|---:|---:|---|
| `llama3.2:3b` | 2.02 | Q4_K_M | 165.7 | 42.8 | 2.34 | 3/3 (100%) | Measured (installed) |
| `qwen3.5:4b` | — | — | — | — | — | — | Not yet pulled |
| `llama3.1:8b` | — | — | — | — | — | — | Not yet pulled |

## Embedding Models

| Model | Size (GB) | Quant | Vector Dims | Cold Call (ms) | Warm Batch-3 (ms) | Status |
|---|---:|---|---:|---:|---:|---|
| `nomic-embed-text:latest` | 0.27 | F16 | 768 | 1162.4 | 81.2 | Measured (installed) |

## Adaptive Routing Recommendation (16 GB Unified Memory)

`OllamaProvider.sync_registry()` maps installed local models into `economy` / `standard` / `strong` tiers using `JARVIS_TIER_FAST_MODEL`, `JARVIS_TIER_STANDARD_MODEL`, and `JARVIS_TIER_REASONING_MODEL` (or parameter-size heuristics when unset):

- **Default fast/chat/intent (`economy`):** `llama3.2:3b` (`2.34 GB` VRAM leaves ample headroom for Docker, PostgreSQL, Redis, Hermes, Next.js, and `nomic-embed-text`).
- **Complex coding/planning (`standard` / `strong`):** Pull `llama3.1:8b` or `qwen3.5:4b` onto `/Volumes/Brainwavez/OllamaModels` (verify `OLLAMA_MODELS` stays on the external SSD before pulling) and pin `JARVIS_TIER_REASONING_MODEL` in `.env`, then re-run:

```bash
python3 scripts/benchmark_m4_ollama.py
```

*Note: Only models actually measured on this machine contain numbers above. Unpulled models are left blank until benchmarked.*
