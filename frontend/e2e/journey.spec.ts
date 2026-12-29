import {
  ask,
  choose,
  expect,
  expectMarked,
  lastTurn,
  logIn,
  newEmail,
  NOTES,
  PASSWORD,
  pdfOf,
  QUESTION,
  row,
  test,
  upload,
  visitorTest,
} from "./app";
import { makePdf } from "./pdf";

visitorTest("from a new account to the marked line in the PDF", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Start with your first PDF" }).click();
  const email = newEmail();
  await page.getByLabel("Name").fill("Asha Rao");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Hello, Asha Rao" })).toBeVisible();

  await page.getByRole("link", { name: "Documents", exact: true }).click();
  // The dashboard has an upload button, too. A test is fast enough to use it by mistake.
  await expect(page.getByRole("heading", { name: "Documents", level: 1 })).toBeVisible();
  const filler = Array.from({ length: 9 }, (_, index) => `Page ${index + 1} has no news.`);
  const pages = [...filler.slice(0, 7), NOTES[1], ...filler.slice(7)];
  await choose(page, "databases.pdf", makePdf(pages));
  const document = row(page, "databases.pdf");
  // The page asks again by itself until the worker is done.
  await expect(document.getByRole("status")).toHaveText("Ready", { timeout: 60_000 });
  await document.getByRole("link", { name: "Ask about this" }).click();

  await ask(page, QUESTION);
  const turn = lastTurn(page);
  await expect(turn.getByText("Supported by your documents")).toBeVisible();
  await expect(turn.getByText(QUESTION)).toBeVisible();
  await expect(turn.getByRole("list", { name: "Sources" })).toContainText("databases.pdf, page 8");

  await turn.getByRole("button", { name: "Source 1: databases.pdf, page 8" }).click();
  const pdf = pdfOf(page, "databases.pdf");
  await expect(pdf.getByText("8 / 10")).toBeVisible();
  await expectMarked(pdf, NOTES[1]);
  await pdf.getByRole("button", { name: "Larger" }).click();
  await expectMarked(pdf, NOTES[1]); // The marker stays on the words.
  await pdf.getByRole("button", { name: "Close the PDF" }).click();
  await expect(pdf).toBeHidden();

  // Everything is saved, and the login cookie brings the student back in.
  await page.reload();
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();

  const chat = page.url();
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByRole("link", { name: "Start with your first PDF" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("button", { name: "Log in" })).toBeVisible();
  await expect(page.getByText(QUESTION)).toHaveCount(0);

  // A saved link to the chat opens it, but only after the login.
  await page.goto(chat);
  await logIn(page, email);
  await expect(lastTurn(page).getByText(QUESTION)).toBeVisible();
});

test("a follow-up question, and then renaming and deleting the chat", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await ask(page, "What is atomic?");
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();
  await ask(page, "And why?");
  await expect(page.getByRole("article")).toHaveCount(2);
  // The student sees how the question was understood.
  await expect(page.getByText("Understood as: And why? (about: What is atomic?)")).toBeVisible();

  await page.getByRole("link", { name: "Chat history" }).click();
  await page.getByRole("button", { name: "Rename What is atomic?" }).click();
  await page.getByLabel("New title").fill("Transactions");
  await page.getByRole("button", { name: "Save" }).click();
  await row(page, "Transactions").getByRole("link").click();
  await expect(page.getByRole("article")).toHaveCount(2);

  await page.getByRole("link", { name: "Chat history" }).click();
  await page.getByRole("button", { name: "Delete Transactions" }).click();
  await page.getByRole("button", { name: "Keep" }).click();
  await expect(row(page, "Transactions")).toBeVisible();
  await page.getByRole("button", { name: "Delete Transactions" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("No chats yet.")).toBeVisible();
});

test("after a document is deleted, old answers keep only its name and page", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await ask(page, QUESTION);
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();

  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await row(page, "notes.pdf").getByRole("button", { name: "Delete" }).click();
  await page
    .getByRole("group", { name: /Delete this document for good/ })
    .getByRole("button", { name: "Delete" })
    .click();
  await expect(row(page, "notes.pdf")).toHaveCount(0);

  await page.getByRole("navigation", { name: "Recent chats" }).getByText(QUESTION).click();
  const sources = lastTurn(page).getByRole("list", { name: "Sources" });
  await expect(sources).toHaveText(/notes\.pdf, page 2 \(deleted\)/);
  await expect(sources).not.toContainText(NOTES[1]);
  await expect(lastTurn(page).getByRole("button", { name: /^Source 1/ })).toBeDisabled();
});
