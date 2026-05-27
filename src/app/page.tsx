"use client";

import { useEffect, useRef, useState } from "react";
import {
  LiveAvatarSession,
  SessionEvent,
  SessionState,
  AgentEventsEnum,
} from "@heygen/liveavatar-web-sdk";

type Transcript = { who: "user" | "avatar"; text: string };

export default function Home() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const sessionRef = useRef<LiveAvatarSession | null>(null);
  const [state, setState] = useState<SessionState>(SessionState.INACTIVE);
  const [error, setError] = useState<string | null>(null);
  const [transcripts, setTranscripts] = useState<Transcript[]>([]);
  const [info, setInfo] = useState<{ sessionId?: string; isSandbox?: boolean }>(
    {},
  );

  async function start() {
    setError(null);
    setTranscripts([]);
    try {
      const r = await fetch("/api/liveavatar-token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await r.json();
      if (!r.ok || !data.sessionToken) {
        throw new Error(data.error ?? `HTTP ${r.status}`);
      }
      setInfo({ sessionId: data.sessionId, isSandbox: data.isSandbox });

      const session = new LiveAvatarSession(data.sessionToken, {
        voiceChat: true,
      });
      sessionRef.current = session;

      session.on(SessionEvent.SESSION_STATE_CHANGED, (s) => setState(s));
      session.on(SessionEvent.SESSION_STREAM_READY, () => {
        if (videoRef.current) session.attach(videoRef.current);
      });
      session.on(SessionEvent.SESSION_DISCONNECTED, (reason) => {
        setError(`disconnected: ${reason}`);
      });
      session.on(AgentEventsEnum.USER_TRANSCRIPTION, (e) =>
        setTranscripts((t) => [...t, { who: "user", text: e.text }]),
      );
      session.on(AgentEventsEnum.AVATAR_TRANSCRIPTION, (e) =>
        setTranscripts((t) => [...t, { who: "avatar", text: e.text }]),
      );

      await session.start();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function stop() {
    try {
      await sessionRef.current?.stop();
    } finally {
      sessionRef.current = null;
      setState(SessionState.INACTIVE);
    }
  }

  useEffect(() => {
    return () => {
      sessionRef.current?.stop().catch(() => {});
    };
  }, []);

  const isLive =
    state === SessionState.CONNECTING || state === SessionState.CONNECTED;

  return (
    <main className="flex-1 flex flex-col items-center justify-center gap-6 p-6">
      <h1 className="text-2xl font-semibold">Mon assistant comptable</h1>

      <div className="w-full max-w-2xl aspect-video bg-black/90 rounded-lg overflow-hidden">
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted={false}
          className="w-full h-full object-cover"
        />
      </div>

      <div className="flex gap-3 items-center">
        {!isLive ? (
          <button
            onClick={start}
            className="px-4 py-2 rounded-md bg-blue-600 text-white hover:bg-blue-700"
          >
            Démarrer la session
          </button>
        ) : (
          <button
            onClick={stop}
            className="px-4 py-2 rounded-md bg-red-600 text-white hover:bg-red-700"
          >
            Arrêter
          </button>
        )}
        <span className="text-sm text-gray-500">
          état : <code>{state}</code>
          {info.isSandbox ? " · sandbox" : ""}
          {info.sessionId ? ` · ${info.sessionId.slice(0, 8)}…` : ""}
        </span>
      </div>

      {error && (
        <p className="text-sm text-red-600 max-w-2xl break-words">
          erreur : {error}
        </p>
      )}

      <div className="w-full max-w-2xl space-y-1 text-sm">
        {transcripts.map((t, i) => (
          <div
            key={i}
            className={
              t.who === "user"
                ? "text-gray-700 dark:text-gray-300"
                : "text-blue-700 dark:text-blue-300 font-medium"
            }
          >
            <span className="opacity-50 mr-2">
              {t.who === "user" ? "vous" : "avatar"}
            </span>
            {t.text}
          </div>
        ))}
      </div>
    </main>
  );
}
