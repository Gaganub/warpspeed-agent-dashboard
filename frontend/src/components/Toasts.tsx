import type { Toast, ToastKind } from '../hooks/useToasts';

const KIND_CLS: Record<ToastKind, string> = {
  info: 'border-cyber/50 text-cyber',
  success: 'border-ok/50 text-ok',
  warn: 'border-warn/60 text-warn',
  error: 'border-bad/60 text-bad',
};

/** Toast stack (bottom-right). Purely presentational; state lives in useToasts. */
export default function Toasts({ toasts, dismiss }: { toasts: Toast[]; dismiss: (id: number) => void }) {
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.id}
          role="status"
          className={`pointer-events-auto flex items-start gap-2 rounded-xl border bg-panel px-3 py-2.5 text-xs shadow-card ${KIND_CLS[t.kind]}`}
        >
          <span className="flex-1 leading-relaxed text-tx">{t.message}</span>
          <button
            onClick={() => dismiss(t.id)}
            aria-label="Dismiss notification"
            className="shrink-0 rounded px-1 text-tx2 hover:text-tx"
          >
            ✕
          </button>
        </div>
      ))}
    </div>
  );
}
