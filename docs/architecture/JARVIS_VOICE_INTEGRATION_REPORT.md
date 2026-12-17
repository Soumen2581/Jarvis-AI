# J.A.R.V.I.S. Voice ↔ Hermes Integration Report (Phase 6)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Base commit:** `97d93b6`
- **Overall Status:** **PARTIAL — NOT YET COMPLETE (ACTUAL MICROPHONE INPUT + AUDIBLE END-TO-END RESPONSE NOT YET VERIFIED)**
  - The existing DevOS voice stack is now connected to Hermes without creating a duplicate audio or orchestration stack:
    - Single STT/TTS factory: `apps/api/app/voice/factory.py`
    - Single agent runtime: `HermesClient` (`POST /v1/chat/completions` streaming with `X-Hermes-Session-Key` and `AssistantService._build_hermes_messages`)
    - Single realtime event hub / orb: `JarvisEventHub`
  - **Verified:** Browser `VoiceConsole` upgraded with explicit push-to-talk, mic/speaker device selection, live Web Audio VAD + silence auto-stop, real-time SSE streaming from Hermes, stop/interrupt (abort + audio pause + cancel token + optional Hermes `stop_run`), live orb event sync, and built-in zero-download `macos_say` TTS returning real `RIFF` WAV audio (`614.1 ms` live via `/api/v1/voice/speak`).
  - **Blocked (why Phase 6 is NOT marked complete):**
    1. **No STT provider configured:** `OPENAI_API_KEY` is empty and no local Whisper binary/package (`whisper-cli`, `mlx_whisper`, `whisper`, `faster_whisper`) is installed on the host. `stt_provider` honestly reports `disabled`. (No models were downloaded automatically due to tight `15 GiB` disk space.)
    2. **No inference model configured:** Ollama has `0` models installed and no cloud API key is set; live `POST /api/v1/voice/stream` reaches Hermes and cleanly surfaces `HTTP 400: model is required`.
    3. **No live human microphone + audible speaker verification:** Automated probing cannot speak into the physical microphone or confirm audible speaker playback in the browser.

---

## 1. Unified Pipeline (No Duplicate Stacks)

```text
Browser Microphone (explicit click, MediaRecorder + AudioContext VAD)
  → POST /api/v1/voice/transcribe  (app/voice/factory.py STT)
  → Editable preview (VoiceConsole)
  → POST /api/v1/voice/stream      (DevOS proxy → HermesClient.chat_completions_stream)
  → Incremental SSE delta frames   (live transcript + JarvisEventHub orb sync)
  → TTS synthesis                  (app/voice/factory.py TTS → macos_say / openai_tts)
  → Browser <audio> playback       (setSinkId when supported + assistant.speaking orb event)
```

*(Note: The desktop daemon bridge `POST /api/v1/voice/events` remains gated behind `VOICE_DAEMON_ENABLED=false` and already routes completed transcripts through `AssistantService.post_message` → Hermes. DB-persisted `VoiceConversationService._answer_with_context()` was also updated to route through Hermes instead of calling `model_router.complete()` directly.)*

---

## 2. Requirements & Safety Matrix

| Requirement | Status | Implementation / Evidence |
| --- | --- | --- |
| Browser microphone access | **IMPLEMENTED** | Explicit `getUserMedia` on user click in `VoiceConsole`; tracks stopped on stop/cancel/unmount. Requires manual live mic test. |
| Voice activity detection (VAD) | **IMPLEMENTED** | `AudioContext` + `AnalyserNode` RMS meter while recording + toggleable auto-stop after `1.5 s` silence (`VAD_SPEECH_THRESHOLD = 0.025`). |
| Whisper transcription | **ADAPTER READY / BLOCKED** | `OpenAISTTProvider` + new `LocalWhisperSTTProvider` (`whisper-cli` / `mlx_whisper` / `whisper` with `ffmpeg` WAV transcode). Blocked until key or local binary is installed. |
| Actual Hermes message submission | **VERIFIED** | Both `VoiceConversationService._answer_with_context` and `POST /api/v1/voice/stream` call `HermesClient` through DevOS. |
| Streaming response | **VERIFIED** | `POST /api/v1/voice/stream` emits incremental `event: delta` SSE frames; `VoiceConsole` renders live deltas via `fetch` + `AbortController`. |
| TTS | **VERIFIED (local M4)** | Added zero-download `MacOSSayTTSProvider` (`/usr/bin/say`, 22.05 kHz WAV, voice alias mapping `alloy` → `Daniel`). |
| Audio playback | **IMPLEMENTED** | `<audio>` playback from WAV/MP3 base64 payload with replay & **Test TTS** button. Requires manual audible speaker check. |
| Interruption & Stop | **VERIFIED** | Aborts active `fetch`, stops `<audio>`, calls `POST /api/v1/voice/interrupt` (triggers `JarvisEventHub` cancel token and optionally forwards `stop_run(run_id)` to Hermes). |
| Error recovery | **VERIFIED** | `check_hermes_completion_error` detects Hermes `HTTP 200` upstream errors (`HTTP 400: model is required`), emits `event: error` + `done (ok: false)`, skips TTS, and never leaves orb stuck. |
| Device selection | **IMPLEMENTED** | `enumerateDevices()` selects `audioinput` (mic `deviceId`) and `audiooutput` (speaker `setSinkId` when supported), refreshed after permission grant. |
| Always-on listening disabled | **VERIFIED** | `always_on_listening: false`, `VOICE_DAEMON_ENABLED=false` (`/voice/events` returns `503`), `WAKE_WORD_ENABLED=false`. |
| No recording without user click | **VERIFIED** | `getUserMedia` is only called inside `startRecording()` button handler. |
| No direct browser access to Hermes | **VERIFIED** | All browser traffic goes to `/api/v1/voice/*` on DevOS API (`127.0.0.1:8100`). |

---

## 3. Orb Behavior (Actual Events)

- `voice.listening` (with throttled live mic RMS `audio_level` from `VoiceConsole`) → `LISTENING`
- `voice.transcription_started` / `status: routing` → `PROCESSING`
- `assistant.thinking` / `status: reasoning` → `REASONING`
- `tool.started` (Hermes run events) → `EXECUTING_TOOL`
- `assistant.speaking` (emitted on `<audio>.onplay`) → `SPEAKING`
- `assistant.interrupted` (on Stop / Interrupt) → `INTERRUPTED`
- `voice.error` → `ERROR`; `audio.onended` / `done` → `IDLE`

Live `/api/v1/voice/state` probe:
- `voice.listening` → `HTTP 200` (`1.0 ms`, `orb_state: "listening"`)
- `assistant.speaking` → `HTTP 200` (`0.7 ms`, `orb_state: "speaking"`)
- `idle` → `HTTP 200` (`0.7 ms`, `orb_state: "idle"`)

---

## 4. M4 Performance Benchmarks

Host: Apple Silicon M4 MacBook Air (16 GB unified memory, 15 GiB free NVMe).

### TTS — Built-in `macos_say` (`Daniel`, 22.05 kHz `LEI16` WAV, 0 MB extra disk/VRAM)

| Case | Latency (ms) | WAV Size (bytes) | Audio Duration | Real-Time Factor |
| --- | ---: | ---: | ---: | ---: |
| Short (cold, CLI) — `"All systems nominal."` | `2806.5` | `66,206` | `1.50 s` | `1.871×` |
| Short (warm #1, CLI) | `626.8` | `66,206` | `1.50 s` | `0.418×` |
| Short (warm #2, CLI) | `631.8` | `66,206` | `1.50 s` | `0.421×` |
| Short (warm #3, CLI) | `635.0` | `66,206` | `1.50 s` | `0.423×` |
| Medium (warm, CLI, 96 chars) | `798.1` | `276,024` | `6.26 s` | `0.128×` |
| Live API `POST /api/v1/voice/speak` (`"All systems nominal."`) | `614.1` | `68,750` | `~1.56 s` | `~0.39×` |

### STT — Whisper
- **Not yet benchmarked:** No Whisper binary/package installed and `OPENAI_API_KEY` is unset. When enabled, recommended lightweight M4 option is `whisper-cli` (whisper.cpp `ggml-base.en-q5_1`, ~60 MB) or `mlx_whisper` (`whisper-tiny`/`base`)—do not load alongside large Ollama models when RAM is tight.

### Detected Host Audio Devices (`system_profiler SPAudioDataType`)
- Default input: `MacBook Air Microphone` (1 ch)
- Default output: `MacBook Air Speakers` (2 ch)
- Additional devices present: `Soumen’s iPhone Microphone`, `BlackHole 64ch`, `ZoomAudioDevice`, `Volt1 + BlackHole`, `Multi-Output Device`

---

## 5. Verification Summary

- **Checks:** `ruff check` (`0` remaining on touched files/rules); `pytest -q tests/test_jarvis_phase4_voice.py tests/test_hermes_integration.py` → **`17 passed in 1.18s`**; `pytest -q tests/test_phase7_voice.py -k "fake or factory"` → **`2 passed`** (remaining 9 in `test_phase7_voice.py` require offline PostgreSQL `127.0.0.1:5432`); `eslint` + `npm run build` → **`0` errors**.
- **Live endpoints** (DevOS API PID `74997`, Next.js PID `75015`, Hermes PID `69091`):
  - `GET /api/v1/voice/status` → `200` (`1.3 ms`, `active_runtime: hermes`, `stt: disabled`, `tts: macos_say`, `always_on_listening: false`).
  - `GET http://127.0.0.1:3100/voice` → `200` (`59.0 ms`, renders cleanly even with PostgreSQL offline).
  - `POST /api/v1/voice/speak` → `200` (`614.1 ms`, `68,750` bytes, valid `RIFF` WAV).
  - `POST /api/v1/voice/stream` → `200` (`429.8 ms`, reached Hermes, surfaced `HTTP 400: model is required` via `event: error` + `done {ok: false}`).
  - `POST /api/v1/voice/interrupt` → `200` (`1.3 ms`, `orb_state: interrupted`).
  - `POST /api/v1/voice/events` → `503` (`1.0 ms`, gated behind `VOICE_DAEMON_ENABLED=false`).
