import { useEffect, useMemo, useRef, useState } from 'react';

export interface PaletteAction {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
}

interface Props {
  open: boolean;
  onClose: () => void;
  actions: PaletteAction[];
}

/** ⌘K command palette: filterable action list with ↑/↓ + Enter keyboard flow. */
export default function CommandPalette({ open, onClose, actions }: Props) {
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter((a) => `${a.label} ${a.hint ?? ''}`.toLowerCase().includes(q));
  }, [actions, query]);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActive(0);
      inputRef.current?.focus();
    }
  }, [open]);

  useEffect(() => setActive(0), [query]);

  if (!open) return null;

  const runActive = () => {
    const action = filtered[active];
    if (action) {
      onClose();
      action.run();
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 px-4 pt-[12vh]"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-md overflow-hidden rounded-2xl border border-edge bg-panel shadow-card"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            onClose();
          } else if (e.key === 'ArrowDown') {
            e.preventDefault();
            setActive((i) => Math.min(filtered.length - 1, i + 1));
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            setActive((i) => Math.max(0, i - 1));
          } else if (e.key === 'Enter') {
            e.preventDefault();
            runActive();
          }
        }}
      >
        <input
          ref={inputRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Type a command — run, switch scenario, toggle theme…"
          aria-label="Command search"
          className="w-full border-b border-edge bg-panel2 px-4 py-3 text-sm text-tx outline-none placeholder:text-tx3"
        />
        <ul role="listbox" aria-label="Commands" className="max-h-72 overflow-y-auto p-1.5">
          {filtered.length === 0 && (
            <li className="px-3 py-2 text-xs text-tx2" role="option" aria-selected={false}>
              No matching commands
            </li>
          )}
          {filtered.map((a, i) => (
            <li key={a.id}>
              <button
                role="option"
                aria-selected={i === active}
                onMouseEnter={() => setActive(i)}
                onClick={() => {
                  onClose();
                  a.run();
                }}
                className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm ${
                  i === active ? 'bg-cyber/15 text-tx' : 'text-tx2'
                }`}
              >
                <span className="flex-1">{a.label}</span>
                {a.hint && <span className="text-[11px] text-tx3">{a.hint}</span>}
              </button>
            </li>
          ))}
        </ul>
        <p className="border-t border-edge px-3 py-1.5 text-[10px] text-tx3">
          ↑↓ navigate · Enter run · Esc close
        </p>
      </div>
    </div>
  );
}
