/** One round through quiz questions or flashcards. The numbers are positions in the list. */
export type Round = { order: number[]; position: number; missed: number[] };

export function startRound(order: number[]): Round {
  return { order, position: 0, missed: [] };
}

export function firstRound(length: number): Round {
  return startRound(Array.from({ length }, (_, index) => index));
}

/** The question or card on the screen, or null after the last one. */
export function current({ order, position }: Round): number | null {
  return order[position] ?? null;
}

/** Goes on to the next one, and remembers this one if the student did not know it. */
export function next(round: Round, isKnown: boolean): Round {
  const now = current(round);
  if (now === null) return round;
  return {
    ...round,
    position: round.position + 1,
    missed: isKnown ? round.missed : [...round.missed, now],
  };
}
