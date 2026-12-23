import type { PullRequestReview, Run } from "./api";

export function PullRequestResult({ review, run }: { review: PullRequestReview; run: Run }) {
  const findings = [...review.comments, ...review.elsewhere].sort(
    (a, b) => a.path.localeCompare(b.path) || a.line - b.line,
  );
  // The first result is this review as text. A second one says whether it was posted.
  const outcome = run.results[1]?.replace("pr_review: ", "");
  const address = outcome?.match(/^posted at (https:\/\/github\.com\/\S+)$/)?.[1];

  return (
    <section>
      <h2>Review</h2>
      <p>{review.summary}</p>
      {review.warnings.map((warning) => <p className="problem" key={warning}>{warning}</p>)}
      <ul className="findings">
        {findings.map((finding, index) => (
          <li key={index} data-severity={finding.severity}>
            <p><strong>{finding.severity}</strong> <code>{finding.path}:{finding.line}</code></p>
            <p>{finding.problem}</p>
            <p>Fix: {finding.fix}</p>
          </li>
        ))}
      </ul>
      {review.skipped.length > 0 && (
        <>
          <h3>Not reviewed</h3>
          <ul>{review.skipped.map((reason) => <li key={reason}>{reason}</li>)}</ul>
        </>
      )}
      {run.status === "finished" && (
        <p>
          {address ? <a href={address} target="_blank" rel="noreferrer">Open the posted review on GitHub</a>
            : outcome ?? "Not posted: this server has no GitHub token."}
        </p>
      )}
    </section>
  );
}
