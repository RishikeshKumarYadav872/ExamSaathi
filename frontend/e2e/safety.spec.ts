import {
  ask,
  enterAs,
  expect,
  lastTurn,
  logIn,
  NOTES,
  PASSWORD,
  pdfOf,
  row,
  test,
  upload,
} from "./app";

test("nobody can open the documents, chats or study material of somebody else", async ({
  page,
  openBrowser,
}) => {
  await upload(page, "private.pdf", NOTES);
  const document = await row(page, "private.pdf")
    .getByRole("link", { name: "private.pdf" })
    .getAttribute("href");
  await page.goto("/chat");
  await ask(page, "What is atomic?");
  await expect(page).toHaveURL(/\/chat\?id=/);
  const chat = page.url();
  await page.goto("/learn");
  await page.getByRole("button", { name: "Make summary" }).click();
  await expect(page).toHaveURL(/\/learn\/.+/);
  const material = page.url();

  const other = await openBrowser();
  await enterAs(other, "Ravi Shah");
  for (const [address, message] of [
    [document!, "This document does not exist."],
    [chat, "This chat does not exist."],
    [material, "This study material does not exist."],
  ]) {
    await other.goto(address);
    await expect(other.getByRole("alert").getByText(message)).toBeVisible();
    await expect(other.getByText("private.pdf")).toHaveCount(0);
    await expect(other.getByText(NOTES[1])).toHaveCount(0);
  }
});

test("the next student on a shared computer sees nothing of the one before", async ({
  page,
  openBrowser,
}) => {
  await upload(page, "private.pdf", NOTES);
  await page.goto("/chat");
  await ask(page, "What is atomic?");
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();

  const ravi = await enterAs(await openBrowser(), "Ravi Shah");
  await page.getByRole("link", { name: "Log in" }).click();
  await logIn(page, ravi.email);
  await expect(page.getByRole("heading", { name: "Hello, Ravi Shah" })).toBeVisible();
  await expect(page.getByText("No documents yet.")).toBeVisible();
  await expect(page.getByText("Your chats will appear here.")).toBeVisible();
  await expect(page.getByText("private.pdf")).toHaveCount(0);
});

test("a harmful PDF, file name and question are only text", async ({ page }) => {
  const attack = "<img src=x onerror=alert(1)>";
  const name = `${attack}.pdf`;
  await upload(page, name, [`An index is fast. ${attack}`]);
  await page.goto("/chat");
  await ask(page, `What is an index? ${attack}`);
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();
  await expect(lastTurn(page)).toContainText(`An index is fast. ${attack}`);
  await lastTurn(page)
    .getByRole("button", { name: /^Source 1/ })
    .click();
  await expect(pdfOf(page, name).locator(".textLayer")).toContainText(attack);
  await page.goto("/history");
  await expect(row(page, `What is an index? ${attack}`)).toBeVisible();
  // The dialog of the attack would also fail this test: see watch() in app.ts.
  await expect(page.locator('img[src="x"]')).toHaveCount(0);
});

test("a new password ends the login on another computer", async ({
  page,
  student,
  openBrowser,
}) => {
  const other = await openBrowser();
  await other.goto("/login");
  await logIn(other, student.email);
  await expect(other.getByRole("heading", { name: "Hello, Asha Rao" })).toBeVisible();

  await page.goto("/settings");
  const save = page.getByRole("button", { name: "Change password" });
  await page.getByLabel("Current password").fill("not my password");
  await page.getByLabel("New password").fill("nine green ladders");
  await save.click();
  await expect(page.getByText("Your current password is not correct.")).toBeVisible();
  await page.getByLabel("Current password").fill(PASSWORD);
  await page.getByLabel("New password").fill("Password2026!");
  await save.click();
  await expect(page.getByText(/easy to guess/)).toBeVisible();
  await page.getByLabel("New password").fill("nine green ladders");
  await save.click();
  await expect(page.getByText("Password changed. Your other logins have ended.")).toBeVisible();

  await other.reload();
  await logIn(other, student.email);
  await expect(other.getByText("Email or password is incorrect.")).toBeVisible();
  await logIn(other, student.email, "nine green ladders");
  await expect(other.getByRole("heading", { name: "Hello, Asha Rao" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
});

test("a deleted account is gone for good", async ({ page, student }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/settings");
  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByRole("button", { name: "Keep my account" }).click();
  await page.getByRole("button", { name: "Delete my account" }).click();
  const confirm = page.getByLabel("Your password, to confirm");
  await confirm.fill("not my password");
  await page.getByRole("button", { name: "Delete everything" }).click();
  await expect(page.getByText("Your password is not correct.")).toBeVisible();
  await confirm.fill(PASSWORD);
  await page.getByRole("button", { name: "Delete everything" }).click();
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();

  await page.goto("/documents");
  await logIn(page, student.email);
  await expect(page.getByText("Email or password is incorrect.")).toBeVisible();
});

test("after a lost login, the student comes back to the same page", async ({ page, student }) => {
  await upload(page, "notes.pdf", NOTES);
  for (const [address, heading] of [
    ["/learn", "Learn"],
    ["/settings", "Settings"],
    ["/history", "Chat history"],
  ]) {
    await page.context().clearCookies();
    await page.goto(address);
    await logIn(page, student.email);
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`${address}$`));
  }
});

test("the evaluation page is only for admins", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Hello, Asha Rao" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Evaluation" })).toHaveCount(0);
  await page.goto("/evaluation");
  await expect(page.getByText(/only for the people who run ExamSaathi/)).toBeVisible();
});
