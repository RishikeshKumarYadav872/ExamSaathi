/** The part of one text piece that belongs to a quote. */
export type QuotePart = { piece: number; start: number; end: number };

const LETTER = /[\p{L}\p{N}\p{M}]/u;

/**
 * Finds a quote in the text pieces of a PDF page.
 *
 * Our server and the browser read a PDF with different programs. They agree about letters and
 * numbers, but not about spaces, line breaks, hyphens or the "ﬁ" that is one character. So we
 * compare only letters and numbers, and remember where each one came from.
 */
export function findQuote(pieces: readonly string[], quote: string): QuotePart[] | null {
  const needle = letters(quote)
    .map(({ letter }) => letter)
    .join("");
  if (needle.length < 3) return null; // It would "match" almost everywhere.
  const page = pieces.flatMap((text, piece) => letters(text).map((found) => ({ ...found, piece })));
  // Each letter is one element, but some have two units in a string, so we count units.
  const text = page.map(({ letter }) => letter).join("");
  const at = text.indexOf(needle);
  if (at === -1) return null;

  const parts: QuotePart[] = [];
  let unit = 0;
  for (const { letter, piece, start, end } of page) {
    if (unit >= at && unit < at + needle.length) {
      const last = parts.at(-1);
      if (last?.piece === piece) last.end = end;
      else parts.push({ piece, start, end });
    }
    unit += letter.length;
  }
  return parts;
}

function letters(text: string): { letter: string; start: number; end: number }[] {
  const found = [];
  let start = 0;
  for (const character of text) {
    const end = start + character.length;
    // "ﬁ" becomes "f" and "i", "é" becomes "e" and its accent.
    for (const letter of character.normalize("NFKD").toLowerCase()) {
      if (LETTER.test(letter)) found.push({ letter, start, end });
    }
    start = end;
  }
  return found;
}
