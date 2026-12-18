import { readBrowserSession } from "@/extension-contract/session-v1";
import { newIdempotencyKey } from "@/utils/idempotency";

const retryWindow = 30 * 60_000;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

interface Receipt {
  id: string;
  digest: string;
  expires: number;
}

function read(slot: string): Receipt | undefined {
  try {
    const receipt = JSON.parse(localStorage.getItem(slot) ?? "null");
    if (receipt && typeof receipt.id === "string" && uuid.test(receipt.id) &&
        Number.isSafeInteger(receipt.expires) && receipt.expires > Date.now() &&
        receipt.expires <= Date.now() + retryWindow) return receipt;
  } catch { /* Storage can be disabled or contain stale data. */ }
}

// One unresolved intent per entry point. No request body, login ID, project
// name or credential is persisted. The server checks ownership and the request
// again before returning the original sheet. Reload alone never sends a POST.
export function exampleLaunchIntent(surface: "dashboard" | "workbook") {
  const slot = `sherpa:pending-example:v1:${surface}`;
  let pending: { request: string; id: string; expires: number } | undefined;
  let generation = 0;

  function finish(id: string) {
    if (pending?.id === id) pending = undefined;
    try {
      if (read(slot)?.id === id) localStorage.removeItem(slot);
    } catch { /* Retain the server-side replay protection on storage failure. */ }
  }

  return {
    async begin(template: number, body: object, actor?: number) {
      const started = ++generation;
      let login: string | undefined;
      try { login = readBrowserSession().loginId; } catch { /* Memory only. */ }
      const request = JSON.stringify([login, actor, template, body]);
      let digest: string | undefined;
      if (login && login !== "invalid" && globalThis.crypto?.subtle) {
        try {
          const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(request));
          digest = Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
        } catch { /* Plain HTTP and restricted environments can still retry in memory. */ }
      }
      if (started !== generation) throw new Error("Example launch superseded");
      const saved = digest && read(slot);
      const match = saved && saved.digest === digest ? saved :
        pending?.request === request && pending.expires > Date.now() ? pending : undefined;
      const id = match?.id ?? newIdempotencyKey();
      const expires = match?.expires ?? Date.now() + retryWindow;
      pending = { request, id, expires };
      if (digest) {
        try { localStorage.setItem(slot, JSON.stringify({ id, digest, expires })); }
        catch { /* Keep the in-memory retry when browser storage is full. */ }
      }
      return id;
    },
    finish,
    clear() {
      generation++;
      if (pending) finish(pending.id);
    },
  };
}
