import { ask, expect, expectMarked, lastTurn, NOTES, pdfOf, test, upload } from "./app";

const NOT_FOUND = "Answer not found in your uploaded documents.";
const WEB = { name: "Answer from the web" };

test("Documents only: a missing answer is called missing, and the web is never offered", async ({
  page,
}) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await expect(page.getByLabel("Documents only")).toBeChecked();
  await ask(page, "When did the dinosaurs die out?");
  const turn = lastTurn(page);
  await expect(
    turn.getByText(`${NOT_FOUND} Try uploading a relevant document or enabling Web Search mode.`, {
      exact: true,
    }),
  ).toBeVisible();
  await expect(turn.getByRole("list", { name: "Sources" })).toHaveCount(0);
  await expect(page.getByLabel("Your question")).toBeEnabled();
  await expect(page.getByRole("button", { name: "Search the web" })).toHaveCount(0);
  await expect(page.getByRole("region", WEB)).toHaveCount(0);
});

test("the web is searched only after permission, and its answer stays apart", async ({ page }) => {
  const searches: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/web-search")) searches.push(request.url());
  });
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await page.getByLabel("Documents, then web").check();
  await ask(page, "When did the dinosaurs die out?");
  const first = lastTurn(page);
  await expect(first.getByText(NOT_FOUND, { exact: true })).toBeVisible();
  await expect(first.getByText("Search the web for this question?")).toBeVisible();
  await first.getByRole("button", { name: "No", exact: true }).click();
  await expect(first.getByRole("button", { name: "Search the web" })).toHaveCount(0);
  expect(searches).toEqual([]);

  await ask(page, "Did the dinosaurs live in Asia?");
  await expect(page.getByRole("article")).toHaveCount(2);
  await lastTurn(page).getByRole("button", { name: "Search the web" }).click();
  const web = lastTurn(page).getByRole("region", WEB);
  await expect(web.getByText("Web-Sourced")).toBeVisible();
  await expect(web.getByText("Not from your documents")).toBeVisible();
  await expect(web.getByText("Searched for: Did the dinosaurs live in Asia?")).toBeVisible();
  const link = web.getByRole("link", { name: "The French Revolution" });
  await expect(link).toHaveAttribute("href", "https://history.example/revolution");
  await expect(link).toHaveAttribute("rel", /noopener/);
  await expect(web.getByText("history.example", { exact: true })).toBeVisible();
  // The answer from the documents does not change, and has no source from the web.
  await expect(lastTurn(page).getByText(NOT_FOUND, { exact: true })).toBeVisible();
  await expect(lastTurn(page).getByRole("list", { name: "Sources", exact: true })).toHaveCount(0);
  expect(searches).toHaveLength(1);

  await page.reload();
  await expect(page.getByRole("region", WEB)).toHaveCount(1);
  await expect(page.getByRole("region", WEB).getByText("Web-Sourced")).toBeVisible();
});

test("the setting can give the permission, but not for Documents only", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/settings");
  const setting = page.getByLabel("Search the web without asking me each time");
  await setting.click(); // Not check(): the box changes only after the server has saved it.
  await expect(page.getByText("Saved.")).toBeVisible();
  await expect(setting).toBeChecked();
  await page.goto("/chat");
  await ask(page, "When did the dinosaurs die out?");
  await expect(lastTurn(page).getByText(NOT_FOUND)).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeEnabled();
  await expect(page.getByRole("region", WEB)).toHaveCount(0);

  await page.getByLabel("Documents, then web").check();
  await ask(page, "Did the dinosaurs live in Asia?");
  await expect(page.getByRole("article")).toHaveCount(2);
  await expect(lastTurn(page).getByRole("region", WEB)).toBeVisible();
  await expect(page.getByRole("region", WEB)).toHaveCount(1);
});

test("documents that disagree are both shown", async ({ page }) => {
  await upload(page, "old rules.pdf", ["The exam lasts two hours."]);
  await upload(page, "new rules.pdf", ["The exam lasts three hours."]);
  await page.goto("/chat");
  await ask(page, "How long does the exam last, and do my notes disagree?");
  const turn = lastTurn(page);
  await expect(turn.getByText("Your documents disagree")).toBeVisible();
  await expect(turn.getByText("Your documents do not agree about this.")).toBeVisible();
  const sources = turn.getByRole("list", { name: "Sources" });
  await expect(sources.getByRole("listitem")).toHaveCount(2);
  for (const [name, words] of [
    ["old rules.pdf", "The exam lasts two hours."],
    ["new rules.pdf", "The exam lasts three hours."],
  ]) {
    await sources.getByRole("button", { name: `${name}, page 1` }).click();
    await expectMarked(pdfOf(page, name), words);
  }
});

test("a half answer says which half is missing", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await ask(page, "What is atomic and also when did the dinosaurs die out?");
  const turn = lastTurn(page);
  await expect(turn.getByText("Partly found in your documents")).toBeVisible();
  await expect(
    turn.getByText("Not found in your documents: when did the dinosaurs die out?"),
  ).toBeVisible();
  await expect(turn.getByRole("button", { name: /^Source 1/ })).toBeEnabled();
});

test("only the chosen document is searched", async ({ page }) => {
  await upload(page, "databases.pdf", NOTES);
  await upload(page, "cooking.pdf", ["Rice needs twice as much water."]);
  await page.goto("/chat");
  await page.getByRole("button", { name: "Search in: All documents" }).click();
  await page.getByRole("checkbox", { name: "cooking.pdf" }).check();
  await page.keyboard.press("Escape");
  await ask(page, "What is atomic?");
  await expect(lastTurn(page).getByRole("list", { name: "Sources" })).toContainText("cooking.pdf");
  await expect(lastTurn(page)).not.toContainText("databases.pdf");
});

test("Stop ends the work, and the question is not lost", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await ask(page, "Explain atomic slowly");
  await expect(page.getByText("Reading your question…")).toBeVisible();
  await expect(page.getByText("Reading notes.pdf…")).toBeVisible();
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("Stopped. No answer was saved.")).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("Explain atomic slowly");
  await page.waitForTimeout(7000); // Longer than the rest of the answer would take.
  await page.goto("/history");
  await expect(page.getByText("No chats yet.")).toBeVisible();
});
