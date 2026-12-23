import { useState } from "react";

/** For a button that calls the API: remembers whether the call is still going, and how it failed. */
export function useAction(action: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run() {
    setBusy(true); // disables the button, so a double click can't start (and pay for) two runs
    setError(null);
    try {
      await action();
    } catch (error) {
      setError(error);
    } finally {
      setBusy(false);
    }
  }
  return { run, busy, error };
}
