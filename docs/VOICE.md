# Voice channel setup (Phase 7)

Voice is a **push-to-talk channel** into existing DevOS IntentRouter, memory, integrations, and orchestration. It is not a separate assistant and never always-on.

## Providers

| Setting | Values | Notes |
|---------|--------|-------|
| `VOICE_STT_PROVIDER` | `auto`, `openai`, `fake`, `disabled` | `auto` uses OpenAI Whisper when `OPENAI_API_KEY` is set |
| `VOICE_TTS_PROVIDER` | `auto`, `openai`, `fake`, `disabled` | `auto` uses OpenAI TTS when configured |
| `VOICE_ENABLED` | `true`/`false` | Disables the channel when false |

Credentials use the existing env / settings path (`OPENAI_API_KEY`). Do not put provider secrets in memory entries.

`fake` providers are for automated tests only — they are not live speech recognition or natural speech.

## Dashboard

Open **/voice**:

1. Select a project.
2. Push-to-talk → transcription preview (editable).
3. Submit → IntentRouter + memory context.
4. Consequential actions require explicit confirmation; execution plans still await Autonomous Dev approval.
5. Optional auto-speak with interrupt/stop.

## Privacy and retention

- Raw microphone audio is sent for transcription and **not stored** by default.
- Transcript text is stored on `voice_turns`.
- TTS audio is returned to the client and not persisted server-side.
- Voice identity is **not** authentication — use existing API auth / tokens.
- Recording indicator is shown while the mic is active; stop/cancel ends capture immediately.

Provider (e.g. OpenAI) data handling follows that vendor’s policies when live STT/TTS is enabled.

## Security

- Same project ownership and approval rules as typed requests.
- Spoken text is never authorization to bypass approvals.
- No unrestricted computer control via voice.
