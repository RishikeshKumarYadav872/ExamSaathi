import {
  ask,
  choose,
  expect,
  lastTurn,
  logIn,
  newEmail,
  NOTES,
  PASSWORD,
  row,
  test,
  upload,
} from "./app";
import { makePdf } from "./pdf";

test("a wrong login and a bad new account say what is wrong", async ({ page, student }) => {
  await page.context().clearCookies();
  await page.goto("/login");
  await logIn(page, student.email, "wrong password");
  await expect(page.getByText("Email or password is incorrect.")).toBeVisible();
  await logIn(page, newEmail(), "wrong password"); // Must not tell that this one is unknown.
  await expect(page.getByText("Email or password is incorrect.")).toBeVisible();

  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Name").fill("Asha Rao");
  await page.getByLabel("Email").fill(student.email);
  await page.getByLabel("Password").fill(PASSWORD);
  const create = page.getByRole("button", { name: "Create account" });
  await create.click();
  await expect(page.getByText("An account with this email already exists.")).toBeVisible();
  await page.getByLabel("Email").fill(newEmail());
  await page.getByLabel("Password").fill("Password2026!");
  await create.click();
  await expect(page.getByText(/easy to guess/)).toBeVisible();
});

test("files that cannot be used are explained, and good ones still work", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await choose(page, "essay.pdf", Buffer.from("This is not a PDF."));
  await expect(page.getByRole("alert").getByText(/^essay\.pdf: .*PDF/)).toBeVisible();
  await choose(page, "copy.pdf", makePdf(NOTES));
  await expect(
    page.getByText("copy.pdf: You already uploaded this file as “notes.pdf”."),
  ).toBeVisible();

  await page.getByLabel("PDF files").setInputFiles([
    { name: "big.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(25 * 1024 * 1024 + 1) },
    { name: "scan.pdf", mimeType: "application/pdf", buffer: makePdf([""]) },
  ]);
  await expect(page.getByText("big.pdf: The largest allowed file is 25 MB.")).toBeVisible();
  const scan = row(page, "scan.pdf");
  await expect(scan.getByRole("status")).toHaveText("Failed", { timeout: 60_000 });
  await expect(scan.getByText(/This looks like a scanned PDF/)).toBeVisible();
  // It would fail again, so there is no button to try it.
  await expect(scan.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await expect(scan.getByRole("link", { name: "Ask about this" })).toHaveCount(0);
  await expect(page.getByRole("listitem").filter({ hasText: "essay.pdf" })).toHaveCount(0);
});

test("files that are added during an upload are not lost", async ({ page }) => {
  await page.goto("/documents");
  let finish = () => {};
  const finished = new Promise<void>((resolve) => (finish = resolve));
  await page.route("**/api/v1/documents/upload", async (route) => {
    await finished;
    await route.continue();
  });
  await choose(page, "first.pdf", makePdf(NOTES));
  await expect(page.getByRole("button", { name: "Uploading…" })).toBeDisabled();
  await choose(page, "copy.pdf", makePdf(NOTES));
  await choose(page, "second.pdf", makePdf(["A foreign key points to another table."]));
  finish();
  await expect(row(page, "second.pdf")).toBeVisible();
  await expect(row(page, "first.pdf")).toBeVisible();
  await expect(
    page.getByText("copy.pdf: You already uploaded this file as “first.pdf”."),
  ).toBeVisible();
});

test("without a document there is nothing to ask", async ({ page }) => {
  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "Add a PDF to begin" })).toBeVisible();
  await page.getByLabel("Your question").fill("What is atomic?");
  await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeDisabled();
});

test("too many questions in one minute", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  for (let number = 1; number <= 10; number++) {
    await ask(page, `What is atomic, number ${number}?`);
    await expect(page.getByRole("article")).toHaveCount(number);
  }
  await ask(page, "What is atomic, number 11?");
  await expect(page.getByText("Too many attempts. Please wait and try again.")).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("What is atomic, number 11?");
  await expect(lastTurn(page)).toContainText("number 10?");
});

test("the dark theme stays after a reload", async ({ page }) => {
  await page.goto("/settings");
  await page.getByRole("radio", { name: "Dark" }).check();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(page.getByRole("radio", { name: "Dark" })).toBeChecked();
});
