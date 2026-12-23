import type { PullRequestReview, Run } from "./api";

export function PullRequestResult({ review, run }: { review: PullRequestReview; run: Run }) {
  const findings = [...review.comments, ...review.elsewhere].sort(
    (a, b) => a.path.localeCompare(b.path) || a.line - b.line,
  );
  // The first result is this review as text. A second one says whether it was posted.
  const outcome = run.results[1]?.replace("pr_review: ", "");
  const address = outcome?.match(/^posted at (https:\/\/github\.com\/\S+)$/)?.[1];

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      {run.status === "finished" && (
        <p className="font-medium">
          {address ? <a href={address} target="_blank" rel="noreferrer" className="text-accent underline">Open the posted review on GitHub</a>
            : outcome ?? "Not posted: this server has no GitHub token."}
        </p>
      )}
      <p className="max-w-[75ch]">{review.summary}</p>
      {review.warnings.map((warning) => (
        <p key={warning} className="rounded-md bg-bug-soft px-3 py-2 text-sm wrap-anywhere text-bug">{warning}</p>
      ))}
      <ul className="grid gap-3">
        {findings.map((finding, index) => (
          <li key={index} className="rounded-lg border border-line bg-panel p-4">
            <p className="mb-2 flex flex-wrap items-center gap-2 text-sm">
              <strong className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${finding.severity === "bug" ? "bg-bug-soft text-bug" : "bg-risky-soft text-risky"}`}>
                {finding.severity}
              </strong>
              <code className="font-mono text-[0.8125rem] wrap-anywhere">{finding.path}:{finding.line}</code>
            </p>
            <p className="max-w-[75ch] wrap-anywhere">{finding.problem}</p>
            <p className="mt-1 max-w-[75ch] wrap-anywhere text-muted">Fix: {finding.fix}</p>
          </li>
        ))}
      </ul>
      {review.skipped.length > 0 && (
        <section>
          <h3 className="font-semibold">Not reviewed</h3>
          <ul className="list-disc pl-5 text-sm">{review.skipped.map((reason) => <li key={reason}>{reason}</li>)}</ul>
        </section>
      )}
    </div>
  );
}
