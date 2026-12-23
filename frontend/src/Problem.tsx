import { useState } from "react";
import { ApiError, saveKey } from "./api";
import { needsSignIn } from "./auth";
import { SignInButton } from "./SignIn";
import { Button } from "./ui";

/** Shows what went wrong. When the server wants a key, it asks for it and then tries again.
    That is a form of its own, so never put this inside another form: sending it would send both. */
export function Problem({ error, retry }: { error: unknown; retry: () => void }) {
  const [key, setKey] = useState("");
  if (!error) return null;

  if (error instanceof ApiError && error.status === 401 && needsSignIn()) return <SignInButton text={error.message} />;
  if (error instanceof ApiError && error.status === 401) {
    return (
      <form
        className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-panel p-4"
        onSubmit={(event) => {
          event.preventDefault();
          saveKey(key.trim());
          retry();
        }}
      >
        <label className="grid gap-1.5 text-sm font-medium">
          This server needs its API key
          <input className="rounded-md border border-line bg-page px-3 py-1.5" type="password" autoComplete="off" required value={key} onChange={(e) => setKey(e.target.value)} />
        </label>
        <Button>Use this key</Button>
      </form>
    );
  }
  // fetch() itself throws a TypeError when no answer comes back at all.
  const text = error instanceof ApiError ? error.message : "The server can't be reached.";
  return <p className="rounded-md bg-bug-soft px-3 py-2 text-sm wrap-anywhere text-bug" role="alert">{text}</p>;
}
