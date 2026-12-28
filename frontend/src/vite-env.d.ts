/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Optional API key for Live API mode (backend auth, ADR-0009). Empty = open local API. */
  readonly VITE_API_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
