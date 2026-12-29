import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import type { Round } from "@/lib/round";

type Props = {
  round: Round;
  /** Such as "You answered 7 of 10 correctly." */
  result: string;
  onRepeatMissed: () => void;
  onRestart: () => void;
};

export function RoundEnd({ round, result, onRepeatMissed, onRestart }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  // The button that the student used is gone, so the keyboard needs a new place.
  useEffect(() => heading.current?.focus(), []);
  const { length } = round.missed;
  return (
    <div className="space-y-4 rounded-xl border bg-card p-6 text-center">
      <h2 ref={heading} tabIndex={-1} className="font-heading text-xl font-semibold outline-none">
        {result}
      </h2>
      <div className="flex flex-wrap justify-center gap-2">
        {length > 0 && (
          <Button onClick={onRepeatMissed}>
            Repeat the {length === 1 ? "one" : length} you missed
          </Button>
        )}
        <Button variant="outline" onClick={onRestart}>
          Start again
        </Button>
      </div>
    </div>
  );
}
