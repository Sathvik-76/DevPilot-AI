import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { prepareSignIn } from "./auth";
import { SignInButton } from "./SignIn";
import "./style.css";

// If /config can't be read, show the page anyway: every request then says what is wrong.
const ready = await prepareSignIn().catch(() => true);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {ready ? <App /> : (
      <main className="mx-auto grid max-w-md gap-4 px-4 py-16">
        <h1 className="text-2xl font-semibold tracking-tight">DevPilot AI</h1>
        <SignInButton text="Every run costs money, so you need an account." />
      </main>
    )}
  </StrictMode>,
);
