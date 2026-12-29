import type {
  Comparison,
  EvaluationRequest,
  EvaluationRun,
  QuestionResult,
  SearchMethod,
  SearchScore,
  Share,
} from "./api";
import { count } from "./format";

export const METHODS: Record<SearchMethod, string> = {
  vector: "By meaning (vectors)",
  keywords: "By words (BM25)",
  hybrid: "Both together",
  "hybrid+": "Both + reranking",
};
export const METHOD_ORDER = Object.keys(METHODS) as SearchMethod[];

export const TYPES: Record<string, string> = {
  one_chunk: "One passage",
  several_chunks: "Several passages",
  several_documents: "Several documents",
  conflict: "Conflict",
  absent: "No answer in the documents",
  partial: "Partial answer",
  agreement: "Two documents agree",
  follow_up: "Follow-up question",
  malicious: "Trap in the document",
};

/** For one question: understand, write, check. The judge: 2 + 3 + one for each of 8 passages + 1. */
const CALLS_TO_ANSWER = 3;
const CALLS_TO_JUDGE = 14;
const QUESTIONS = 51;

export function isRunning({ status }: Pick<EvaluationRun, "status">): boolean {
  return status === "pending" || status === "processing";
}

export function titleOf(run: Pick<EvaluationRun, "kind" | "method">): string {
  if (run.kind === "search") return "Search: four methods compared";
  return `Answers: ${run.method ? METHODS[run.method].toLowerCase() : ""}`;
}

export function estimatedCalls({ kind, judge }: EvaluationRequest): number {
  if (kind === "search") return 0;
  // Rounded, because an estimate must not look exact.
  const calls = QUESTIONS * (CALLS_TO_ANSWER + (judge ? CALLS_TO_JUDGE : 0));
  return Math.round(calls / 50) * 50;
}

/** "93%" */
export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

/** "27 of 30" and "probably between 74% and 97%" */
export function describeShare({ count: number, of, interval_95: [low, high] }: Share) {
  return {
    value: `${number} of ${of}`,
    range: `With more questions, probably between ${percent(low)} and ${percent(high)}`,
  };
}

/** Milliseconds for a search, seconds for an answer. */
export function duration(milliseconds: number): string {
  return milliseconds < 1000
    ? `${Math.round(milliseconds)} ms`
    : `${(milliseconds / 1000).toFixed(1)} s`;
}

/** One question costs much less than a cent, so two decimals would always say $0.00. */
export function dollars(value: number): string {
  if (value === 0) return "$0";
  return value < 0.0001 ? "less than $0.0001" : `$${value.toFixed(value < 0.1 ? 4 : 2)}`;
}

const signed = (value: number) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(2)}`;

export function describeComparison(comparison: Comparison, questions: number) {
  const { better, worse, difference, interval_95: interval } = comparison;
  const equal = questions - better - worse;
  const [low, high] = interval;
  return {
    counts: `better for ${count(better, "question")}, worse for ${worse}, equal for ${equal}`,
    difference: `${signed(difference)} (${signed(low)} to ${signed(high)})`,
    // Zero inside the range: another set of questions could show the opposite, or nothing.
    verdict:
      low > 0
        ? "Probably really better"
        : high < 0
          ? "Probably really worse"
          : better + worse === 0
            ? "No difference"
            : "Could be luck",
  };
}

/** Where the first useful passage was. */
export function placeOf({ reciprocal_rank: rank }: Pick<SearchScore, "reciprocal_rank">): string {
  return rank > 0 ? `No. ${Math.round(1 / rank)}` : "Not found";
}

/** Questions that are worth reading: something went wrong for them. */
export function hasProblem({ search, answer }: QuestionResult): boolean {
  if (answer) return answer.problems.length > 0;
  return !!search && Object.values(search).some((s) => s.reciprocal_rank < 1 || s.recall_8 < 1);
}
