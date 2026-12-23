// Signing in with Cognito. Nothing here runs on a local server, because its /config names no sign-in page.
//
// The page never sees the password. It sends the browser to Cognito's own page, which sends it back with a one-time
// code. The library swaps that code for tokens. It also proves that the same browser asked for the code (PKCE), so a
// stolen code is useless.
import { UserManager, WebStorageStateStore } from "oidc-client-ts";

type SignInSettings = { authority: string; client_id: string; domain: string };

let settings: SignInSettings | null = null;
let manager: UserManager | null = null;

export const needsSignIn = () => manager !== null;

/** Call once, before the page is drawn. Tells whether the page may be shown, or somebody has to sign in first. */
export async function prepareSignIn(): Promise<boolean> {
  settings = (await (await fetch("/config")).json()).sign_in;
  if (!settings) return true;
  manager = new UserManager({
    authority: settings.authority,
    client_id: settings.client_id,
    redirect_uri: `${location.origin}/`, // Cognito only sends people back to addresses it knows
    scope: "openid email",
    userStore: new WebStorageStateStore({ store: sessionStorage }), // forgotten when the tab closes
  });

  const answer = new URLSearchParams(location.search);
  if (answer.has("state")) {
    const user = await manager.signinCallback().catch(() => undefined); // an old link, or "back" after signing in
    // Take the used code out of the address, and go back to the run that was open.
    history.replaceState(null, "", `/${typeof user?.state === "string" ? user.state : ""}`);
  }
  return (await accessToken()) !== null;
}

/** The token for the next request. Cognito's last an hour, and the library gets new ones for up to a day. */
export async function accessToken(): Promise<string | null> {
  const user = await manager?.getUser();
  if (!user?.expired) return user?.access_token ?? null;
  // The laptop slept through the renewal, so do it now.
  return (await manager!.signinSilent().catch(() => null))?.access_token ?? null;
}

export async function signedInAs(): Promise<string | null> {
  return (await manager?.getUser())?.profile.email ?? null;
}

export const signIn = () => manager!.signinRedirect({ state: location.hash });

export async function signOut() {
  await manager!.revokeTokens(["refresh_token"]).catch(() => {}); // so it can't be used to get new ones
  await manager!.removeUser();
  // Cognito has its own cookie. Without this step, the next click on "Sign in" would need no password.
  const back = new URLSearchParams({ client_id: settings!.client_id, logout_uri: `${location.origin}/` });
  location.assign(`${settings!.domain}/logout?${back}`);
}
