import { useState } from "react";
import { indexProject, reviewPullRequest, startRun } from "./api";
import { Problem } from "./Problem";
import { openRun } from "./recentRuns";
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

const MODES = { code: "Java code", pull: "Pull request", project: "Index a project" };
type Mode = keyof typeof MODES;

export function StartPage() {
  const [mode, setMode] = useState<Mode>("code");
  const [project, setProject] = useState(""); // kept here, so a project you just indexed is filled in everywhere

  return (
    <>
      <div className="modes" role="group" aria-label="What to do">
        {(Object.keys(MODES) as Mode[]).map((name) => (
          <button key={name} aria-pressed={mode === name} onClick={() => setMode(name)}>{MODES[name]}</button>
        ))}
      </div>
      {mode === "code" && <CodeForm project={project} setProject={setProject} />}
      {mode === "pull" && <PullRequestForm project={project} setProject={setProject} />}
      {mode === "project" && <IndexForm project={project} setProject={setProject} />}
    </>
  );
}

type FormProps = { project: string; setProject: (name: string) => void };

function CodeForm({ project, setProject }: FormProps) {
  const [task, setTask] = useState("Review this code and write tests for it");
  const [code, setCode] = useState("");
  const { run, busy, error } = useAction(async () => {
    const started = await startRun(task, code, project || undefined);
    openRun(started.run_id, task);
  });

  return (
    <>
      <form onSubmit={(event) => { event.preventDefault(); run(); }}>
        <label>
          Task
          <input required value={task} onChange={(event) => setTask(event.target.value)} />
          <small>A supervisor model reads this and picks the agents.</small>
        </label>
        <label>
          Java code
          <textarea className="code" required rows={16} spellCheck={false} value={code}
            onChange={(event) => setCode(event.target.value)} />
        </label>
        {!code && (
          <button type="button" className="quiet" onClick={() => setCode(EXAMPLE)}>Fill in an example with a bug</button>
        )}
        <ProjectField project={project} setProject={setProject} />
        <button disabled={busy}>{busy ? "Starting…" : "Start"}</button>
      </form>
      <Problem error={error} retry={run} />
    </>
  );
}

function PullRequestForm({ project, setProject }: FormProps) {
  const [url, setUrl] = useState("");
  const { run, busy, error } = useAction(async () => {
    const started = await reviewPullRequest(url, project || undefined);
    openRun(started.run_id, url.replace(/^https:\/\/github\.com\//, ""));
  });

  return (
    <>
      <form onSubmit={(event) => { event.preventDefault(); run(); }}>
        <label>
          Link to the pull request
          <input type="url" required placeholder="https://github.com/owner/repo/pull/1" value={url}
            onChange={(event) => setUrl(event.target.value)} />
          <small>Reads up to 10 changed Java files. Nothing is posted on GitHub before you approve it.</small>
        </label>
        <ProjectField project={project} setProject={setProject} />
        <button disabled={busy}>{busy ? "Starting…" : "Review"}</button>
      </form>
      <Problem error={error} retry={run} />
    </>
  );
}

function ProjectField({ project, setProject }: FormProps) {
  return (
    <label>
      Indexed project (optional)
      <input value={project} onChange={(event) => setProject(event.target.value)} />
      <small>The agents then also see the classes of that project that belong to this code.</small>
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
      <form onSubmit={(event) => { event.preventDefault(); run(); }}>
        <label>
          Project name
          <input required value={project} onChange={(event) => setProject(event.target.value)} />
        </label>
        <label>
          Folder with Java files
          <input type="file" multiple webkitdirectory=""
            onChange={(event) => setFiles([...event.target.files!].filter((file) => file.name.endsWith(".java")))} />
          <small>{files.length} Java files chosen. Other files are left out. The limit is 500.</small>
        </label>
        <button disabled={busy || !files.length || files.length > 500}>{busy ? "Indexing…" : "Index"}</button>
        <p role="status">{done}</p>
      </form>
      <Problem error={error} retry={run} />
    </>
  );
}
