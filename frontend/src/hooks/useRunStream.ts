import { useCallback, useEffect, useRef, useState } from 'react';
import type { TraceEvent } from '../types';

export interface RunStreamHandlers {
  onEvent: (event: TraceEvent) => void;
  /** Consulted on transport errors to decide whether to raise the disconnect banner. */
  isRunning?: () => boolean;
}

/**
 * SSE lifecycle for a live run: owns the EventSource, forwards parsed events,
 * tracks connectivity. The browser's built-in EventSource reconnect resends
 * Last-Event-ID automatically (the API emits `id:` per event), so a drop is
 * banner-only — missed events replay exactly once server-side.
 */
export function useRunStream(handlers: RunStreamHandlers) {
  const [sseDown, setSseDown] = useState(false);
  const sourceRef = useRef<EventSource | null>(null);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  const close = useCallback(() => {
    sourceRef.current?.close();
    sourceRef.current = null;
  }, []);

  const connect = useCallback(
    (runId: string, opts?: { apiKey?: string }) => {
      close();
      const key = opts?.apiKey ? `?api_key=${encodeURIComponent(opts.apiKey)}` : '';
      const es = new EventSource(`/v1/runs/${runId}/events${key}`);
      sourceRef.current = es;
      es.onopen = () => setSseDown(false);
      es.onerror = () => {
        if (handlersRef.current.isRunning?.()) setSseDown(true);
      };
      es.onmessage = (msg) => {
        let event: TraceEvent;
        try {
          event = JSON.parse(msg.data) as TraceEvent;
        } catch {
          return;
        }
        handlersRef.current.onEvent(event);
      };
      return es;
    },
    [close],
  );

  useEffect(() => close, [close]);

  return { connect, close, sseDown, setSseDown };
}
