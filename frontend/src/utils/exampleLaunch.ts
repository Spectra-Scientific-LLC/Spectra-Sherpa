import { newIdempotencyKey } from "@/utils/idempotency";

// Keep only the current launch in memory. An uncertain response or a failed
// sheet refresh may be retried. A completed or changed intent gets a new ID.
export function exampleLaunchIntent() {
  let pending: { request: string; id: string } | undefined;
  return {
    begin(template: number, body: object) {
      const request = JSON.stringify([template, body]);
      if (pending?.request !== request) pending = { request, id: newIdempotencyKey() };
      return pending.id;
    },
    finish(id: string) {
      if (pending?.id === id) pending = undefined;
    },
    clear() {
      pending = undefined;
    },
  };
}
