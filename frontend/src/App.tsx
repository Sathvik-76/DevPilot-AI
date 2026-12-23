import { useEffect, useState } from "react";
import { Dashboard } from "./Dashboard";
import { RunPage } from "./RunPage";
import { Account } from "./SignIn";
import { StartPage } from "./StartPage";

// The address is "#/run/<id>" for a run, "#/new" for the forms ("#/new/project" opens the last one), and anything else
// for the dashboard. The browser never sends the part after "#" to the server, so a reload always loads the same page
// and then opens the same place.
export function App() {
  const [address, setAddress] = useState(location.hash);

  useEffect(() => {
    const update = () => setAddress(location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  const runId = address.match(/^#\/run\/(.+)$/)?.[1];
  const page = runId ? "run" : address.startsWith("#/new") ? "new" : "dashboard";
  return (
    <>
      <header className="border-b border-line bg-panel">
        <div className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3 sm:px-6">
          <a href="#/" className="font-semibold tracking-tight">DevPilot AI</a>
          <nav className="flex gap-4 text-sm">
            <NavLink href="#/" current={page === "dashboard"}>Dashboard</NavLink>
            <NavLink href="#/new" current={page === "new"}>New run</NavLink>
          </nav>
          <Account />
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
        {/* The key makes React start again with an empty page when another run is opened. */}
        {page === "run" && <RunPage key={runId} id={runId!} />}
        {page === "new" && <StartPage key={address} first={address === "#/new/project" ? "Index a project" : "Java code"} />}
        {page === "dashboard" && <Dashboard />}
      </main>
    </>
  );
}

function NavLink({ href, current, children }: { href: string; current: boolean; children: string }) {
  return (
    <a href={href} aria-current={current ? "page" : undefined}
      className="text-muted hover:text-ink aria-[current=page]:font-medium aria-[current=page]:text-ink">
      {children}
    </a>
  );
}
