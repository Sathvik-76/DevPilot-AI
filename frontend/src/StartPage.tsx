import { useState } from "react";
import { indexProject, reviewPullRequest, startRun } from "./api";
import { Problem } from "./Problem";
import { Button, Tabs } from "./ui";
import { useAction } from "./useAction";

const EXAMPLE = `package com.shop.order;

public class Discount {
    /** Orders of 100 or more get 10 percent off. All other orders pay the full price. */
    public static double finalPrice(double total) {
        if (total > 100) {
            return total * 0.9;
        }
        return total;
    }
}
`;

const openRun = (id: string) => { location.hash = `#/run/${id}`; };

const LABEL = "grid w-full gap-1.5 text-sm font-medium";
const FIELD = "w-full rounded-md border border-line bg-panel px-3 py-2 text-base font-normal";
const HINT = "text-[0.8125rem] font-normal text-muted";
const FORM = "mb-4 grid max-w-3xl justify-items-start gap-5";

export function StartPage({ first }: { first: string }) {
  const [mode, setMode] = useState(first);
  const [project, setProject] = useState(""); // kept here, so a project you just indexed is filled in everywhere
  const shared = { project, setProject };
  const forms = [
    { name: "Java code", content: <CodeForm {...shared} /> },
    { name: "Pull request", content: <PullRequestForm {...shared} /> },
    { name: "Index a project", content: <IndexForm {...shared} /> },
  ];

  return (
    <>
      <h1 className="mb-4 text-2xl font-semibold tracking-tight">New run</h1>
      <Tabs tabs={forms} open={mode} onOpen={setMode} />
      <div className="mt-6">{forms.find((form) => form.name === mode)!.content}</div>
    </>
  );
}

type FormProps = { project: string; setProject: (name: string) => void };

function CodeForm({ project, setProject }: FormProps) {
  const [task, setTask] = useState("Review this code and write tests for it");
  const [code, setCode] = useState("");
  const [errorLog, setErrorLog] = useState("");
  const { run, busy, error } = useAction(async () => {
    const started = await startRun(task, code, project || undefined, errorLog);
    openRun(started.run_id);
  });

  return (
    <>
      <form className={FORM} onSubmit={(event) => { event.preventDefault(); run(); }}>
        <label className={LABEL}>
          Task
          <input className={FIELD} required value={task} onChange={(event) => setTask(event.target.value)} />
          <small className={HINT}>A supervisor model reads this and picks the agents.</small>
        </label>
        <label className={LABEL}>
          Java code
          <textarea className={`${FIELD} font-mono text-[0.8125rem]! leading-5`} required rows={16} spellCheck={false} value={code}
            onChange={(event) => setCode(event.target.value)} />
        </label>
        {!code && (
          <Button type="button" quiet onClick={() => setCode(EXAMPLE)}>Fill in an example with a bug</Button>
        )}
        <label className={LABEL}>
          Error message (optional)
          <textarea className={`${FIELD} font-mono text-[0.8125rem]! leading-5`} rows={3} maxLength={20000} spellCheck={false}
            value={errorLog} onChange={(event) => setErrorLog(event.target.value)} />
          <small className={HINT}>Paste a stack trace here, and the debugging agent looks for its cause.</small>
        </label>
        <ProjectField project={project} setProject={setProject} />
        <Button disabled={busy}>{busy ? "Starting…" : "Start"}</Button>
      </form>
      <Problem error={error} retry={run} />
    </>
  );
}

function PullRequestForm({ project, setProject }: FormProps) {
  const [url, setUrl] = useState("");
  const { run, busy, error } = useAction(async () => {
    const started = await reviewPullRequest(url, project || undefined);
    openRun(started.run_id);
  });

  return (
    <>
      <form className={FORM} onSubmit={(event) => { event.preventDefault(); run(); }}>
        <label className={LABEL}>
          Link to the pull request
          <input className={FIELD} type="url" required placeholder="https://github.com/owner/repo/pull/1" value={url}
            onChange={(event) => setUrl(event.target.value)} />
          <small className={HINT}>Reads up to 10 changed Java files. Nothing is posted on GitHub before you approve it.</small>
        </label>
        <ProjectField project={project} setProject={setProject} />
        <Button disabled={busy}>{busy ? "Starting…" : "Review"}</Button>
      </form>
      <Problem error={error} retry={run} />
    </>
  );
}

function ProjectField({ project, setProject }: FormProps) {
  return (
    <label className={LABEL}>
      Indexed project (optional)
      <input className={FIELD} value={project} onChange={(event) => setProject(event.target.value)} />
      <small className={HINT}>The agents then also see the classes of that project that belong to this code.</small>
    </label>
  );
}

function IndexForm({ project, setProject }: FormProps) {
  const [files, setFiles] = useState<File[]>([]);
  const [done, setDone] = useState("");
  const { run, busy, error } = useAction(async () => {
    setDone("");
    // webkitRelativePath is the path inside the chosen folder, like "shop/order/Order.java".
    const read = files.map(async (file) => [file.webkitRelativePath || file.name, await file.text()]);
    const result = await indexProject(project, Object.fromEntries(await Promise.all(read)));
    setDone(`Indexed ${result.files} files as ${result.chunks} pieces. Use the name "${project}" in a run.`);
  });

  return (
    <>
      <form className={FORM} onSubmit={(event) => { event.preventDefault(); run(); }}>
        <label className={LABEL}>
          Project name
          <input className={FIELD} required value={project} onChange={(event) => setProject(event.target.value)} />
        </label>
        <label className={LABEL}>
          Folder with Java files
          <input className="text-sm font-normal" type="file" multiple webkitdirectory=""
            onChange={(event) => setFiles([...event.target.files!].filter((file) => file.name.endsWith(".java")))} />
          <small className={HINT}>{files.length} Java files chosen. Other files are left out. The limit is 500.</small>
        </label>
        <Button disabled={busy || !files.length || files.length > 500}>{busy ? "Indexing…" : "Index"}</Button>
        <p role="status">{done}</p>
      </form>
      <Problem error={error} retry={run} />
    </>
  );
}
