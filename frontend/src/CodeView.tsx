import type { Coverage } from "./api";

/** Code with line numbers. With coverage, it marks the lines that the tests missed. */
export function CodeView({ code, coverage = null }: { code: string; coverage?: Coverage | null }) {
  const neverRan = new Set(coverage?.never_ran);
  const halfTested = new Set(coverage?.half_tested);
  const mark = (line: number) =>
    neverRan.has(line) ? { note: "never ran", look: "bg-bug-soft", ink: "text-bug" }
    : halfTested.has(line) ? { note: "tested one way only", look: "bg-risky-soft", ink: "text-risky" }
    : { note: "", look: "", ink: "" };
  return (
    <div className="max-h-[36rem] overflow-auto rounded-lg border border-line bg-panel py-3 font-mono text-[0.8125rem] leading-5">
      <div className="w-max min-w-full">
        {code.trimEnd().split(/\r\n|\r|\n/).map((text, index) => {
          const { note, look, ink } = mark(index + 1);
          return (
            <div key={index} className={`flex pr-4 ${look}`}>
              <span className="w-12 shrink-0 pr-4 text-right text-muted select-none">{index + 1}</span>
              <span className="whitespace-pre">{text || " "}</span>
              {note && <span className={`ml-auto pl-8 font-sans text-xs leading-5 select-none ${ink}`}>{note}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}
