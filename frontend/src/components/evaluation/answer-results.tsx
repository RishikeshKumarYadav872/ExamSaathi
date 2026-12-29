import { Bar } from "@/components/evaluation/search-results";
import type { AnswerSummary, Share } from "@/lib/api";
import { describeShare, dollars, duration } from "@/lib/evaluation";
import { count } from "@/lib/format";

const GRADES = [
  {
    key: "faithfulness",
    label: "Faithfulness",
    help: "Does the text that was read support every statement of the answer?",
  },
  {
    key: "answer_relevancy",
    label: "Answer relevancy",
    help: "Does the answer fit the question? With our embedding model, even unrelated texts get about half of the points, so compare it only with other measurements of this app.",
  },
  {
    key: "context_precision",
    label: "Context precision",
    help: "Are the useful passages in front of the useless ones?",
  },
  {
    key: "context_recall",
    label: "Context recall",
    help: "Do the passages contain everything that the correct answer needs?",
  },
] as const;

export function AnswerResults({ summary }: { summary: AnswerSummary }) {
  const { latency, questions, answer_cost: answerCost, judge_cost: judgeCost } = summary;
  return (
    <div className="space-y-6">
      <dl className="grid gap-3 sm:grid-cols-2">
        <Tile label="Answers without a problem" share={summary.without_problems} />
        <Tile
          label="Rightly answered or rightly refused"
          share={summary.right_to_answer_or_refuse}
        />
        <Tile label="Answered, but should refuse" share={summary.wrongly_answered} />
        <Tile label="Refused, but the answer exists" share={summary.wrongly_refused} />
      </dl>
      <section className="space-y-2">
        <h3 className="font-medium">Grades from the AI judge (RAGAS)</h3>
        <ul className="divide-y rounded-xl border bg-card text-sm">
          {GRADES.map(({ key, label, help }) => {
            const grade = summary[key];
            return (
              <li key={key} className="flex items-start justify-between gap-4 p-3">
                <span className="min-w-0">
                  <span className="font-medium">{label}</span>
                  <span className="block text-muted-foreground">
                    {help}
                    {grade && ` ${count(grade.questions, "question")} graded.`}
                  </span>
                </span>
                <span className="w-28 shrink-0">
                  {grade ? <Bar value={grade.mean} /> : <NotMeasured />}
                </span>
              </li>
            );
          })}
        </ul>
        <p className="text-sm text-muted-foreground">
          A judge can be wrong, too, above all if the same model wrote the answers. Read some of
          them yourself.
        </p>
      </section>
      <section className="space-y-2">
        <h3 className="font-medium">Time and cost</h3>
        <dl className="divide-y rounded-xl border bg-card text-sm">
          <Fact label="Average time for an answer">{duration(latency.average_ms)}</Fact>
          <Fact label="95 of 100 answers were faster than">{duration(latency.p95_ms)}</Fact>
          <Fact label="Tokens for a question (read + written)">
            {Math.round(summary.average_input_tokens).toLocaleString("en")} +{" "}
            {Math.round(summary.average_output_tokens).toLocaleString("en")}
          </Fact>
          <Fact label="Price of one answer in the paid tier">
            {answerCost === null ? <NotMeasured /> : dollars(answerCost / questions)}
          </Fact>
          <Fact label="Price of all grades in the paid tier">
            {judgeCost === null ? <NotMeasured /> : dollars(judgeCost)}
          </Fact>
        </dl>
      </section>
    </div>
  );
}

function Tile({ label, share }: { label: string; share: Share | null }) {
  const text = share && describeShare(share);
  return (
    <div className="rounded-xl border bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd>
        {text ? (
          <>
            <span className="text-2xl font-semibold">{text.value}</span>
            <span className="block text-sm text-muted-foreground">{text.range}</span>
          </>
        ) : (
          <NotMeasured />
        )}
      </dd>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 p-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right tabular-nums">{children}</dd>
    </div>
  );
}

function NotMeasured() {
  return <span className="text-sm text-muted-foreground">Not measured</span>;
}
