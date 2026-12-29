import type { Message } from "./api";

/** One question with its answer from the documents, and maybe a second one from the web. */
export type Turn = {
  question: Message;
  answer: Message;
  webAnswer: Message | null;
  /** True while the student can allow a web search for this question. */
  canSearchWeb: boolean;
};

/** Puts the messages of a saved chat together again. */
export function toTurns(messages: readonly Message[]): Turn[] {
  const turns: Turn[] = [];
  let question: Message | null = null;
  for (const message of messages) {
    if (message.role === "user") {
      question = message;
    } else if (message.source_type === "web") {
      // The answer from the web belongs to one answer, and that is not always the last one.
      const turn = turns.find(({ answer }) => answer.id === message.web_answer_to);
      if (turn) turn.webAnswer = message;
    } else if (question) {
      turns.push({ question, answer: message, webAnswer: null, canSearchWeb: false });
      question = null;
    }
  }
  // Asking again below every old question would be annoying, so only below the last one.
  const last = turns.at(-1);
  if (last) {
    last.canSearchWeb =
      last.question.mode === "document_web" &&
      last.webAnswer === null &&
      (last.answer.answer_status === "not_found" || last.answer.answer_status === "partial");
  }
  return turns;
}
