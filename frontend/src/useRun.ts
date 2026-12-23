import { useEffect, useState } from "react";
import { ApiError, getRun, type Run } from "./api";

const POLL_MS = 2000;

/**
 * Follows one run. A run takes minutes and API Gateway gives up after 30 seconds, so the server answers at once
 * and we keep asking until the run stops.
 *
 * Every answer changes `run`, and that starts the effect again, which plans the next question. So there is never
 * more than one question open, however slow the server is. (setInterval would pile them up.)
 */
export function useRun(id: string) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [failures, setFailures] = useState(0);

  useEffect(() => {
    if (run && run.status !== "running") return; // it waits for a human or is done: nothing to ask
    if (error instanceof ApiError && error.status < 500) return; // no such run or wrong key: asking again won't help

    const controller = new AbortController();
    const firstTime = !run && failures === 0;
    const timer = setTimeout(async () => {
      try {
        const answer = await getRun(id, controller.signal);
        setError(null);
        setRun(answer);
      } catch (problem) {
        if (controller.signal.aborted) return; // we left the page
        setError(problem);
        setFailures((count) => count + 1);
      }
    }, firstTime ? 0 : POLL_MS);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [id, run, failures]);

  function retry() {
    setError(null);
    setFailures((count) => count + 1);
  }
  // setRun is for the answer to a decision: it says "running" again, so the effect starts asking again.
  return { run, setRun, error, retry };
}
