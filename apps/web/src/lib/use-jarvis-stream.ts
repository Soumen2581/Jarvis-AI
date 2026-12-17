"use client";

import {
  createContext,
  createElement,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import { api, type AssistantOrbState } from "@/lib/api";

export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  return reduced;
}

/** Tracks whether the browser tab is visible so WebGL/canvas loops pause off-screen (M4 16 GB). */
export function usePageVisible(): boolean {
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const update = () => setVisible(document.visibilityState === "visible");
    update();
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  return visible;
}

export type JarvisStreamEvent = {
  id: number;
  event: string;
  timestamp: string;
  [key: string]: unknown;
};

type JarvisStreamValue = {
  connected: boolean;
  orbState: AssistantOrbState;
  setOrbState: Dispatch<SetStateAction<AssistantOrbState>>;
  audioLevel: number;
  detail: string | null;
  recentEvents: JarvisStreamEvent[];
};

const SUBSCRIBED_EVENTS = [
  "voice.listening",
  "voice.wake_detected",
  "voice.transcription_started",
  "voice.transcription_completed",
  "assistant.thinking",
  "assistant.speaking",
  "assistant.interrupted",
  "voice.error",
  "agent.started",
  "agent.queued",
  "agent.completed",
  "agent.cancelled",
  "agent.stopping",
  "agent.error",
  "agent.inference_started",
  "agent.inference_completed",
  "agent.tool_started",
  "agent.tool_completed",
  "agent.subagent_started",
  "agent.subagent_completed",
  "agent.approval_required",
  "agent.approval_responded",
  "agent.steered",
  "agent.trace_step",
  "agent.trace_completed",
  "agent.security_block",
] as const;

const JarvisStreamContext = createContext<JarvisStreamValue | null>(null);

function useJarvisStreamSource(initialState: AssistantOrbState = "initializing"): JarvisStreamValue {
  const [connected, setConnected] = useState(false);
  const [orbState, setOrbState] = useState<AssistantOrbState>(initialState);
  const [audioLevel, setAudioLevel] = useState(0);
  const [detail, setDetail] = useState<string | null>(null);
  const [recentEvents, setRecentEvents] = useState<JarvisStreamEvent[]>([]);
  const lastEventIdRef = useRef<number | null>(null);

  useEffect(() => {
    let closed = false;
    let source: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    const bumpLastEventId = (candidate: unknown) => {
      const n = Number(candidate);
      if (Number.isFinite(n) && n > 0 && (lastEventIdRef.current === null || n > lastEventIdRef.current)) {
        lastEventIdRef.current = n;
      }
    };

    const connect = () => {
      if (closed) return;
      try {
        source = new EventSource(api.jarvis.streamUrl(lastEventIdRef.current), {
          withCredentials: true,
        });
      } catch {
        setConnected(false);
        return;
      }

      source.onopen = () => {
        attempt = 0;
        setConnected(true);
      };

      const onState: EventListener = (ev) => {
        const msg = ev as MessageEvent<string>;
        try {
          const parsed = JSON.parse(msg.data) as {
            id?: number;
            state?: AssistantOrbState;
            detail?: string;
            audio_level?: number;
            snapshot?: boolean;
          };
          if (!parsed.snapshot) {
            bumpLastEventId(msg.lastEventId || parsed.id);
          }
          if (parsed.state) setOrbState(parsed.state);
          if (typeof parsed.detail === "string") setDetail(parsed.detail);
          else if (parsed.state === "idle" || parsed.state === "offline") setDetail(null);
          if (typeof parsed.audio_level === "number") setAudioLevel(parsed.audio_level);
          if (parsed.state === "idle" || parsed.state === "offline" || parsed.state === "interrupted") {
            setAudioLevel(0);
          }
        } catch {
          // ignore malformed payload
        }
      };

      const recordEvent = (eventName: string): EventListener => (ev) => {
        const msg = ev as MessageEvent<string>;
        try {
          const parsed = JSON.parse(msg.data) as Record<string, unknown>;
          const evId = Number(msg.lastEventId || parsed.id || Date.now());
          bumpLastEventId(evId);
          const item: JarvisStreamEvent = {
            id: evId,
            event: eventName,
            timestamp: String(parsed.timestamp ?? new Date().toISOString()),
            ...parsed,
          };
          setRecentEvents((prev) => {
            if (prev.some((existing) => existing.id === item.id && existing.event === item.event)) {
              return prev;
            }
            return [item, ...prev].slice(0, 40);
          });
        } catch {
          // ignore malformed payload
        }
      };

      source.addEventListener("assistant.state", onState);
      for (const name of SUBSCRIBED_EVENTS) {
        source.addEventListener(name, recordEvent(name));
      }

      source.onerror = () => {
        setConnected(false);
        source?.close();
        source = null;
        if (!closed) {
          const delay = Math.min(15000, 1000 * 2 ** Math.min(attempt, 4));
          attempt += 1;
          retryTimer = setTimeout(connect, delay);
        }
      };
    };

    connect();
    return () => {
      closed = true;
      if (retryTimer) clearTimeout(retryTimer);
      source?.close();
    };
  }, []);

  return useMemo(
    () => ({ connected, orbState, setOrbState, audioLevel, detail, recentEvents }),
    [connected, orbState, audioLevel, detail, recentEvents],
  );
}

/** Single shared multiplexed SSE connection across the entire app shell. */
export function JarvisStreamProvider({ children }: { children: ReactNode }) {
  const value = useJarvisStreamSource("initializing");
  return createElement(JarvisStreamContext.Provider, { value }, children);
}

const FALLBACK_STREAM: JarvisStreamValue = {
  connected: false,
  orbState: "offline",
  setOrbState: () => undefined,
  audioLevel: 0,
  detail: null,
  recentEvents: [],
};

/** Subscribe to the shared JARVIS SSE stream mounted in RootLayout. */
export function useJarvisStream(): JarvisStreamValue {
  const ctx = useContext(JarvisStreamContext);
  return ctx ?? FALLBACK_STREAM;
}
