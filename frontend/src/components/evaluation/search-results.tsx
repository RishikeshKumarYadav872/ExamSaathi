import type { SearchSummary } from "@/lib/api";
import { describeComparison, duration, METHOD_ORDER, METHODS } from "@/lib/evaluation";

const MEASURES = [
  { key: "recall_1", label: "Recall@1" },
  { key: "recall_3", label: "Recall@3" },
  { key: "recall_8", label: "Recall@8" },
  { key: "precision_8", label: "Precision@8" },
  { key: "reciprocal_rank", label: "MRR" },
] as const;

export function SearchResults({ summary }: { summary: SearchSummary }) {
  const { methods, comparisons, questions } = summary;
  return (
    <div className="space-y-6">
      <div className="overflow-x-auto rounded-xl border bg-card" tabIndex={0}>
        <table className="w-full min-w-2xl text-sm">
          <caption className="sr-only">Search quality of the four methods</caption>
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th scope="col" className="p-3 font-medium">
                Method
              </th>
              {MEASURES.map(({ key, label }) => (
                <th key={key} scope="col" className="p-3 font-medium">
                  {label}
                </th>
              ))}
              <th scope="col" className="p-3 text-right font-medium">
                Average time
              </th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {METHOD_ORDER.map((method) => (
              <tr key={method}>
                <th scope="row" className="p-3 text-left font-medium whitespace-nowrap">
                  {METHODS[method]}
                </th>
                {MEASURES.map(({ key }) => (
                  <td key={key} className="p-3">
                    <Bar value={methods[method][key]} />
                  </td>
                ))}
                <td className="p-3 text-right tabular-nums">
                  {duration(methods[method].latency.average_ms)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="grid gap-x-6 gap-y-2 text-sm text-muted-foreground sm:grid-cols-2">
        <Term name="Recall@8">
          how much of the needed text is among the first 8 passages, which Gemini reads
        </Term>
        <Term name="Precision@8">
          how many of these 8 are useful. Most questions need one passage, so it cannot be high
        </Term>
        <Term name="MRR">1.00 means that the first passage is always a useful one</Term>
        <Term name="Recall@1">stays below 1.00, because some questions need two passages</Term>
        <Term name="Time">
          without the database, because the sample documents are searched in memory
        </Term>
      </dl>
      <section className="space-y-2">
        <h3 className="font-medium">Is the difference real?</h3>
        <ul className="divide-y rounded-xl border bg-card text-sm">
          {comparisons.map((comparison) => {
            const { counts, difference, verdict } = describeComparison(comparison, questions);
            const { first, second, measure } = comparison;
            return (
              <li
                key={`${first} ${second} ${measure}`}
                className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 p-3"
              >
                <span className="min-w-0">
                  <span className="font-medium">{METHODS[second]}</span> instead of{" "}
                  {METHODS[first].toLowerCase()}, {measure === "recall_8" ? "Recall@8" : "MRR"}
                  <span className="block text-muted-foreground">{counts}</span>
                </span>
                <span className="text-right">
                  {verdict}
                  <span className="block text-muted-foreground tabular-nums">{difference}</span>
                </span>
              </li>
            );
          })}
        </ul>
        <p className="text-sm text-muted-foreground">
          In brackets: the range in which the true difference probably is. If it contains 0, other
          questions could show the opposite.
        </p>
      </section>
    </div>
  );
}

/** The number, and a thin bar to compare it with the rows above and below. */
export function Bar({ value }: { value: number }) {
  return (
    <span className="block min-w-20 space-y-1">
      <span className="tabular-nums">{value.toFixed(2)}</span>
      <span aria-hidden className="block h-1.5 rounded-r-full bg-muted">
        <span
          className="block h-full rounded-r-full bg-ring"
          style={{ width: `${Math.min(Math.max(value, 0), 1) * 100}%` }}
        />
      </span>
    </span>
  );
}

function Term({ name, children }: { name: string; children: string }) {
  return (
    <div>
      <dt className="inline font-medium text-foreground">{name}:</dt>{" "}
      <dd className="inline">{children}.</dd>
    </div>
  );
}
