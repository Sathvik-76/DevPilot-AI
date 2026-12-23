import { useEffect, useState } from "react";
import { recentRuns } from "./recentRuns";
import { RunPage } from "./RunPage";
import { StartPage } from "./StartPage";

// The address is "#/run/<id>" for a run, and anything else for the start page. The browser never sends the part
// after "#" to the server, so a reload always loads the same page and then opens the same run.
function runIdInAddress(): string | null {
  return location.hash.match(/^#\/run\/(.+)$/)?.[1] ?? null;
}

export function App() {
  const [runId, setRunId] = useState(runIdInAddress);

  useEffect(() => {
    const update = () => setRunId(runIdInAddress());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  return (
    <>
      <header>
        <a className="brand" href="#/">DevPilot AI</a>
        <nav aria-label="Recent runs">
          {recentRuns().map((run) => (
            <a key={run.id} href={`#/run/${run.id}`} aria-current={run.id === runId ? "page" : undefined}>
              {run.label}
            </a>
          ))}
        </nav>
      </header>
      {/* The key makes React start again with an empty page when another run is opened. */}
      <main>{runId ? <RunPage key={runId} id={runId} /> : <StartPage />}</main>
    </>
  );
}
