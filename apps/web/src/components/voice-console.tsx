"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import {
  api,
  type Project,
  type VoiceReply,
  type VoiceSession,
  type VoiceStatus,
  type VoiceTurn,
} from "@/lib/api";

type UiState =
  | "idle"
  | "recording"
  | "transcribing"
  | "preview"
  | "processing"
  | "speaking"
  | "error";

function uid() {
  return crypto.randomUUID();
}

export function VoiceConsole({
  projects,
  initialStatus,
}: {
  projects: Project[];
  initialStatus: VoiceStatus | null;
}) {
  const [status, setStatus] = useState(initialStatus);
  const [session, setSession] = useState<VoiceSession | null>(null);
  const [turns, setTurns] = useState<VoiceTurn[]>([]);
  const [projectId, setProjectId] = useState(projects[0]?.id ?? "");
  const [uiState, setUiState] = useState<UiState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState("");
  const [recordingActive, setRecordingActive] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [ttsVoice, setTtsVoice] = useState("alloy");
  const [ttsSpeed, setTtsSpeed] = useState(1);
  const [pending, setPending] = useState<VoiceReply["pending_action"]>(null);

  const mediaRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const refreshSession = useCallback(async (id: string) => {
    const s = await api.voice.getSession(id);
    setSession(s);
    setTurns(s.turns || []);
  }, []);

  useEffect(() => {
    void api.voice.status().then(setStatus).catch(() => null);
  }, []);

  async function ensureSession() {
    if (session && session.status !== "cancelled") return session;
    const created = await api.voice.createSession({
      project_id: projectId || undefined,
      settings: {
        tts_voice: ttsVoice,
        tts_speed: ttsSpeed,
        auto_speak: autoSpeak,
      },
    });
    setSession(created);
    setTurns(created.turns || []);
    return created;
  }

  async function stopTracks() {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setRecordingActive(false);
  }

  async function startRecording() {
    setError(null);
    setPending(null);
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        setError("Microphone API unavailable in this browser.");
        setUiState("error");
        return;
      }
      await ensureSession();
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        void (async () => {
          await stopTracks();
          const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
          await transcribeBlob(blob);
        })();
      };
      mediaRef.current = recorder;
      recorder.start();
      setRecordingActive(true);
      setUiState("recording");
    } catch (err) {
      await stopTracks();
      setError(
        err instanceof Error
          ? `Microphone permission/error: ${err.message}`
          : "Microphone permission denied",
      );
      setUiState("error");
    }
  }

  function stopRecording() {
    const rec = mediaRef.current;
    if (rec && rec.state !== "inactive") {
      rec.stop();
    } else {
      void stopTracks();
      setUiState("idle");
    }
  }

  async function cancelRecording() {
    const rec = mediaRef.current;
    if (rec && rec.state !== "inactive") {
      rec.ondataavailable = null;
      rec.onstop = null;
      rec.stop();
    }
    chunksRef.current = [];
    await stopTracks();
    setPreview("");
    setUiState("idle");
  }

  async function transcribeBlob(blob: Blob) {
    const s = await ensureSession();
    setUiState("transcribing");
    try {
      const result = await api.voice.transcribe(s.id, blob);
      setPreview(result.text);
      setUiState("preview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transcription failed");
      setUiState("error");
    }
  }

  function stopSpeech() {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      audioRef.current = null;
    }
  }

  async function interrupt() {
    stopSpeech();
    const s = session ?? (await ensureSession());
    await api.voice.interrupt(s.id);
    setUiState("idle");
  }

  async function playSpeech(reply: VoiceReply) {
    const speech = reply.speech;
    if (!speech?.audio_base64) {
      if (speech?.unavailable_reason) {
        setError(`Audio unavailable: ${speech.unavailable_reason} (showing text only)`);
      }
      setUiState("idle");
      return;
    }
    stopSpeech();
    setUiState("speaking");
    const mime = speech.format === "wav" ? "audio/wav" : "audio/mpeg";
    const src = `data:${mime};base64,${speech.audio_base64}`;
    const audio = new Audio(src);
    audioRef.current = audio;
    audio.onended = () => setUiState("idle");
    audio.onerror = () => {
      setError("Audio playback failed — text reply is still available.");
      setUiState("idle");
    };
    try {
      await audio.play();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not play audio");
      setUiState("idle");
    }
  }

  async function submitText(opts?: { confirm?: boolean }) {
    const text = preview.trim();
    if (!text) return;
    stopSpeech();
    const s = await ensureSession();
    setUiState("processing");
    setError(null);
    try {
      await api.voice.interrupt(s.id);
      const reply = await api.voice.submitTurn(s.id, {
        text,
        client_request_id: uid(),
        confirm_execution: Boolean(opts?.confirm),
        speak: autoSpeak,
      });
      setPending(reply.pending_action);
      setPreview("");
      await refreshSession(s.id);
      if (autoSpeak) {
        await playSpeech(reply);
      } else {
        setUiState("idle");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Turn failed");
      setUiState("error");
    }
  }

  async function applySettings() {
    const s = await ensureSession();
    const updated = await api.voice.updateSettings(s.id, {
      tts_voice: ttsVoice,
      tts_speed: ttsSpeed,
      auto_speak: autoSpeak,
    });
    setSession(updated);
  }

  async function cancelSession() {
    stopSpeech();
    await cancelRecording();
    if (!session) return;
    const cancelled = await api.voice.cancel(session.id);
    setSession(cancelled);
    setTurns([]);
    setUiState("idle");
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
      <Card>
        <CardHeader
          title="Voice channel"
          description="Push-to-talk into existing IntentRouter, memory, and orchestration. Speech is never approval."
        />
        <CardBody className="space-y-4">
          {status ? (
            <div className="flex flex-wrap gap-2 text-xs">
              <Badge variant={status.voice_enabled ? "success" : "warning"}>
                voice {status.voice_enabled ? "on" : "off"}
              </Badge>
              <Badge variant={status.stt_configured ? "info" : "muted"}>
                STT {status.stt_provider}
              </Badge>
              <Badge variant={status.tts_configured ? "info" : "muted"}>
                TTS {status.tts_provider}
              </Badge>
              <Badge variant="muted">always-on: no</Badge>
            </div>
          ) : null}

          {recordingActive ? (
            <p className="rounded-md border border-rose-500/35 bg-rose-500/12 px-3 py-2 text-sm text-rose-200">
              Recording active — release to transcribe, or cancel to discard.
            </p>
          ) : null}

          {error ? <p className="text-sm text-rose-300">{error}</p> : null}

          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="default">{uiState}</Badge>
            {uiState === "recording" ? (
              <>
                <Button type="button" onClick={stopRecording}>
                  Stop &amp; transcribe
                </Button>
                <Button type="button" variant="secondary" onClick={() => void cancelRecording()}>
                  Cancel recording
                </Button>
              </>
            ) : (
              <Button
                type="button"
                onClick={() => void startRecording()}
                disabled={uiState === "transcribing" || uiState === "processing"}
              >
                Hold-free push-to-talk
              </Button>
            )}
            <Button type="button" variant="secondary" onClick={() => void interrupt()}>
              Interrupt speech
            </Button>
            <Button type="button" variant="ghost" onClick={() => void cancelSession()}>
              End session
            </Button>
          </div>

          <div>
            <Label htmlFor="preview">Transcription preview (editable)</Label>
            <TextArea
              id="preview"
              value={preview}
              onChange={(e) => setPreview(e.target.value)}
              placeholder="Record speech or type an utterance…"
            />
            <div className="mt-2 flex flex-wrap gap-2">
              <Button
                type="button"
                onClick={() => void submitText()}
                disabled={!preview.trim() || uiState === "processing"}
              >
                Submit to DevOS
              </Button>
              {pending?.kind === "execution_plan" ? (
                <Button type="button" variant="secondary" onClick={() => void submitText({ confirm: true })}>
                  Confirm draft plan
                </Button>
              ) : null}
            </div>
          </div>

          {pending ? (
            <div className="rounded-md border border-amber-500/35 bg-amber-500/12 p-3 text-sm text-amber-100">
              <p className="font-medium text-amber-200">Pending confirmation</p>
              <p className="mt-1 text-amber-100/90">{pending.summary}</p>
              {pending.execution_session_id ? (
                <Link
                  className="mt-2 inline-block text-[#53DFFF] underline hover:text-[#7CE8FF]"
                  href={`/execution/${pending.execution_session_id}`}
                >
                  Open execution for approval
                </Link>
              ) : null}
            </div>
          ) : null}

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
              Conversation transcript
            </p>
            <ul className="mt-2 max-h-80 space-y-2 overflow-auto">
              {turns.map((t) => (
                <li key={t.id} className="rounded-md border border-slate-400/15 p-2 text-sm">
                  <div className="flex gap-2">
                    <Badge variant={t.role === "user" ? "info" : "success"}>{t.role}</Badge>
                    {t.requires_approval ? <Badge variant="warning">approval</Badge> : null}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-200">{t.text}</p>
                  {t.tts_unavailable_reason ? (
                    <p className="mt-1 text-[11px] text-slate-500">
                      TTS unavailable: {t.tts_unavailable_reason}
                    </p>
                  ) : null}
                </li>
              ))}
              {turns.length === 0 ? (
                <li className="text-sm text-slate-500">No turns yet.</li>
              ) : null}
            </ul>
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Voice settings" description="Session + provider options" />
        <CardBody className="space-y-3">
          <div>
            <Label htmlFor="project">Project</Label>
            <Select
              id="project"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
            >
              <option value="">None</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="voice">TTS voice</Label>
            <Select id="voice" value={ttsVoice} onChange={(e) => setTtsVoice(e.target.value)}>
              {["alloy", "echo", "fable", "onyx", "nova", "shimmer"].map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="speed">Speech speed ({ttsSpeed.toFixed(1)})</Label>
            <Input
              id="speed"
              type="range"
              min={0.5}
              max={2}
              step={0.1}
              value={ttsSpeed}
              onChange={(e) => setTtsSpeed(Number(e.target.value))}
            />
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-300">
            <input
              type="checkbox"
              checked={autoSpeak}
              onChange={(e) => setAutoSpeak(e.target.checked)}
            />
            Auto-speak assistant replies
          </label>
          <Button type="button" variant="secondary" onClick={() => void applySettings()}>
            Save session settings
          </Button>
          {status?.audio_retention ? (
            <p className="text-[11px] leading-relaxed text-slate-500">{status.audio_retention}</p>
          ) : null}
          <p className="text-[11px] text-slate-500">
            Typed Autonomous Dev and Integration Center remain independent of voice availability.
          </p>
        </CardBody>
      </Card>
    </div>
  );
}
