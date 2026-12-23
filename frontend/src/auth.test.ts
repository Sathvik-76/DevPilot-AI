import { beforeEach, expect, test, vi } from "vitest";

const config = { sign_in: { authority: "https://pool.example/p1", client_id: "web", domain: "https://login.example" } };

// A signed-in user, saved where the library looks for one.
function saveUser(expiresIn: number) {
  sessionStorage.setItem("oidc.user:https://pool.example/p1:web", JSON.stringify({
    access_token: "t1", token_type: "Bearer", profile: { email: "me@example.com" },
    expires_at: Math.floor(Date.now() / 1000) + expiresIn,
  }));
}

beforeEach(() => {
  vi.resetModules(); // auth.ts remembers its settings, so every test loads it again
  sessionStorage.clear();
  history.replaceState(null, "", "/");
});

async function open(answer: object) {
  const requests: Request[] = [];
  vi.stubGlobal("fetch", async (path: string, options?: RequestInit) => {
    requests.push(new Request(new URL(path, "https://devpilot.example"), options));
    if (path === "/config") return new Response(JSON.stringify(answer));
    if (path === "/runs/r1") return new Response("{}");
    throw new TypeError("Failed to fetch"); // Cognito itself
  });
  const auth = await import("./auth");
  const api = await import("./api");
  const ready = await auth.prepareSignIn();
  return { ready, auth, api, requests };
}

test("a server without sign-in works as before", async () => {
  const { ready, auth, api, requests } = await open({ sign_in: null });
  expect([ready, auth.needsSignIn()]).toEqual([true, false]);
  await api.getRun("r1", new AbortController().signal);
  expect(requests[1].headers.has("Authorization")).toBe(false);
});

test("nobody signed in: the page asks for it", async () => {
  const { ready, auth } = await open(config);
  expect([ready, auth.needsSignIn()]).toEqual([false, true]);
});

test("requests carry the token", async () => {
  saveUser(3000);
  const { ready, auth, api, requests } = await open(config);
  expect([ready, await auth.signedInAs()]).toEqual([true, "me@example.com"]);
  await api.getRun("r1", new AbortController().signal);
  expect(requests[1].headers.get("Authorization")).toBe("Bearer t1");
});

test("an expired token that can't be renewed is not sent", async () => {
  saveUser(-10);
  expect((await open(config)).ready).toBe(false);
});

test("a used or made-up code doesn't sign anybody in, and leaves the address", async () => {
  history.replaceState(null, "", "/?code=x&state=y");
  expect((await open(config)).ready).toBe(false);
  expect(location.search).toBe("");
});
