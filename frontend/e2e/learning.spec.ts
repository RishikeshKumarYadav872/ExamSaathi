import { expect, expectMarked, NOTES, pdfOf, row, test, upload } from "./app";

test("a quiz: one right and one wrong answer, and the source of each", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await row(page, "notes.pdf").getByRole("link", { name: "Learn with this" }).click();
  await page.getByRole("radio", { name: /^Quiz/ }).check();
  await page.getByLabel("How many").selectOption("5");
  await page.getByRole("button", { name: "Make quiz" }).click();
  await expect(page.getByText("Question 1 of 2")).toBeVisible({ timeout: 60_000 });
  await expect(
    page.getByText("You asked for 5. We found 2 that your document clearly supports."),
  ).toBeVisible();

  await page.getByRole("button", { name: NOTES[0] }).click();
  await expect(page.getByText("Correct.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Source: page 1" }).click();
  await expectMarked(pdfOf(page, "notes.pdf"), NOTES[0]);
  await page.getByRole("button", { name: "Next question" }).click();
  await page.getByRole("button", { name: "Wrong 1" }).click();
  await expect(page.getByText("Not correct.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: `${NOTES[1]} (correct answer)` })).toBeVisible();
  await page.getByRole("button", { name: "Show the result" }).click();
  await expect(page.getByRole("heading", { name: "You answered 1 of 2 correctly." })).toBeVisible();
  await page.getByRole("button", { name: "Repeat the one you missed" }).click();
  await expect(page.getByText("Question 1 of 1")).toBeVisible();
});

test("a summary has a page for every point, and is saved", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/learn");
  await page.getByRole("radio", { name: /^Revision notes/ }).check();
  await page.getByRole("button", { name: "Make revision notes" }).click();
  await expect(page.getByRole("button", { name: "Source: page 1" })).toBeVisible({
    timeout: 60_000,
  });
  await page.getByRole("button", { name: "Source: page 2" }).click();
  await expectMarked(pdfOf(page, "notes.pdf"), NOTES[1]);

  await page.getByRole("link", { name: "All study material" }).click();
  await page.getByRole("button", { name: /^Delete Revision notes/ }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your study material" })).toHaveCount(0);
});

test("flashcards and a comparison", async ({ page }) => {
  await upload(page, "one.pdf", ["A stack is last in, first out."]);
  await upload(page, "two.pdf", ["A queue is first in, first out."]);
  await page.goto("/learn");
  await page.getByRole("radio", { name: /^Flashcards/ }).check();
  await page.getByRole("button", { name: "Make flashcards" }).click();
  await expect(page.getByText("What does it say about out.?")).toBeVisible({ timeout: 60_000 });

  await page.goto("/learn");
  await page.getByRole("radio", { name: /^Comparison/ }).check();
  await page.getByRole("button", { name: "Make comparison" }).click();
  await expect(page.getByText("Choose at least two documents to compare.")).toBeVisible();
  await page.getByRole("checkbox", { name: "one.pdf" }).check();
  await page.getByRole("checkbox", { name: "two.pdf" }).check();
  await page.getByRole("textbox", { name: "Topic" }).fill("the order");
  await page.getByRole("button", { name: "Make comparison" }).click();
  const main = page.getByRole("main");
  await expect(main.getByText("A stack is last in, first out.")).toBeVisible({ timeout: 60_000 });
  await expect(main.getByText("A queue is first in, first out.")).toBeVisible();
});
