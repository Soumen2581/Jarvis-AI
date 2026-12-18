"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import {
  api,
  type Conversation,
  type Project,
  type VoiceReply,
  type VoiceStatus,
} from "@/lib/api";
import { useJarvisStream } from "@/lib/use-jarvis-stream";
import { useWakeWord } from "@/lib/use-wake-word";

type UiState =
  | "idle"
  | "listening"
  | "transcribing"
  | "preview"
  | "processing"
  | "reasoning"
  | "speaking"
  | "interrupted"
  | "error";

type LocalTurn = {
  id: string;
  role: "user" | "assistant";
  text: string;
  runtime?: string;
  model?: string;
  ttsUnavailableReason?: string | null;
};

type SinkCapableAudio = HTMLAudioElement & {
  setSinkId?: (sinkId: string) => Promise<void>;
};

const VAD_SPEECH_THRESHOLD = 0.025;
const VAD_SILENCE_MS = 1500;

function preferredRecorderMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) return "audio/webm;codecs=opus";
  if (MediaRecorder.isTypeSupported("audio/mp4")) return "audio/mp4";
  return "";
}

function uid(): string {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `v-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function VoiceConsole({
  projects,
  initialStatus,
}: {
  projects: Project[];
  initialStatus: VoiceStatus | null;
}) {
  const [status, setStatus] = useState(initialStatus);
  const [projectId, setProjectId] = useState(projects[0]?.id ?? "");
  const [sessionId] = useState(() => `voice-ui-${uid().slice(0, 12)}`);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string>("");
  const [threadPersisted, setThreadPersisted] = useState<boolean | null>(null);
  const [turns, setTurns] = useState<LocalTurn[]>([]);
  const [streamingText, setStreamingText] = useState("");
  const [streamingMeta, setStreamingMeta] = useState<{ runtime?: string; model?: string } | null>(null);
  const [uiState, setUiState] = useState<UiState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState("");
  const [recordingActive, setRecordingActive] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [vadAutoStop, setVadAutoStop] = useState(true);
  const [vadDetectedSpeech, setVadDetectedSpeech] = useState(false);

  const [autoSpeak, setAutoSpeak] = useState(true);
  const [ttsVoice, setTtsVoice] = useState(initialStatus?.tts_voices?.[0] ?? "Daniel");
  const [ttsSpeed, setTtsSpeed] = useState(1);

  const wake = useWakeWord();
  const wakeEnabled = wake.enabled;
  const wakeAwaitingCommand = wake.awaitingCommand;
  const wakeMicLevel = wake.micLevel;
  const wakeNote = wake.note;

  const [inputDevices, setInputDevices] = useState<MediaDeviceInfo[]>([]);
  const [outputDevices, setOutputDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedMicId, setSelectedMicId] = useState("");
  const [selectedSpeakerId, setSelectedSpeakerId] = useState("");

  const { connected: streamConnected, orbState } = useJarvisStream();

  const mediaRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const lastStatePushRef = useRef(0);
  const vadAutoStopRef = useRef(vadAutoStop);
  useEffect(() => {
    vadAutoStopRef.current = vadAutoStop;
  }, [vadAutoStop]);

  const submitTextRef = useRef<(overrideText?: string) => Promise<void>>(async () => undefined);

  const sendOrbState = useCallback(
    (
      event:
        | "voice.listening"
        | "voice.transcription_started"
        | "assistant.speaking"
        | "assistant.interrupted"
        | "voice.error"
        | "idle",
      opts?: { audio_level?: number; detail?: string },
    ) => {
      void api.voice
        .sendState({
          event,
          session_id: sessionId,
          ...opts,
        })
        .catch(() => undefined);
    },
    [sessionId],
  );

  const refreshDevices = useCallback(async () => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.enumerateDevices) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const inputs = devices.filter((d) => d.kind === "audioinput");
      const outputs = devices.filter((d) => d.kind === "audiooutput");
      setInputDevices(inputs);
      setOutputDevices(outputs);
    } catch {
      // Browser blocked device enumeration prior to permission
    }
  }, []);

  const refreshConversations = useCallback(async () => {
    try {
      const list = await api.assistant.listConversations(projectId || undefined);
      setConversations(list.slice(0, 20));
    } catch {
      // DB may be offline; voice falls back cleanly to stateless streaming.
    }
  }, [projectId]);

  const selectConversation = useCallback(async (id: string) => {
    setConversationId(id);
    if (!id) {
      setTurns([]);
      setThreadPersisted(null);
      return;
    }
    try {
      const conv = await api.assistant.getConversation(id);
      setThreadPersisted(true);
      const loaded: LocalTurn[] = (conv.messages ?? [])
        .filter((m) => m.role === "user" || m.role === "assistant")
        .slice(-24)
        .map((m) => ({
          id: m.id,
          role: m.role as "user" | "assistant",
          text: m.content,
        }));
      setTurns(loaded);
    } catch {
      setError("Could not load selected conversation.");
    }
  }, []);

  useEffect(() => {
    void refreshConversations();
  }, [refreshConversations]);

  useEffect(() => {
    let active = true;
    void api.voice
      .status()
      .then((s) => {
        if (!active) return;
        setStatus(s);
        if (s.tts_voices?.length) {
          setTtsVoice((prev) => (s.tts_voices?.includes(prev) ? prev : s.tts_voices![0]));
        }
      })
      .catch(() => null);
    if (typeof navigator !== "undefined" && navigator.mediaDevices?.enumerateDevices) {
      void navigator.mediaDevices
        .enumerateDevices()
        .then((devices) => {
          if (!active) return;
          setInputDevices(devices.filter((d) => d.kind === "audioinput"));
          setOutputDevices(devices.filter((d) => d.kind === "audiooutput"));
        })
        .catch(() => undefined);
    }
    return () => {
      active = false;
    };
  }, []);

  const stopVad = useCallback(async () => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (audioCtxRef.current) {
      try {
        await audioCtxRef.current.close();
      } catch {
        // ignore already closed
      }
      audioCtxRef.current = null;
    }
    setMicLevel(0);
    setVadDetectedSpeech(false);
  }, []);

  const stopTracks = useCallback(async () => {
    await stopVad();
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setRecordingActive(false);
  }, [stopVad]);

  const stopSpeech = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.onplay = null;
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      audioRef.current = null;
      wake.bumpCooldown(500);
    }
  }, [wake]);

  // Bind shell-wide wake-word command handler & busy guard while mounted on /voice.
  // Intentionally do NOT call wake.stop() on unmount so listening persists across routes.
  useEffect(() => {
    wake.setCommandHandler(async (cmd) => {
      await submitTextRef.current(cmd);
    });
    wake.setBusyChecker(
      () =>
        audioRef.current !== null ||
        abortRef.current !== null ||
        mediaRef.current?.state === "recording",
    );
    return () => {
      wake.setCommandHandler(null);
      wake.setBusyChecker(null);
      abortRef.current?.abort();
      stopSpeech();
      void stopTracks();
    };
  }, [stopSpeech, stopTracks, wake]);

  const playSpeech = useCallback(
    async (speech: VoiceReply["speech"]) => {
      if (!speech?.audio_base64) {
        if (speech?.unavailable_reason) {
          setError(`Audio unavailable: ${speech.unavailable_reason} (text reply shown).`);
        }
        setUiState("idle");
        sendOrbState("idle");
        return;
      }
      stopSpeech();
      const mime = speech.format === "wav" ? "audio/wav" : "audio/mpeg";
      const audio = new Audio(`data:${mime};base64,${speech.audio_base64}`) as SinkCapableAudio;
      if (selectedSpeakerId && typeof audio.setSinkId === "function") {
        try {
          await audio.setSinkId(selectedSpeakerId);
        } catch {
          // Fallback to default output device
        }
      }
      audioRef.current = audio;
      audio.onplay = () => {
        setUiState("speaking");
        sendOrbState("assistant.speaking", { detail: `voice · ${speech.provider}` });
      };
      audio.onended = () => {
        audioRef.current = null;
        wake.bumpCooldown(500);
        setUiState("idle");
        sendOrbState("idle");
      };
      audio.onerror = () => {
        audioRef.current = null;
        wake.bumpCooldown(500);
        setError("Audio playback failed — text reply is still available.");
        setUiState("error");
        sendOrbState("voice.error", { detail: "Audio playback failed" });
      };
      try {
        await audio.play();
      } catch (err) {
        audioRef.current = null;
        const msg = err instanceof Error ? err.message : "Could not play audio";
        setError(msg);
        setUiState("error");
        sendOrbState("voice.error", { detail: msg });
      }
    },
    [selectedSpeakerId, sendOrbState, stopSpeech],
  );

  const transcribeBlob = useCallback(
    async (blob: Blob) => {
      if (blob.size === 0) {
        setError("Recorded audio was empty.");
        setUiState("idle");
        sendOrbState("idle");
        return;
      }
      setUiState("transcribing");
      try {
        const result = await api.voice.transcribeDirect(blob);
        setPreview(result.text);
        setUiState("preview");
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Transcription failed";
        setError(msg);
        setUiState("error");
      }
    },
    [sendOrbState],
  );

  const stopRecording = useCallback(() => {
    const rec = mediaRef.current;
    if (rec && rec.state !== "inactive") {
      rec.stop();
    } else {
      void stopTracks();
      setUiState("idle");
      sendOrbState("idle");
    }
  }, [sendOrbState, stopTracks]);

  const startVadLoop = useCallback(
    (stream: MediaStream) => {
      if (typeof window === "undefined") return;
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      const buf = new Float32Array(analyser.fftSize);

      let heardSpeech = false;
      let lastSpeechAt = performance.now();

      const tick = () => {
        if (!streamRef.current) return;
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i += 1) {
          sum += buf[i] * buf[i];
        }
        const rms = Math.sqrt(sum / buf.length);
        const normalized = Math.min(1, rms * 6);
        setMicLevel(normalized);

        const now = performance.now();
        if (rms >= VAD_SPEECH_THRESHOLD) {
          if (!heardSpeech) {
            heardSpeech = true;
            setVadDetectedSpeech(true);
          }
          lastSpeechAt = now;
        } else if (heardSpeech && vadAutoStopRef.current && now - lastSpeechAt >= VAD_SILENCE_MS) {
          stopRecording();
          return;
        }

        if (now - lastStatePushRef.current >= 180) {
          lastStatePushRef.current = now;
          sendOrbState("voice.listening", { audio_level: Number(normalized.toFixed(2)) });
        }
        rafRef.current = requestAnimationFrame(tick);
      };
      rafRef.current = requestAnimationFrame(tick);
    },
    [sendOrbState, stopRecording],
  );

  async function startRecording() {
    setError(null);
    stopSpeech();
    abortRef.current?.abort();
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        setError("Microphone API unavailable in this browser.");
        setUiState("error");
        return;
      }
      const constraints: MediaStreamConstraints = {
        audio: selectedMicId ? { deviceId: { exact: selectedMicId } } : true,
      };
      const stream = await navigator.mediaDevices.getUserMedia(constraints);
      streamRef.current = stream;
      await refreshDevices();

      const preferredMime = preferredRecorderMime();
      const recorder = preferredMime ? new MediaRecorder(stream, { mimeType: preferredMime }) : new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        void (async () => {
          const mimeType = recorder.mimeType || "audio/webm";
          const blob = new Blob(chunksRef.current, { type: mimeType });
          chunksRef.current = [];
          await stopTracks();
          await transcribeBlob(blob);
        })();
      };
      mediaRef.current = recorder;
      recorder.start(250);
      setRecordingActive(true);
      setUiState("listening");
      sendOrbState("voice.listening", { audio_level: 0.1, detail: "voice · microphone active" });
      startVadLoop(stream);
    } catch (err) {
      await stopTracks();
      const msg =
        err instanceof Error ? `Microphone permission/error: ${err.message}` : "Microphone permission denied";
      setError(msg);
      setUiState("error");
      sendOrbState("voice.error", { detail: msg });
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
    sendOrbState("idle");
  }

  async function interrupt() {
    abortRef.current?.abort();
    abortRef.current = null;
    stopSpeech();
    if (recordingActive) {
      await cancelRecording();
    }
    wake.cancelAwaiting();
    setStreamingText("");
    setStreamingMeta(null);
    setUiState("interrupted");
    try {
      await api.voice.interruptDirect({ session_id: sessionId });
    } catch {
      // surfaced locally
    }
  }

  async function toggleWakeListener() {
    if (!wake.enabled && !status?.stt_configured) {
      setError("Speech-to-text must be configured before enabling wake-word listening.");
      return;
    }
    setError(null);
    if (!wake.enabled && recordingActive) {
      await cancelRecording();
    }
    await wake.toggle({ deviceId: selectedMicId, sessionId });
    await refreshDevices();
  }

  async function submitText(overrideText?: string) {
    const text = (overrideText ?? preview).trim();
    if (!text) return;
    stopSpeech();
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setError(null);
    setPreview("");
    setStreamingText("");
    setStreamingMeta(null);
    setUiState("processing");
    setTurns((prev) => [...prev, { id: uid(), role: "user", text }]);

    let accumulated = "";
    let resolvedRuntime: string | undefined;
    let resolvedModel: string | undefined;
    let pendingSpeech: VoiceReply["speech"] | null = null;
    let finishedOk = false;

    try {
      const res = await fetch(api.voice.streamUrl, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({
          text,
          session_id: sessionId,
          conversation_id: conversationId || undefined,
          project_id: projectId || undefined,
          persist: true,
          speak: autoSpeak,
          tts_voice: ttsVoice,
          tts_speed: ttsSpeed,
        }),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        const detail = await res.text().catch(() => "");
        throw new Error(detail || `Voice stream failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";
        for (const frame of frames) {
          let eventName = "message";
          const dataLines: string[] = [];
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
          }
          if (!dataLines.length) continue;
          let parsed: Record<string, unknown> = {};
          try {
            parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
          } catch {
            continue;
          }
          if (eventName === "status") {
            const phase = String(parsed.phase ?? "");
            if (typeof parsed.conversation_id === "string" && parsed.conversation_id) {
              setConversationId(parsed.conversation_id);
            }
            if (typeof parsed.persisted === "boolean") {
              setThreadPersisted(parsed.persisted);
            }
            if (phase === "reasoning") setUiState("reasoning");
            else if (phase === "routing" || phase === "synthesizing") setUiState("processing");
          } else if (eventName === "delta") {
            const tok = String(parsed.delta ?? "");
            accumulated += tok;
            resolvedRuntime = typeof parsed.runtime === "string" ? parsed.runtime : resolvedRuntime;
            resolvedModel = typeof parsed.model === "string" ? parsed.model : resolvedModel;
            setStreamingText(accumulated);
            setStreamingMeta({ runtime: resolvedRuntime, model: resolvedModel });
            setUiState("reasoning");
          } else if (eventName === "message") {
            if (!accumulated && typeof parsed.content === "string" && parsed.content) {
              accumulated = parsed.content;
            }
            if (typeof parsed.runtime === "string") resolvedRuntime = parsed.runtime;
            if (typeof parsed.model === "string") resolvedModel = parsed.model;
          } else if (eventName === "audio") {
            pendingSpeech = parsed as VoiceReply["speech"];
          } else if (eventName === "error") {
            const msg = String(parsed.detail ?? "Hermes voice turn failed.");
            setError(msg);
            setUiState("error");
          } else if (eventName === "interrupted") {
            setUiState("interrupted");
          } else if (eventName === "done") {
            finishedOk = Boolean(parsed.ok);
            if (typeof parsed.conversation_id === "string" && parsed.conversation_id) {
              setConversationId(parsed.conversation_id);
            }
            if (typeof parsed.persisted === "boolean") {
              setThreadPersisted(parsed.persisted);
            }
            if (!accumulated && typeof parsed.text === "string") {
              accumulated = parsed.text;
            }
          }
        }
      }

      if (accumulated) {
        setTurns((prev) => [
          ...prev,
          {
            id: uid(),
            role: "assistant",
            text: accumulated,
            runtime: resolvedRuntime,
            model: resolvedModel,
            ttsUnavailableReason: pendingSpeech?.unavailable_reason ?? null,
          },
        ]);
      }
      setStreamingText("");
      setStreamingMeta(null);
      if (finishedOk) {
        void refreshConversations();
      }

      if (finishedOk && autoSpeak && pendingSpeech) {
        await playSpeech(pendingSpeech);
      } else if (finishedOk) {
        setUiState("idle");
      }
    } catch (err) {
      setStreamingText("");
      setStreamingMeta(null);
      if (controller.signal.aborted) {
        setUiState("interrupted");
        return;
      }
      const msg = err instanceof Error ? err.message : "Voice turn failed";
      setError(msg);
      setUiState("error");
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
    }
  }
  submitTextRef.current = submitText;

  async function testTtsPlayback(sample?: string) {
    setError(null);
    const phrase = (sample || "All systems nominal. J.A.R.V.I.S. voice playback is active.").trim();
    try {
      const speech = await api.voice.speakDirect({ text: phrase, voice: ttsVoice, speed: ttsSpeed });
      await playSpeech(speech);
    } catch (err) {
      setError(err instanceof Error ? err.message : "TTS synthesis failed");
      setUiState("error");
    }
  }

  const busy = uiState === "transcribing" || uiState === "processing" || uiState === "reasoning";
  const voiceOptions = status?.tts_voices?.length
    ? status.tts_voices
    : ["Daniel", "Samantha", "alloy", "nova"];

  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
      <Card>
        <CardHeader
          title="Voice channel"
          description="Microphone → STT → DevOS → Hermes (streaming) → TTS → Playback. No direct browser access to Hermes."
          action={
            <Badge variant={streamConnected ? "success" : "muted"}>
              Orb: {orbState}
            </Badge>
          }
        />
        <CardBody className="space-y-4">
          {status ? (
            <div className="flex flex-wrap gap-2 text-xs">
              <Badge variant={status.voice_enabled ? "success" : "warning"}>
                voice {status.voice_enabled ? "on" : "off"}
              </Badge>
              <Badge variant={status.active_runtime === "hermes" ? "info" : "muted"}>
                runtime: {status.active_runtime ?? "unknown"}
              </Badge>
              <Badge variant={status.stt_configured ? "info" : "muted"}>
                STT: {status.stt_provider}
              </Badge>
              <Badge variant={status.tts_configured ? "info" : "muted"}>
                TTS: {status.tts_provider}
              </Badge>
              <Badge variant={wakeEnabled ? "success" : "muted"}>
                wake-word: {wakeEnabled ? (wakeAwaitingCommand ? "listening" : "on") : "off"}
              </Badge>
              {threadPersisted !== null ? (
                <Badge variant={threadPersisted ? "success" : "warning"}>
                  thread: {threadPersisted ? "saved" : "stateless"}
                </Badge>
              ) : null}
            </div>
          ) : null}

          {wakeEnabled && !recordingActive ? (
            <div
              className={`space-y-2 rounded-md border px-3 py-2 text-xs ${
                wakeAwaitingCommand
                  ? "border-emerald-400/45 bg-emerald-500/12 text-emerald-100"
                  : "border-[#53DFFF]/35 bg-[#53DFFF]/10 text-[#D8F6FF]"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2">
                  <span
                    className={`h-2 w-2 rounded-full ${
                      wakeAwaitingCommand
                        ? "animate-pulse bg-emerald-400 shadow-[0_0_8px_#34d399]"
                        : "animate-pulse bg-[#53DFFF] shadow-[0_0_8px_#53DFFF]"
                    }`}
                  />
                  {wakeNote ?? 'Listening for "Hey Jarvis"'}
                </span>
                <span className="font-mono">{Math.round(wakeMicLevel * 100)}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-950/70">
                <div
                  className={`h-full transition-[width] duration-100 ${
                    wakeAwaitingCommand ? "bg-emerald-400" : "bg-[#53DFFF]"
                  }`}
                  style={{ width: `${Math.max(2, Math.round(wakeMicLevel * 100))}%` }}
                />
              </div>
            </div>
          ) : null}

          {recordingActive ? (
            <div className="space-y-2 rounded-md border border-rose-500/35 bg-rose-500/12 px-3 py-2 text-xs text-rose-200">
              <div className="flex items-center justify-between gap-2">
                <span>
                  Recording active (explicit user click)
                  {vadAutoStop ? ` · VAD ${vadDetectedSpeech ? "speech detected" : "waiting for speech"}` : ""}
                </span>
                <span className="font-mono">{Math.round(micLevel * 100)}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-rose-950/70">
                <div
                  className="h-full bg-rose-400 transition-[width] duration-75"
                  style={{ width: `${Math.max(2, Math.round(micLevel * 100))}%` }}
                />
              </div>
            </div>
          ) : null}

          {error || wake.error ? (
            <p className="text-xs text-rose-300 break-words">{error ?? wake.error}</p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="default">{uiState}</Badge>
            {recordingActive ? (
              <>
                <Button type="button" onClick={stopRecording}>
                  Stop &amp; transcribe
                </Button>
                <Button type="button" variant="secondary" onClick={() => void cancelRecording()}>
                  Cancel
                </Button>
              </>
            ) : (
              <>
                <Button type="button" onClick={() => void startRecording()} disabled={busy}>
                  Push-to-talk
                </Button>
                <Button
                  type="button"
                  variant={wakeEnabled ? "danger" : "secondary"}
                  onClick={() => void toggleWakeListener()}
                  disabled={!status?.stt_configured && !wakeEnabled}
                >
                  {wakeEnabled ? 'Stop wake-word' : 'Listen for "Hey Jarvis"'}
                </Button>
              </>
            )}
            <Button
              type="button"
              variant="danger"
              onClick={() => void interrupt()}
              disabled={!busy && uiState !== "speaking" && !recordingActive}
            >
              Stop / Interrupt
            </Button>
            <Button
              type="button"
              variant="secondary"
              onClick={() => void testTtsPlayback()}
              disabled={!status?.tts_configured || uiState === "speaking"}
            >
              Test TTS
            </Button>
          </div>

          <div>
            <Label htmlFor="preview">Transcription preview (editable)</Label>
            <TextArea
              id="preview"
              value={preview}
              onChange={(e) => setPreview(e.target.value)}
              placeholder="Click Push-to-talk or type an utterance to stream through Hermes…"
            />
            <div className="mt-2 flex flex-wrap gap-2">
              <Button type="button" onClick={() => void submitText()} disabled={!preview.trim() || busy}>
                {busy ? "Streaming…" : "Send to Hermes"}
              </Button>
            </div>
          </div>

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
              Conversation transcript
            </p>
            <ul className="mt-2 max-h-80 space-y-2 overflow-auto">
              {turns.map((t) => (
                <li key={t.id} className="rounded-md border border-slate-400/15 p-2.5 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant={t.role === "user" ? "info" : "success"}>{t.role}</Badge>
                      {t.runtime ? (
                        <span className="font-mono text-[10px] text-slate-400">
                          {t.runtime}
                          {t.model ? ` · ${t.model}` : ""}
                        </span>
                      ) : null}
                    </div>
                    {t.role === "assistant" && status?.tts_configured ? (
                      <button
                        type="button"
                        onClick={() => void testTtsPlayback(t.text)}
                        className="font-mono text-[10px] text-sky-300 underline hover:text-sky-200"
                      >
                        speak
                      </button>
                    ) : null}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-200">{t.text}</p>
                  {t.ttsUnavailableReason ? (
                    <p className="mt-1 text-[11px] text-slate-500">
                      TTS unavailable: {t.ttsUnavailableReason}
                    </p>
                  ) : null}
                </li>
              ))}
              {streamingText ? (
                <li className="rounded-md border border-sky-400/30 bg-sky-950/20 p-2.5 text-sm">
                  <div className="flex items-center gap-2">
                    <Badge variant="info">assistant · live</Badge>
                    {streamingMeta?.runtime ? (
                      <span className="font-mono text-[10px] text-sky-300">
                        {streamingMeta.runtime}
                        {streamingMeta.model ? ` · ${streamingMeta.model}` : ""}
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-100">{streamingText}</p>
                </li>
              ) : null}
              {turns.length === 0 && !streamingText ? (
                <li className="text-sm text-slate-500">No turns yet.</li>
              ) : null}
            </ul>
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Voice & audio settings" description="Devices, VAD, and TTS options" />
        <CardBody className="space-y-3">
          {projects.length > 0 ? (
            <div>
              <Label htmlFor="project">Project</Label>
              <Select id="project" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                <option value="">None</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </div>
          ) : null}

          <div>
            <Label htmlFor="voice-thread">Shared conversation</Label>
            <div className="flex gap-1.5">
              <Select
                id="voice-thread"
                value={conversationId}
                onChange={(e) => void selectConversation(e.target.value)}
              >
                <option value="">Auto (latest voice thread)</option>
                {conversations.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title.slice(0, 42)} ({c.channel})
                  </option>
                ))}
              </Select>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={async () => {
                  try {
                    const created = await api.assistant.createConversation({
                      project_id: projectId || undefined,
                      title: "Voice conversation",
                      channel: "voice",
                    });
                    setConversationId(created.id);
                    setTurns([]);
                    setThreadPersisted(true);
                    void refreshConversations();
                  } catch {
                    setConversationId("");
                    setTurns([]);
                  }
                }}
              >
                New
              </Button>
            </div>
            {conversationId ? (
              <div className="mt-1">
                <Link
                  href="/assistant"
                  className="text-[11px] text-[#53DFFF] hover:underline"
                >
                  Open shared thread in Assistant →
                </Link>
              </div>
            ) : null}
          </div>

          <div>
            <Label htmlFor="mic-device">Microphone input</Label>
            <Select
              id="mic-device"
              value={selectedMicId}
              onChange={(e) => setSelectedMicId(e.target.value)}
            >
              <option value="">System default microphone</option>
              {inputDevices.map((d, i) => (
                <option key={d.deviceId || `mic-${i}`} value={d.deviceId}>
                  {d.label || `Microphone ${i + 1}`}
                </option>
              ))}
            </Select>
          </div>

          <div>
            <Label htmlFor="speaker-device">Speaker output</Label>
            <Select
              id="speaker-device"
              value={selectedSpeakerId}
              onChange={(e) => setSelectedSpeakerId(e.target.value)}
            >
              <option value="">System default speaker</option>
              {outputDevices.map((d, i) => (
                <option key={d.deviceId || `spk-${i}`} value={d.deviceId}>
                  {d.label || `Speaker ${i + 1}`}
                </option>
              ))}
            </Select>
          </div>

          <Button type="button" variant="ghost" size="sm" onClick={() => void refreshDevices()}>
            Refresh audio devices
          </Button>

          <div>
            <Label htmlFor="voice">TTS voice</Label>
            <Select id="voice" value={ttsVoice} onChange={(e) => setTtsVoice(e.target.value)}>
              {voiceOptions.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </Select>
          </div>

          <div>
            <Label htmlFor="speed">Speech speed ({ttsSpeed.toFixed(1)}×)</Label>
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

          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={vadAutoStop}
              onChange={(e) => setVadAutoStop(e.target.checked)}
            />
            Auto-stop on silence (VAD, 1.5s)
          </label>

          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={autoSpeak}
              onChange={(e) => setAutoSpeak(e.target.checked)}
            />
            Auto-speak assistant replies
          </label>

          <div className="rounded-md border border-slate-400/15 bg-slate-950/60 p-2.5 text-[11px] leading-relaxed text-slate-400">
            <p className="font-medium text-slate-300">Safety guarantees</p>
            <p className="mt-1">
              Wake-word listening starts off by default on reload and stays 100% local across
              DevOS views while this tab is open — silence uses zero transcription calls, and
              non-wake speech is discarded without leaving your Mac. Microphone capture stops
              immediately when you click Stop, turn off the header pill, or close the tab. Speech
              never bypasses approvals.
            </p>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
