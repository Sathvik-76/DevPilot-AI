import { useState } from "react";
import { ApiError, saveKey } from "./api";

/** Shows what went wrong. When the server wants a key, it asks for it and then tries again.
    That is a form of its own, so never put this inside another form: sending it would send both. */
export function Problem({ error, retry }: { error: unknown; retry: () => void }) {
  const [key, setKey] = useState("");
  if (!error) return null;

  if (error instanceof ApiError && error.status === 401) {
    return (
      <form
        className="problem"
        onSubmit={(event) => {
          event.preventDefault();
          saveKey(key.trim());
          retry();
        }}
      >
        <label>
          This server needs its API key
          <input type="password" autoComplete="off" required value={key} onChange={(e) => setKey(e.target.value)} />
        </label>
        <button>Use this key</button>
      </form>
    );
  }
  // fetch() itself throws a TypeError when no answer comes back at all.
  const text = error instanceof ApiError ? error.message : "The server can't be reached.";
  return <p className="problem" role="alert">{text}</p>;
}
