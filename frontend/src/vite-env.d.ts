/// <reference types="vite/client" />

declare module 'plotly.js-cartesian-dist-min' {
  export * from 'plotly.js';
}

// Build-time-injected frontend bundle version, read from package.json
// at vite build.  See vite.config.ts `define`.
declare const __SHERPA_FRONTEND_VERSION__: string;


interface Window {
  /** Available only inside the isolated native desktop renderer. */
  spectraDesktop?: {
    renderReportPdf?(html: string): Promise<Uint8Array>;
    chooseWatchFolder(): Promise<string | null>;
  };
}
