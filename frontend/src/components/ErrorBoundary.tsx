import { Component, type ErrorInfo, type ReactNode } from 'react';

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

/** Top-level error boundary: a render crash shows a recoverable panel, not a blank page. */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // eslint-disable-next-line no-console
    console.error('dashboard render error', error, info.componentStack);
  }

  reset = (): void => this.setState({ error: null });

  render(): ReactNode {
    if (this.state.error) {
      return (
        <div
          className="mx-auto max-w-xl rounded-2xl border border-red-500/40 bg-panel p-6 text-center"
          role="alert"
        >
          <div className="text-2xl" aria-hidden="true">
            ⚠
          </div>
          <h2 className="mt-2 text-lg font-bold text-red-200">Dashboard hit a rendering error</h2>
          <p className="mt-1 break-words font-mono text-xs text-slate-400">{this.state.error.message}</p>
          <button
            onClick={this.reset}
            className="mt-4 rounded-full bg-gradient-to-r from-cyan-500 to-sky-500 px-4 py-2 text-sm font-extrabold text-slate-950"
          >
            Try again
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
