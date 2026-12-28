import { useCallback, useState } from 'react';

export interface HistoryRun {
  run_id: string;
  status: string;
  workflow_id?: string;
  created_at?: number;
  live?: boolean;
}

export interface RunDetail {
  run_id?: string;
  status?: string;
  workflow_id?: string;
  results?: Record<
    string,
    {
      status: string;
      output?: Record<string, unknown>;
      latency_ms?: number;
      tokens?: number;
      attempts?: number;
      error?: string;
    }
  >;
  [key: string]: unknown;
}

/** Run-history loading against the /v1 API (best-effort; Demo Mode unaffected). */
export function useRunHistory() {
  const [history, setHistory] = useState<HistoryRun[]>([]);

  const refresh = useCallback(async (limit = 24) => {
    try {
      const res = await fetch(`/v1/runs?limit=${limit}`);
      if (!res.ok) return;
      const data = (await res.json()) as { runs?: HistoryRun[] };
      setHistory(data.runs ?? []);
    } catch {
      /* history is best-effort — the dashboard works without the backend */
    }
  }, []);

  const loadRun = useCallback(async (id: string): Promise<RunDetail | null> => {
    try {
      const res = await fetch(`/v1/runs/${id}`);
      if (!res.ok) return null;
      return (await res.json()) as RunDetail;
    } catch {
      return null;
    }
  }, []);

  return { history, setHistory, refresh, loadRun };
}
