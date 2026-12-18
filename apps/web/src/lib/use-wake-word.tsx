"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

const WAKE_SPEECH_THRESHOLD = 0.018;
const WAKE_MIN_SPEECH_MS = 280;
const WAKE_MIN_BYTES = 1500;
const WAKE_WORD_RE = /\b(?:hey[\s,]+|ok(?:ay)?[\s,]+|yo[\s,]+)?(?:jarvis|j\.a\.r\.v\.i\.s\.?)\b/i;

function extractWakeCommand(raw: string): { matched: boolean; command: string } {
  const cleaned = raw.trim();
  const match = WAKE_WORD_RE.exec(cleaned);
  if (!match) return { matched: false, command: "" };
  const after = cleaned
    .slice(match.index + match[0].length)
    .replace(/^[\s,.:;!?-]+/, "")
    .trim();
  return { matched: true, command: after };
}

function isNonSpeechTranscript(raw: string): boolean {
  const t = raw.trim();
  if (!t) return true;
  if (/^[\[(][^\]\)]+[\])]$/.test(t)) return true;
  return /^(blank_audio|silence|music|applause|inaudible|you\.?|thank you\.?)$/i.test(t);
}

function playWakeChime(): void {
  if (typeof window === "undefined") return;
  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtx) return;
  try {
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const notes = [587.33, 880]; // D5 -> A5
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, now + idx * 0.075);
      gain.gain.setValueAtTime(0.0001, now + idx * 0.075);
      gain.gain.exponentialRampToValueAtTime(0.07, now + idx * 0.075 + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.075 + 0.14);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.075);
      osc.stop(now + idx * 0.075 + 0.15);
    });
    window.setTimeout(() => void ctx.close().catch(() => undefined), 400);
  } catch {
    // ignore autoplay restriction
  }
}

function preferredRecorderMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) return "audio/webm;codecs=opus";
  if (MediaRecorder.isTypeSupported("audio/mp4")) return "audio/mp4";
  return "";
}

export type WakeCommandHandler = (command: string) => Promise<void> | void;

export type WakeWordContextValue = {
  enabled: boolean;
  awaitingCommand: boolean;
  micLevel: number;
  note: string | null;
  error: string | null;
  deviceId: string;
  setDeviceId: (id: string) => void;
  start: (opts?: { deviceId?: string; sessionId?: string }) => Promise<void>;
  stop: () => Promise<void>;
  toggle: (opts?: { deviceId?: string; sessionId?: string }) => Promise<void>;
  cancelAwaiting: () => void;
  bumpCooldown: (ms?: number) => void;
  setBusyChecker: (fn: (() => boolean) | null) => void;
  setCommandHandler: (fn: WakeCommandHandler | null) => void;
};

const WakeWordContext = createContext<WakeWordContextValue | null>(null);

export function WakeWordProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [enabled, setEnabled] = useState(false);
  const [awaitingCommand, setAwaitingCommand] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deviceId, setDeviceId] = useState("");

  const enabledRef = useRef(false);
  const startingRef = useRef(false);
  const awaitingRef = useRef(false);
  const busyRef = useRef(false);
  const streamRef = useRef<MediaStream | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const recRef = useRef<MediaRecorder | null>(null);
  const cooldownUntilRef = useRef(0);
  const commandDeadlineRef = useRef(0);
  const sessionIdRef = useRef("wake-shell");
  const busyCheckerRef = useRef<(() => boolean) | null>(null);
  const commandHandlerRef = useRef<WakeCommandHandler | null>(null);

  const sendOrb = useCallback(
    (event: "voice.listening" | "voice.error" | "idle", opts?: { audio_level?: number; detail?: string }) => {
      void api.voice
        .sendState({ event, session_id: sessionIdRef.current, ...opts })
        .catch(() => undefined);
    },
    [],
  );

  const stop = useCallback(async () => {
    enabledRef.current = false;
    startingRef.current = false;
    awaitingRef.current = false;
    setEnabled(false);
    setAwaitingCommand(false);
    setMicLevel(0);
    setNote(null);
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    const rec = recRef.current;
    recRef.current = null;
    if (rec && rec.state !== "inactive") {
      rec.ondataavailable = null;
      rec.onstop = null;
      try {
        rec.stop();
      } catch {
        // ignore already stopped
      }
    }
    if (ctxRef.current) {
      try {
        await ctxRef.current.close();
      } catch {
        // ignore already closed
      }
      ctxRef.current = null;
    }
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  const dispatchCommand = useCallback(
    async (command: string) => {
      const handler = commandHandlerRef.current;
      if (handler) {
        await handler(command);
        return;
      }
      // On non-voice routes, hand off to the unified Assistant view.
      router.push(`/assistant?prompt=${encodeURIComponent(command)}`);
    },
    [router],
  );

  const start = useCallback(
    async (opts?: { deviceId?: string; sessionId?: string }) => {
      // Prevent duplicate microphone streams across concurrent calls or route navigations.
      if (enabledRef.current || startingRef.current) {
        return;
      }
      startingRef.current = true;
      setError(null);
      if (opts?.sessionId) sessionIdRef.current = opts.sessionId;
      const targetDevice = opts?.deviceId !== undefined ? opts.deviceId : deviceId;
      if (opts?.deviceId !== undefined) setDeviceId(opts.deviceId);

      try {
        if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
          setError("Microphone API unavailable in this browser.");
          startingRef.current = false;
          return;
        }
        const audioConstraint: MediaTrackConstraints = {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          ...(targetDevice ? { deviceId: { exact: targetDevice } } : {}),
        };
        const stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraint });
        if (!startingRef.current) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;

        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (!AudioCtx) {
          await stop();
          setError("Web Audio API unavailable in this browser.");
          return;
        }
        const ctx = new AudioCtx();
        ctxRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        source.connect(analyser);
        const buf = new Float32Array(analyser.fftSize);

        enabledRef.current = true;
        startingRef.current = false;
        awaitingRef.current = false;
        setEnabled(true);
        setAwaitingCommand(false);
        setNote('Say "Hey Jarvis" or "Jarvis, …"');

        let snippetStartedAt = 0;
        let speechMs = 0;
        let lastSpeechAt = 0;
        let lastTickAt = performance.now();
        let lastUiLevelAt = 0;

        const beginSnippet = (now: number) => {
          if (!streamRef.current || recRef.current) return;
          const mime = preferredRecorderMime();
          const rec = mime
            ? new MediaRecorder(streamRef.current, { mimeType: mime })
            : new MediaRecorder(streamRef.current);
          const chunks: Blob[] = [];
          const wasAwaiting = awaitingRef.current;
          snippetStartedAt = now;
          speechMs = 0;
          lastSpeechAt = now;

          rec.ondataavailable = (ev) => {
            if (ev.data.size > 0) chunks.push(ev.data);
          };
          rec.onstop = () => {
            recRef.current = null;
            if (!enabledRef.current) return;
            const capturedSpeechMs = speechMs;
            const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
            if (capturedSpeechMs < WAKE_MIN_SPEECH_MS || blob.size < WAKE_MIN_BYTES) return;

            busyRef.current = true;
            void (async () => {
              try {
                const res = await api.voice.transcribeDirect(blob, undefined, {
                  quiet: !wasAwaiting,
                });
                const text = (res.text || "").trim();
                if (!enabledRef.current || isNonSpeechTranscript(text)) return;

                if (wasAwaiting) {
                  awaitingRef.current = false;
                  setAwaitingCommand(false);
                  setNote(`Heard: "${text}"`);
                  await dispatchCommand(text);
                  if (enabledRef.current) {
                    setNote('Say "Hey Jarvis" or "Jarvis, …"');
                  }
                  return;
                }

                const { matched, command } = extractWakeCommand(text);
                if (!matched) return;

                playWakeChime();
                if (command && !isNonSpeechTranscript(command)) {
                  setNote(`Wake matched → "${command}"`);
                  sendOrb("voice.listening", {
                    audio_level: 0.35,
                    detail: `wake · ${command.slice(0, 60)}`,
                  });
                  await dispatchCommand(command);
                  if (enabledRef.current) {
                    setNote('Say "Hey Jarvis" or "Jarvis, …"');
                  }
                } else {
                  awaitingRef.current = true;
                  setAwaitingCommand(true);
                  commandDeadlineRef.current = performance.now() + 9000;
                  setNote("Yes? Speak your command…");
                  sendOrb("voice.listening", {
                    audio_level: 0.25,
                    detail: "wake word detected · listening",
                  });
                }
              } catch {
                if (wasAwaiting) {
                  awaitingRef.current = false;
                  setAwaitingCommand(false);
                  sendOrb("idle");
                }
              } finally {
                busyRef.current = false;
                cooldownUntilRef.current = Math.max(
                  cooldownUntilRef.current,
                  performance.now() + 250,
                );
              }
            })();
          };
          recRef.current = rec;
          rec.start(200);
        };

        const tick = () => {
          if (!enabledRef.current || !streamRef.current) return;
          const now = performance.now();
          const dt = Math.min(200, Math.max(0, now - lastTickAt));
          lastTickAt = now;

          analyser.getFloatTimeDomainData(buf);
          let sum = 0;
          for (let i = 0; i < buf.length; i += 1) {
            sum += buf[i] * buf[i];
          }
          const rms = Math.sqrt(sum / buf.length);
          const normalized = Math.min(1, rms * 6);
          if (now - lastUiLevelAt >= 100) {
            lastUiLevelAt = now;
            setMicLevel(normalized);
          }

          const externalBusy = busyCheckerRef.current ? busyCheckerRef.current() : false;
          if (busyRef.current || externalBusy || now < cooldownUntilRef.current) {
            rafRef.current = requestAnimationFrame(tick);
            return;
          }

          if (awaitingRef.current && !recRef.current && now > commandDeadlineRef.current) {
            awaitingRef.current = false;
            setAwaitingCommand(false);
            setNote('Timed out — say "Hey Jarvis"');
            sendOrb("idle");
          }

          if (rms >= WAKE_SPEECH_THRESHOLD) {
            if (!recRef.current) {
              beginSnippet(now);
            }
            speechMs += dt;
            lastSpeechAt = now;
          } else if (recRef.current) {
            const silenceLimit = awaitingRef.current ? 1400 : 850;
            const maxDuration = awaitingRef.current ? 12000 : 8000;
            if (now - lastSpeechAt >= silenceLimit || now - snippetStartedAt >= maxDuration) {
              try {
                recRef.current.stop();
              } catch {
                recRef.current = null;
              }
            }
          }

          rafRef.current = requestAnimationFrame(tick);
        };
        rafRef.current = requestAnimationFrame(tick);
      } catch (err) {
        await stop();
        const msg =
          err instanceof Error
            ? `Microphone permission/error: ${err.message}`
            : "Microphone permission denied";
        setError(msg);
        sendOrb("voice.error", { detail: msg });
      }
    },
    [deviceId, dispatchCommand, sendOrb, stop],
  );

  const toggle = useCallback(
    async (opts?: { deviceId?: string; sessionId?: string }) => {
      if (enabledRef.current || startingRef.current) {
        await stop();
        sendOrb("idle");
      } else {
        await start(opts);
      }
    },
    [sendOrb, start, stop],
  );

  const cancelAwaiting = useCallback(() => {
    if (awaitingRef.current) {
      awaitingRef.current = false;
      setAwaitingCommand(false);
    }
  }, []);

  const bumpCooldown = useCallback((ms = 500) => {
    cooldownUntilRef.current = Math.max(cooldownUntilRef.current, performance.now() + ms);
  }, []);

  const setBusyChecker = useCallback((fn: (() => boolean) | null) => {
    busyCheckerRef.current = fn;
  }, []);

  const setCommandHandler = useCallback((fn: WakeCommandHandler | null) => {
    commandHandlerRef.current = fn;
  }, []);

  // Always release microphone tracks immediately on tab close or provider unmount.
  useEffect(() => {
    const handleUnload = () => {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    };
    window.addEventListener("beforeunload", handleUnload);
    return () => {
      window.removeEventListener("beforeunload", handleUnload);
      void stop();
    };
  }, [stop]);

  const value = useMemo<WakeWordContextValue>(
    () => ({
      enabled,
      awaitingCommand,
      micLevel,
      note,
      error,
      deviceId,
      setDeviceId,
      start,
      stop,
      toggle,
      cancelAwaiting,
      bumpCooldown,
      setBusyChecker,
      setCommandHandler,
    }),
    [
      awaitingCommand,
      bumpCooldown,
      cancelAwaiting,
      deviceId,
      enabled,
      error,
      micLevel,
      note,
      setBusyChecker,
      setCommandHandler,
      start,
      stop,
      toggle,
    ],
  );

  return <WakeWordContext.Provider value={value}>{children}</WakeWordContext.Provider>;
}

export function useWakeWord(): WakeWordContextValue {
  const ctx = useContext(WakeWordContext);
  if (!ctx) {
    throw new Error("useWakeWord must be used within a WakeWordProvider");
  }
  return ctx;
}
