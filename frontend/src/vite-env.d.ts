/// <reference types="vite/client" />

declare module 'plotly.js-cartesian-dist-min' {
  export * from 'plotly.js';
}

declare module 'plotly.js-gl2d-dist-min' {
  const Plotly: unknown;
  export default Plotly;
}

// Build-time-injected frontend bundle version, read from package.json
// at vite build.  See vite.config.ts `define`.
declare const __SHERPA_FRONTEND_VERSION__: string;


interface Window {
  /** Available only inside the isolated native desktop renderer. */
  spectraDesktop?: { chooseWatchFolder(): Promise<string | null> };
}
