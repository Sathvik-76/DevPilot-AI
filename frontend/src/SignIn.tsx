import { useEffect, useState } from "react";
import { signedInAs, signIn, signOut } from "./auth";
import { Button } from "./ui";
import { useAction } from "./useAction";

export function SignInButton({ text }: { text: string }) {
  const { run, busy, error } = useAction(signIn);
  return (
    <div className="grid justify-items-start gap-3 rounded-lg border border-line bg-panel p-4 sm:p-5">
      <p>{text}</p>
      <Button disabled={busy} onClick={run}>Sign in</Button>
      {error !== null && <p role="alert" className="text-sm text-bug">The sign-in page can't be reached.</p>}
    </div>
  );
}

/** For the header. Shows nothing on a server without sign-in. */
export function Account() {
  const [email, setEmail] = useState<string | null>(null);
  useEffect(() => { signedInAs().then(setEmail); }, []);
  if (!email) return null;
  return (
    <div className="ml-auto flex min-w-0 items-center gap-3 text-sm text-muted">
      <span className="truncate">{email}</span>
      <Button quiet className="shrink-0" onClick={signOut}>Sign out</Button>
    </div>
  );
}
