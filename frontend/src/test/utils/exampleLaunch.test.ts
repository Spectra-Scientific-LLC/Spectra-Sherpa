import { webcrypto } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SESSION_STORAGE_KEY } from "@/extension-contract/session-v1";
import { exampleLaunchIntent } from "@/utils/exampleLaunch";

const body = { project_id: 12, workflow_name: "Sensitive study", example_bindings: { data: "Sensitive file" } };
const launch = () => exampleLaunchIntent("workbook");
const slot = "sherpa:pending-example:v1:workbook";
function login(loginId: string, generation = 0) {
  localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify({
    token: "test-token-" + generation, loginId, generation, transition: generation ? "renew" : "login",
  }));
}

describe("example launch recovery", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal("crypto", webcrypto);
    login("login-one");
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
    localStorage.clear();
  });

  it("recovers across reload and token rotation without saving the payload", async () => {
    const first = await launch().begin(1, body, 7);
    const record = JSON.parse(localStorage.getItem(slot)!);
    expect(record).toEqual({ id: first, digest: expect.stringMatching(/^[a-f0-9]{64}$/), expires: expect.any(Number) });
    login("login-one", 1);
    const next = launch();
    expect(await next.begin(1, body, 7)).toBe(first);
    next.finish(first);
    expect(localStorage.getItem(slot)).toBeNull();
    expect(await launch().begin(1, body, 7)).not.toBe(first);
  });

  it("separates entry points, projects, templates, users and logins", async () => {
    const ids = [
      await launch().begin(1, body, 7),
      await exampleLaunchIntent("dashboard").begin(1, body, 7),
      await launch().begin(1, { ...body, project_id: 13 }, 7),
      await launch().begin(2, { ...body, project_id: 13 }, 7),
      await launch().begin(2, { ...body, project_id: 13 }, 8),
    ];
    login("login-two");
    ids.push(await launch().begin(2, { ...body, project_id: 13 }, 8));
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("expires pending requests and rejects malformed records", async () => {
    vi.useFakeTimers();
    const first = await launch().begin(1, body, 7);
    vi.advanceTimersByTime(30 * 60_000);
    expect(await launch().begin(1, body, 7)).not.toBe(first);
    localStorage.setItem(slot, "{");
    await expect(launch().begin(1, body, 7)).resolves.toMatch(/^[a-f0-9-]{36}$/);
  });

  it("does not remove a newer request when a stale callback finishes", async () => {
    const pending = launch();
    const first = await pending.begin(1, body, 7);
    const second = await launch().begin(2, body, 7);
    pending.finish(first);
    expect(await launch().begin(2, body, 7)).toBe(second);
  });

  it("cancels an in-flight fingerprint on a scope change", async () => {
    const pending = launch();
    const first = pending.begin(1, body, 7);
    pending.clear();
    await expect(first).rejects.toThrow("superseded");
    expect(localStorage.getItem(slot)).toBeNull();
  });

  it("keeps in-memory retries when storage cannot be written", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    const pending = launch();
    const first = await pending.begin(1, body, 7);
    expect(await pending.begin(1, body, 7)).toBe(first);
    pending.clear();
    expect(await pending.begin(1, body, 7)).not.toBe(first);
  });
});
