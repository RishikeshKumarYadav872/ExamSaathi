import { ask, expect, expectMarked, lastTurn, NOTES, pdfOf, QUESTION, test, upload } from "./app";

test("the way from a PDF to the marked line works on a phone", async ({ page }) => {
  await upload(page, "notes.pdf", NOTES);
  const bar = page.getByRole("navigation", { name: "Main" });
  await bar.getByRole("link", { name: "New chat" }).tap();
  await ask(page, QUESTION);
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();
  await lastTurn(page)
    .getByRole("button", { name: /^Source 1/ })
    .tap();
  const pdf = pdfOf(page, "notes.pdf");
  await expectMarked(pdf, NOTES[1]);
  const box = await pdf.boundingBox();
  expect(box?.width).toBe(page.viewportSize()!.width); // It covers the chat.
  await pdf.getByRole("button", { name: "Close the PDF" }).tap();
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();

  // Nothing may be wider than the screen, or the whole page moves sideways. And only the content
  // scrolls: if the page does, too, the bar at the bottom moves away. A low screen shows it.
  await page.setViewportSize({ width: page.viewportSize()!.width, height: 500 });
  for (const name of ["Dashboard", "Documents", "Learn", "History", "Settings"]) {
    await bar.getByRole("link", { name, exact: true }).tap();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const extra = await page.evaluate(() => {
      const root = document.documentElement;
      return [root.scrollWidth - root.clientWidth, root.scrollHeight - root.clientHeight];
    });
    expect(extra, name).toEqual([0, 0]);
  }
  await page.getByRole("button", { name: "Log out" }).tap();
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();
});
