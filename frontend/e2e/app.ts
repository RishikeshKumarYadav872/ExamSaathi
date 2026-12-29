/** What a student does, in one place. A change of the page then needs one change here. */
import { randomUUID } from "node:crypto";

import { type Browser, expect, type Locator, type Page, test as base } from "@playwright/test";

import { makePdf } from "./pdf";

export { expect };

export const PASSWORD = "seven purple kettles";
export const NOTES = ["An index makes reading faster.", "A transaction is atomic and durable."];
/** Shares no word with NOTES, so only the search by meaning can find the right page. */
export const QUESTION = "What if a bank transfer fails halfway?";

export type Student = { name: string; email: string };

/** Collects what must never happen on any page, no matter what a test looks at. */
function watch(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(`Script error: ${error.message}`));
  page.on("dialog", (dialog) => {
    problems.push(`A dialog opened: ${dialog.message()}`);
    void dialog.dismiss();
  });
  page.on("console", (message) => {
    // The browser reports every reply such as 401 itself. Tests that expect one check the page.
    if (message.type() === "error" && !message.text().startsWith("Failed to load resource")) {
      problems.push(`Console: ${message.text()}`);
    }
  });
  return problems;
}

/** Somebody who has no account yet. */
export const visitorTest = base.extend<{
  /** Another computer with its own login. */
  openBrowser: () => Promise<Page>;
}>({
  page: async ({ page }, run) => {
    const problems = watch(page);
    await run(page);
    expect(problems).toEqual([]);
  },
  openBrowser: async ({ browser }, run, info) => {
    const opened: { page: Page; problems: string[] }[] = [];
    await run(async () => {
      const page = await openPage(browser, info.project.use.baseURL!);
      opened.push({ page, problems: watch(page) });
      return page;
    });
    for (const { page, problems } of opened) {
      expect(problems).toEqual([]);
      await page.context().close();
    }
  },
});

/** Every test gets a new student, who is logged in on `page`. */
export const test = visitorTest.extend<{ student: Student }>({
  student: [
    async ({ page }, run) => {
      await run(await enterAs(page, "Asha Rao"));
    },
    { auto: true },
  ],
});

async function openPage(browser: Browser, baseURL: string): Promise<Page> {
  return (await browser.newContext({ baseURL })).newPage();
}

export function newEmail(): string {
  return `${randomUUID()}@example.com`;
}

/** The short way, without the forms. journey.spec.ts tests the forms. */
export async function enterAs(page: Page, name: string): Promise<Student> {
  const student = { name, email: newEmail() };
  const account = { email: student.email, password: PASSWORD };
  const register = "/api/v1/auth/register";
  const created = await page.request.post(register, { data: { ...account, full_name: name } });
  expect(created.status()).toBe(201);
  // The browser keeps the login cookie of this reply.
  expect((await page.request.post("/api/v1/auth/login", { data: account })).ok()).toBe(true);
  return student;
}

export async function logIn(page: Page, email: string, password = PASSWORD): Promise<void> {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

/** The line of a document or a chat in a list. */
export function row(page: Page, name: string): Locator {
  const link = page.getByRole("link", { name, exact: true });
  return page.getByRole("main").getByRole("listitem").filter({ has: link });
}

export async function choose(page: Page, name: string, file: Buffer): Promise<void> {
  await page
    .getByLabel("PDF files")
    .setInputFiles({ name, mimeType: "application/pdf", buffer: file });
}

/** Uploads a PDF and waits until the worker has read it. */
export async function upload(page: Page, name: string, pages: string[]): Promise<void> {
  await page.goto("/documents");
  await choose(page, name, makePdf(pages));
  await expect(row(page, name).getByRole("status")).toHaveText("Ready", { timeout: 60_000 });
}

export async function ask(page: Page, question: string): Promise<void> {
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
}

/** The newest question with its answer. */
export function lastTurn(page: Page): Locator {
  return page.getByRole("article").last();
}

export function pdfOf(page: Page, name: string): Locator {
  return page.getByRole("region", { name: `PDF: ${name}` });
}

/** Checks with numbers that the yellow marker lies on these words, and that both are visible. */
export async function expectMarked(pdf: Locator, words: string): Promise<void> {
  const mark = pdf.locator(".quote-marks > div").first();
  await expect(mark).toBeInViewport();
  const text = pdf.locator(".textLayer").getByText(words);
  await expect(async () => {
    const [marked, written] = [await mark.boundingBox(), await text.boundingBox()];
    if (!marked || !written) throw new Error("Not drawn yet");
    const shared = (start: "x" | "y", size: "width" | "height") =>
      Math.min(marked[start] + marked[size], written[start] + written[size]) -
      Math.max(marked[start], written[start]);
    expect(shared("x", "width")).toBeGreaterThan(written.width * 0.9);
    expect(shared("y", "height")).toBeGreaterThan(written.height * 0.7);
    expect(marked.width).toBeLessThan(written.width * 1.2);
  }).toPass({ timeout: 10_000 });
}
