export type AnswerLine = { text: string; positions: number[] };

/**
 * Splits an answer into its statements and the numbers of their citations.
 *
 * Only numbers at the end of a line are citations. "a[1]" inside a line is code.
 */
export function parseAnswer(content: string, known: ReadonlySet<number>): AnswerLine[] {
  return content.split("\n").map((line) => {
    const match = /^(.*?) ((?:\[\d+\])+)$/.exec(line);
    if (!match) return { text: line, positions: [] };
    const positions = Array.from(match[2].matchAll(/\d+/g), (number) => Number(number[0]));
    // A number without a source would be a dead button, so we leave such a line unchanged.
    return positions.every((position) => known.has(position))
      ? { text: match[1], positions }
      : { text: line, positions: [] };
  });
}
