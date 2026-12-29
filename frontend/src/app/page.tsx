import Link from "next/link";

import { Logo } from "@/components/logo";
import { buttonClass } from "@/components/ui/button";

const POINTS = [
  {
    title: "Only your documents",
    text: "Answers come from the PDFs you upload. If the answer is not in them, you are told so instead of getting a guess.",
  },
  {
    title: "Every statement has a page",
    text: "Click a source, and your PDF opens at that page with the exact words marked.",
  },
  {
    title: "The web only if you say so",
    text: "You can allow a web search when your documents are not enough. Its answer is always kept apart.",
  },
];

export default function Home() {
  return (
    <>
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 p-4 sm:px-8">
        <Logo />
        <nav aria-label="Account" className="flex gap-2">
          <Link href="/login" className={buttonClass({ variant: "ghost" })}>
            Log in
          </Link>
          <Link href="/register" className={buttonClass({ variant: "outline" })}>
            Create an account
          </Link>
        </nav>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-12 sm:px-8 sm:py-20">
        <div className="grid items-center gap-12 lg:grid-cols-[1.1fr_1fr]">
          <div className="space-y-6">
            <h1 className="font-heading text-4xl leading-[1.1] font-semibold tracking-tight text-balance sm:text-5xl">
              Ask your notes. See <span className="marked">the exact line</span> that answers.
            </h1>
            <p className="max-w-prose text-lg text-pretty text-muted-foreground">
              Upload your lecture notes and textbook chapters as PDFs, ask questions in your own
              words, and check every answer on the page it comes from.
            </p>
            <Link href="/register" className={buttonClass()}>
              Start with your first PDF
            </Link>
          </div>
          <Example />
        </div>
        <ul className="mt-20 grid gap-8 border-t pt-10 sm:grid-cols-3">
          {POINTS.map(({ title, text }) => (
            <li key={title} className="space-y-1.5">
              <h2 className="font-medium">{title}</h2>
              <p className="text-sm text-pretty text-muted-foreground">{text}</p>
            </li>
          ))}
        </ul>
      </main>
      <footer className="mx-auto w-full max-w-5xl p-4 text-sm text-muted-foreground sm:px-8">
        <Link href="/status" className="underline-offset-4 hover:underline">
          System status
        </Link>
      </footer>
    </>
  );
}

/** An invented page and question, and it says so. */
function Example() {
  return (
    <figure className="space-y-3">
      <div className="rounded-xl border bg-card p-5 shadow-sm">
        <p className="ml-auto w-fit rounded-2xl bg-secondary px-4 py-2 text-sm">
          When does a deadlock happen?
        </p>
        <p className="mt-4 text-sm">
          A deadlock happens when processes wait for each other in a circle.
          <span className="ml-1 rounded bg-marker px-1.5 align-text-top text-xs font-semibold text-marker-foreground">
            1
          </span>
        </p>
        <div className="mt-5 border-t pt-4 font-heading text-sm leading-relaxed text-muted-foreground">
          <p className="mb-1 font-sans text-xs">Operating systems.pdf, page 12</p>
          Each process holds one resource and asks for the next.{" "}
          <span className="marked text-foreground">
            If the processes wait for each other in a circle, none of them can continue.
          </span>{" "}
          This state is called a deadlock.
        </div>
      </div>
      <figcaption className="text-xs text-muted-foreground">
        An example of a question and its source.
      </figcaption>
    </figure>
  );
}
