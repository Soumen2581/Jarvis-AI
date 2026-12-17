"use client";

import { useEffect, useRef, useState } from "react";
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

export type JarvisStreamEvent = {
  id: number;
  event: string;
  timestamp: string;
  [key: string]: unknown;
};

export function useJarvisStream(initialState: AssistantOrbState = "initializing") {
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
            state?: AssistantOrbState;
            detail?: string;
            audio_level?: number;
          };
          if (parsed.state) setOrbState(parsed.state);
          if (typeof parsed.detail === "string") setDetail(parsed.detail);
          if (typeof parsed.audio_level === "number") setAudioLevel(parsed.audio_level);
          if (parsed.state === "idle" || parsed.state === "offline") setAudioLevel(0);
        } catch {
          // ignore malformed payload
        }
      };

      const recordEvent = (eventName: string): EventListener => (ev) => {
        const msg = ev as MessageEvent<string>;
        try {
          const parsed = JSON.parse(msg.data) as Record<string, unknown>;
          const evId = Number(msg.lastEventId || parsed.id || Date.now());
          if (Number.isFinite(evId) && (lastEventIdRef.current === null || evId > lastEventIdRef.current)) {
            lastEventIdRef.current = evId;
          }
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
            return [item, ...prev].slice(0, 20);
          });
        } catch {
          // ignore malformed payload
        }
      };

      source.addEventListener("assistant.state", onState);
      for (const name of [
        "voice.listening",
        "voice.wake_detected",
        "voice.transcription_started",
        "voice.transcription_completed",
        "assistant.thinking",
        "assistant.speaking",
        "assistant.interrupted",
        "voice.error",
        "agent.started",
        "agent.completed",
        "agent.error",
      ]) {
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

  return { connected, orbState, setOrbState, audioLevel, detail, recentEvents };
}
