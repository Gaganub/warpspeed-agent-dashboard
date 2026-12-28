import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useRunStream } from './useRunStream';
import { useRunHistory } from './useRunHistory';
import { useToasts } from './useToasts';

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  url: string;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((msg: { data: string }) => void) | null = null;
  closed = false;
  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }
  close() {
    this.closed = true;
  }
  emit(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) });
  }
}

afterEach(() => {
  FakeEventSource.instances = [];
  vi.restoreAllMocks();
});

describe('useRunStream', () => {
  it('connects, forwards parsed events, and flags disconnects while running', () => {
    const onEvent = vi.fn();
    vi.stubGlobal('EventSource', FakeEventSource);
    const { result } = renderHook(() => useRunStream({ onEvent, isRunning: () => true }));
    act(() => result.current.connect('run-1'));
    const es = FakeEventSource.instances[0];
    expect(es.url).toContain('/v1/runs/run-1/events');
    act(() => es.emit({ type: 'step_started', step_id: 'a' }));
    expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ type: 'step_started', step_id: 'a' }));
    act(() => es.onmessage?.({ data: '{broken json' }));
    expect(onEvent).toHaveBeenCalledTimes(1); // malformed payloads dropped
    act(() => es.onerror?.());
    expect(result.current.sseDown).toBe(true);
    act(() => es.onopen?.());
    expect(result.current.sseDown).toBe(false);
    act(() => result.current.close());
    expect(es.closed).toBe(true);
  });

  it('appends api_key for EventSource when configured (headerless transport)', () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    const { result } = renderHook(() => useRunStream({ onEvent: () => undefined }));
    act(() => result.current.connect('r2', { apiKey: 'sekrit' }));
    expect(FakeEventSource.instances[0].url).toContain('api_key=sekrit');
  });
});

describe('useRunHistory', () => {
  it('loads history and detail; tolerates backend failure', async () => {
    const fetchMock = vi.fn(async (url: string) => ({
      ok: true,
      json: async () =>
        url.includes('limit=')
          ? { runs: [{ run_id: 'r1', status: 'completed' }] }
          : { run_id: 'r1', status: 'completed', results: { a: { status: 'completed' } } },
    }));
    vi.stubGlobal('fetch', fetchMock);
    const { result } = renderHook(() => useRunHistory());
    await act(async () => result.current.refresh());
    expect(result.current.history).toEqual([{ run_id: 'r1', status: 'completed' }]);
    const detail = await act(async () => result.current.loadRun('r1'));
    expect(detail?.status).toBe('completed');

    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new Error('down');
      }),
    );
    await act(async () => result.current.refresh());
    expect(result.current.history).toHaveLength(1); // unchanged on failure
    const missing = await act(async () => result.current.loadRun('nope'));
    expect(missing).toBeNull();
  });
});

describe('useToasts', () => {
  it('pushes, caps, and dismisses', () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useToasts());
    act(() => {
      result.current.push('one', 'success');
      result.current.push('two');
      result.current.push('three', 'warn');
      result.current.push('four', 'error');
      result.current.push('five');
    });
    expect(result.current.toasts).toHaveLength(4);
    expect(result.current.toasts[3].message).toBe('five');
    const firstId = result.current.toasts[0].id;
    act(() => result.current.dismiss(firstId));
    expect(result.current.toasts.map((t) => t.message)).not.toContain('two');
    act(() => vi.advanceTimersByTime(5000));
    expect(result.current.toasts).toHaveLength(0);
    vi.useRealTimers();
  });
});
