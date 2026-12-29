"use client";

import { useEffect, useRef, useState } from "react";

import { RoundEnd } from "@/components/learn/round-end";
import { type OpenSource, Points } from "@/components/learn/sources";
import { Button } from "@/components/ui/button";
import type { OpenQuestion } from "@/lib/api";
import { current, firstRound, next, startRound } from "@/lib/round";

export function Flashcards({ cards, onOpen }: { cards: OpenQuestion[]; onOpen: OpenSource }) {
  const [round, setRound] = useState(() => firstRound(cards.length));
  const [isOpen, setIsOpen] = useState(false);
  const front = useRef<HTMLHeadingElement>(null);
  const known = useRef<HTMLButtonElement>(null);
  const index = current(round);

  // The button that showed the answer is gone, so the keyboard needs a new place.
  useEffect(() => {
    if (isOpen) known.current?.focus();
  }, [isOpen]);

  function go(to: typeof round) {
    setRound(to);
    setIsOpen(false);
    requestAnimationFrame(() => front.current?.focus());
  }

  if (index === null) {
    const right = round.order.length - round.missed.length;
    return (
      <RoundEnd
        round={round}
        result={
          round.missed.length === 0
            ? "You knew every card."
            : `You knew ${right} of ${round.order.length} cards.`
        }
        onRepeatMissed={() => go(startRound(round.missed))}
        onRestart={() => go(firstRound(cards.length))}
      />
    );
  }

  const { question, answer } = cards[index];
  return (
    <section className="space-y-3">
      <p className="text-sm text-muted-foreground">
        Card {round.position + 1} of {round.order.length}
      </p>
      <div className="flex min-h-64 flex-col justify-center gap-6 rounded-xl border bg-card p-6">
        <h2
          ref={front}
          tabIndex={-1}
          className="text-center text-lg font-medium text-balance break-words outline-none"
        >
          {question}
        </h2>
        <div aria-live="polite" className="empty:hidden">
          {isOpen && (
            <div className="border-t pt-6">
              <Points points={answer} onOpen={onOpen} />
            </div>
          )}
        </div>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        {isOpen ? (
          <>
            <Button variant="outline" onClick={() => go(next(round, false))}>
              I did not know it
            </Button>
            <Button ref={known} onClick={() => go(next(round, true))}>
              I knew it
            </Button>
          </>
        ) : (
          <Button onClick={() => setIsOpen(true)}>Show the answer</Button>
        )}
      </div>
    </section>
  );
}
