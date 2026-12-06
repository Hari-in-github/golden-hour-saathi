import { createContext, createElement, useCallback, useContext, useEffect, useRef, useState } from "react";
import { plainAction } from "../components/details";
import type { AccidentCase, LanguageCode, PendingAction, RoleAgent, TranscriptItem } from "../types";

type TranscriptCache = Record<string, TranscriptItem[]>;

const EMPTY_TRANSCRIPTS: TranscriptItem[] = [];

interface TranscriptCacheContextValue {
  cache: TranscriptCache;
  updateTranscripts: (
    key: string,
    updater: TranscriptItem[] | ((prev: TranscriptItem[]) => TranscriptItem[])
  ) => void;
  clearTranscripts: (key?: string) => void;
}

const TranscriptCacheContext = createContext<TranscriptCacheContextValue | null>(null);

export function TranscriptCacheProvider({ children }: { children: React.ReactNode }) {
  const [cache, setCache] = useState<TranscriptCache>({});

  const updateTranscripts = useCallback(
    (key: string, updater: TranscriptItem[] | ((prev: TranscriptItem[]) => TranscriptItem[])) => {
      setCache((prev) => {
        const current = prev[key] ?? EMPTY_TRANSCRIPTS;
        const next = typeof updater === "function" ? updater(current) : updater;
        return { ...prev, [key]: next };
      });
    },
    []
  );

  const clearTranscripts = useCallback((key?: string) => {
    if (key) {
      setCache((prev) => {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      });
    } else {
      setCache({});
    }
  }, []);

  return createElement(
    TranscriptCacheContext.Provider,
    { value: { cache, updateTranscripts, clearTranscripts } },
    children
  );
}

export function useTranscriptCache() {
  return useContext(TranscriptCacheContext);
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function base64ToInt16(b64: string): Int16Array {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Int16Array(bytes.buffer);
}

const MAX_ATTEMPTS = 5;

// Who says "haan" on each call.
const CONFIRMER: Record<RoleAgent, string> = {
  bystander: "The caller",
  desk_copilot: "Staff",
  police_caller: "The officer",
  claim_billing: "Billing",
  family_support: "Family",
  staff_copilot: "Staff",
  system: "Staff",
};

export type VoiceMode = "connecting" | "reconnecting" | "gemini_live" | "simulator" | "error";

export function useVoiceSession(role: RoleAgent, caseId: string, onCaseUpdate?: (c: AccidentCase) => void) {
  const cacheCtx = useContext(TranscriptCacheContext);
  const cacheKey = `${caseId}::${role}`;
  const [status, setStatus] = useState<"connecting" | "ready" | "closed">("connecting");
  const [mode, setMode] = useState<VoiceMode>("connecting");
  const [modeDetail, setModeDetail] = useState<string>("");
  const [micActive, setMicActive] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [level, setLevel] = useState(0);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);
  const [localTranscripts, setLocalTranscripts] = useState<TranscriptItem[]>([]);
  const transcripts = cacheCtx ? (cacheCtx.cache[cacheKey] ?? EMPTY_TRANSCRIPTS) : localTranscripts;
  const updateCacheTranscripts = cacheCtx?.updateTranscripts;
  const setTranscripts = useCallback(
    (updater: TranscriptItem[] | ((prev: TranscriptItem[]) => TranscriptItem[])) => {
      if (updateCacheTranscripts) {
        updateCacheTranscripts(cacheKey, updater);
      } else {
        setLocalTranscripts(updater);
      }
    },
    [cacheKey, updateCacheTranscripts]
  );
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [lastHandoff, setLastHandoff] = useState<string | null>(null);

  useEffect(() => {
    let latest: number | null = null;
    for (let i = transcripts.length - 1; i >= 0; i -= 1) {
      if (transcripts[i].latencyMs != null) {
        latest = transcripts[i].latencyMs!;
        break;
      }
    }
    setLastLatencyMs(latest);
    setLastHandoff(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cacheKey]);

  const wsRef = useRef<WebSocket | null>(null);
  const micCtxRef = useRef<AudioContext | null>(null);
  const playbackCtxRef = useRef<AudioContext | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const playbackCursorRef = useRef<number>(0);
  const activeSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  // Sources the agent's tools used since the caller last spoke: shown once, under the agent's reply.
  const replySourcesRef = useRef<string[]>([]);
  const onCaseUpdateRef = useRef(onCaseUpdate);
  onCaseUpdateRef.current = onCaseUpdate;

  const stopPlayback = useCallback(() => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // ignore already stopped
      }
    }
    activeSourcesRef.current = [];
    playbackCursorRef.current = 0;
    setSpeaking(false);
  }, []);

  const playPcm24k = useCallback((b64: string, sampleRate = 24000) => {
    const ctx = playbackCtxRef.current ?? new AudioContext({ sampleRate });
    playbackCtxRef.current = ctx;
    if (ctx.state === "suspended") {
      void ctx.resume();
    }
    const pcm = base64ToInt16(b64);
    const float32 = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i += 1) {
      float32[i] = pcm[i] / 32768;
    }
    const buffer = ctx.createBuffer(1, float32.length, sampleRate);
    buffer.copyToChannel(float32, 0);
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    const startAt = Math.max(ctx.currentTime, playbackCursorRef.current);
    src.start(startAt);
    playbackCursorRef.current = startAt + buffer.duration;
    activeSourcesRef.current.push(src);
    setSpeaking(true);
    src.onended = () => {
      activeSourcesRef.current = activeSourcesRef.current.filter((s) => s !== src);
      if (activeSourcesRef.current.length === 0) {
        setSpeaking(false);
      }
    };
  }, []);

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/ws/voice/${role}/${encodeURIComponent(caseId)}`;
    setStatus("connecting");
    setMode("connecting");
    if (!updateCacheTranscripts) {
      setLocalTranscripts([]);
    }
    setPendingAction(null);
    replySourcesRef.current = [];

    // The call survives a dropped connection: the page reopens it and keeps the transcript.
    let disposed = false;
    let attempts = 0;
    let retryTimer: number | undefined;
    let ws: WebSocket;
    const addSystem = (text: string, extra: Partial<TranscriptItem> = {}) =>
      setTranscripts((prev) => [
        ...prev,
        { id: `${Date.now()}-${Math.random()}`, speaker: "system", text, timestamp: new Date().toLocaleTimeString(), ...extra },
      ]);

    const open = () => {
    ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data) as Record<string, unknown>;
      const type = msg.type as string;
      if (type === "session_ready") {
        setStatus("ready");
        attempts = 0;
        const m = (msg.mode as VoiceMode) ?? "simulator";
        setMode(m);
        setModeDetail(m === "gemini_live" ? String(msg.model ?? "") : String(msg.reason ?? ""));
        if (m === "simulator") {
          const simText = "Offline simulator: scripted replies, not Gemini";
          setTranscripts((prev) =>
            prev.some((t) => t.speaker === "system" && t.text === simText)
              ? prev
              : [
                  ...prev,
                  {
                    id: `${Date.now()}-${Math.random()}`,
                    speaker: "system",
                    text: simText,
                    timestamp: new Date().toLocaleTimeString(),
                    detail: String(msg.reason ?? ""),
                  },
                ]
          );
        }
      } else if (type === "session_reconnecting") {
        // Gemini ended its connection; the server opens the next one on the same conversation.
        stopPlayback();
        setMode("reconnecting");
      } else if (type === "session_error") {
        setMode("error");
        setModeDetail(String(msg.message ?? ""));
        if (attempts === 0) {
          const errText = `Voice agent unavailable: ${msg.message ?? ""}`;
          setTranscripts((prev) =>
            prev[prev.length - 1]?.text === errText
              ? prev
              : [
                  ...prev,
                  {
                    id: `${Date.now()}-${Math.random()}`,
                    speaker: "system",
                    text: errText,
                    timestamp: new Date().toLocaleTimeString(),
                  },
                ]
          );
        }
        attempts = MAX_ATTEMPTS; // the server said why: do not keep retrying
      } else if (type === "latency") {
        setLastLatencyMs(msg.latency_ms as number);
      } else if (type === "tool_call") {
        const status = (msg.status as string | null) ?? null;
        const cites = (msg.citations as string[] | undefined) ?? [];
        const system = (msg.system as string | null) ?? undefined;
        const text =
          msg.name === "confirm_pending_action" &&
          status !== "no_pending_action" &&
          status !== "error" &&
          status !== "action_not_found" &&
          status !== "needs_information" &&
          status !== "not_allowed"
            ? `${CONFIRMER[role] ?? "Staff"} said haan: done`
            : plainAction(msg.name as string, status);
        const detail = `${msg.name}(${JSON.stringify(msg.args ?? {})})${status ? ` → ${status}` : ""} · ${msg.ms} ms`;
        const sources = Array.from(new Set([...replySourcesRef.current, ...cites]));
        replySourcesRef.current = sources;
        setTranscripts((prev) => {
          const next = [...prev];
          // The same action twice in a row is one line.
          const last = next[next.length - 1];
          if (last && last.speaker === "system" && last.text === text) {
            next[next.length - 1] = { ...last, detail: `${last.detail ?? ""}\n${detail}`, citations: Array.from(new Set([...(last.citations ?? []), ...cites])) };
          } else {
            next.push({ id: `${Date.now()}-${Math.random()}`, speaker: "system", text, timestamp: new Date().toLocaleTimeString(), citations: cites, detail, system });
          }
          // An agent reply already under way in this exchange carries the sources too.
          for (let i = next.length - 1; i >= 0 && next[i].speaker !== "user"; i -= 1) {
            if (next[i].speaker === "agent") {
              next[i] = { ...next[i], sources };
              break;
            }
          }
          return next;
        });
      } else if (type === "audio_delta") {
        playPcm24k(msg.data_b64 as string, (msg.sample_rate as number) || 24000);
      } else if (type === "interrupted") {
        stopPlayback();
        setTranscripts((prev) => [
          ...prev,
          {
            id: `${Date.now()}-int`,
            speaker: "system",
            text: "You spoke over the agent: it stopped and is listening",
            timestamp: new Date().toLocaleTimeString(),
          },
        ]);
      } else if (type === "transcript") {
        const lat = (msg.latency_ms as number | undefined) ?? null;
        if (lat !== null) {
          setLastLatencyMs(lat);
        }
        const turnId = msg.turn_id as string | undefined;
        const speaker = msg.speaker as "user" | "agent";
        if (speaker === "user") replySourcesRef.current = [];
        const sources = speaker === "agent" ? replySourcesRef.current : [];
        setTranscripts((prev) => {
          const last = prev[prev.length - 1];
          if (turnId && last && last.turnId === turnId) {
            return [
              ...prev.slice(0, -1),
              { ...last, text: last.text + (msg.text as string), latencyMs: lat ?? last.latencyMs, sources: speaker === "agent" ? sources : last.sources },
            ];
          }
          // The rest of a reply the speaker cut off can arrive after their words: it goes back into its own bubble.
          if (speaker === "agent" && turnId) {
            for (let j = prev.length - 2; j >= Math.max(0, prev.length - 5); j -= 1) {
              if (prev[j].speaker === "agent" && prev[j].turnId === turnId) {
                const own = { ...prev[j], text: prev[j].text + (msg.text as string) };
                return [...prev.slice(0, j), own, ...prev.slice(j + 1)];
              }
            }
          }
          // The agent pausing for a tool mid-answer is still one reply: continue the bubble before the action lines,
          // but never across an interruption, where a new reply starts.
          if (speaker === "agent") {
            let i = prev.length - 1;
            while (i >= 0 && prev[i].speaker === "system" && !prev[i].id.endsWith("-int")) i -= 1;
            if (i >= 0 && prev[i].speaker === "agent") {
              const merged = { ...prev[i], text: `${prev[i].text.trimEnd()} ${(msg.text as string).trimStart()}`, turnId, sources };
              return [...prev.slice(0, i), merged, ...prev.slice(i + 1)];
            }
          }
          return [
          ...prev,
          {
            turnId,
            id: `${Date.now()}-${Math.random()}`,
            speaker,
            sources,
            text: msg.text as string,
            language: msg.language as string | undefined,
            citations: (msg.citations as string[] | undefined) ?? [],
            latencyMs: lat ?? undefined,
            timestamp: new Date().toLocaleTimeString(),
          },
        ];
        });
      } else if (type === "pending_confirmation") {
        setPendingAction(msg.action as PendingAction);
      } else if (type === "action_confirmed") {
        const result = (msg.result as Record<string, unknown> | undefined) ?? {};
        const resStatus = String(result.status ?? "");
        if (resStatus !== "needs_information" && resStatus !== "not_allowed" && resStatus !== "error") {
          setPendingAction(null);
        }
        // A spoken "haan" already has its line (the confirm step); a click on the screen gets one here.
        if (msg.via !== "voice") {
          addSystem(
            resStatus === "needs_information" || resStatus === "not_allowed" || resStatus === "error"
              ? String(result.message ?? result.error ?? "Confirmation could not be completed")
              : `${CONFIRMER[role] ?? "Staff"} confirmed on screen: done`,
            { system: (result.simulated_system as string | undefined) ?? undefined }
          );
        }
      } else if (type === "a2a_handoff") {
        const h = msg.handoff as { from_agent: string; to_agent: string; reason: string };
        setLastHandoff(`Handoff: ${h.from_agent} → ${h.to_agent} (${h.reason})`);
      } else if (type === "case_updated" && msg.case) {
        onCaseUpdateRef.current?.(msg.case as AccidentCase);
      }
    };

    ws.onclose = () => {
      if (disposed) return;
      setStatus("closed");
      if (attempts >= MAX_ATTEMPTS) {
        setMode("error");
        return;
      }
      attempts += 1;
      stopPlayback();
      setMode("reconnecting");
      retryTimer = window.setTimeout(open, Math.min(1000 * 2 ** (attempts - 1), 8000));
    };
    };
    open();

    return () => {
      disposed = true;
      window.clearTimeout(retryTimer);
      stopPlayback();
      processorRef.current?.disconnect();
      micStreamRef.current?.getTracks().forEach((t) => t.stop());
      processorRef.current = null;
      micStreamRef.current = null;
      void micCtxRef.current?.close();
      micCtxRef.current = null;
      void playbackCtxRef.current?.close();
      playbackCtxRef.current = null;
      ws.close();
      wsRef.current = null;
    };
  }, [role, caseId, playPcm24k, stopPlayback, setTranscripts, updateCacheTranscripts]);

  const sendText = useCallback((text: string, language?: LanguageCode) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(JSON.stringify({ type: "user_text", text, language }));
  }, []);

  const bargeIn = useCallback(() => {
    stopPlayback();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "barge_in" }));
    }
  }, [stopPlayback]);

  const confirmPending = useCallback((actionId?: string) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(JSON.stringify({ type: "confirm_action", action_id: actionId }));
    setPendingAction(null);
  }, []);

  const toggleMic = useCallback(
    async (fallbackUtterance?: string) => {
      if (micActive) {
        processorRef.current?.disconnect();
        micStreamRef.current?.getTracks().forEach((t) => t.stop());
        processorRef.current = null;
        micStreamRef.current = null;
        void micCtxRef.current?.close();
        micCtxRef.current = null;
        setMicActive(false);
        setLevel(0);
        if (wsRef.current?.readyState === WebSocket.OPEN && mode === "simulator") {
          wsRef.current.send(
            JSON.stringify({
              type: "end_turn",
              fallback_text: fallbackUtterance,
            })
          );
        }
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const ctx = new AudioContext({ sampleRate: 16000 });
        micCtxRef.current = ctx;
        const src = ctx.createMediaStreamSource(stream);
        const proc = ctx.createScriptProcessor(4096, 1, 1);
        proc.onaudioprocess = (ev) => {
          if (wsRef.current?.readyState !== WebSocket.OPEN) return;
          const input = ev.inputBuffer.getChannelData(0);
          let sum = 0;
          for (let i = 0; i < input.length; i += 1) sum += input[i] * input[i];
          setLevel(Math.min(1, Math.sqrt(sum / input.length) * 8));
          const int16 = new Int16Array(input.length);
          for (let i = 0; i < input.length; i += 1) {
            const s = Math.max(-1, Math.min(1, input[i]));
            int16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
          }
          wsRef.current.send(
            JSON.stringify({
              type: "audio_chunk",
              data_b64: arrayBufferToBase64(int16.buffer),
            })
          );
        };
        src.connect(proc);
        proc.connect(ctx.destination);
        micStreamRef.current = stream;
        processorRef.current = proc;
        setMicActive(true);
        if (speaking) {
          bargeIn();
        }
      } catch {
        // Browser mic unavailable: only the offline simulator may substitute a scripted turn
        if (fallbackUtterance && mode === "simulator") {
          sendText(fallbackUtterance);
        }
      }
    },
    [bargeIn, micActive, mode, sendText, speaking]
  );

  return {
    status,
    mode,
    modeDetail,
    micActive,
    speaking,
    level,
    lastLatencyMs,
    transcripts,
    pendingAction,
    lastHandoff,
    sendText,
    bargeIn,
    confirmPending,
    toggleMic,
  };
}
