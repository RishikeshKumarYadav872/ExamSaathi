/** Stops one part of the system at a time, and looks at what a student sees. */
import { execFileSync } from "node:child_process";
import { join } from "node:path";

import type { APIRequestContext, Page } from "@playwright/test";

import { ask, choose, expect, lastTurn, NOTES, QUESTION, row, test, upload } from "./app";
import { makePdf } from "./pdf";

type Service = "api" | "db" | "redis" | "worker" | "fake-gemini" | "fake-tavily";
const ROOT = join(__dirname, "../..");
const BUSY = "The service is busy. Please try again soon.";
/** They have no page to ask whether they are ready, only a port that opens. */
const FAKES: Partial<Record<Service, number>> = { "fake-gemini": 9000, "fake-tavily": 9001 };
const stopped = new Set<Service>();

function compose(...command: string[]) {
  execFileSync("docker", ["compose", ...command], { cwd: ROOT, stdio: "pipe" });
}

/** "stop" lets a running request finish. "kill" is like pulling the plug. */
function stop(service: Service, how: "stop" | "kill" = "stop") {
  stopped.add(service);
  compose(how, service);
}

async function start(service: Service, request: APIRequestContext) {
  compose("start", service);
  stopped.delete(service);
  await expect(async () => {
    expect((await request.get("http://127.0.0.1:8000/ready")).ok()).toBe(true);
    if (service in FAKES) {
      const connect = `import socket; socket.create_connection(("${service}", ${FAKES[service]}), 2)`;
      compose("exec", "-T", "api", "python", "-c", connect);
    }
  }).toPass({ timeout: 90_000 });
}

test.setTimeout(180_000);

test.afterEach(async ({ request }) => {
  for (const service of [...stopped]) await start(service, request);
});

/** Everything works again, on the page that saw the problem and without a reload. */
async function expectAnswer(page: Page) {
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(lastTurn(page).getByText("Supported by your documents")).toBeVisible();
  await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);
}

test("Gemini is down: an error, never 'not found', and the question stays", async ({
  page,
  request,
}) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  stop("fake-gemini");
  await ask(page, QUESTION);
  await expect(
    page.getByText("The answer could not be written right now. Please try again in a minute."),
  ).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/not found/i)).toHaveCount(0);
  await expect(page.getByLabel("Your question")).toHaveValue(QUESTION);
  await start("fake-gemini", request);
  await expectAnswer(page);
});

test("Tavily is down: no web answer, and the student can try again", async ({ page, request }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await page.getByLabel("Documents, then web").check();
  await ask(page, "When did the dinosaurs die out?");
  const search = page.getByRole("button", { name: "Search the web" });
  await expect(search).toBeVisible();
  stop("fake-tavily");
  await search.click();
  await expect(
    page.getByText(
      "The web search did not work, so there is no web answer. Please try again later.",
    ),
  ).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("region", { name: "Answer from the web" })).toHaveCount(0);
  await start("fake-tavily", request);
  await search.click();
  await expect(page.getByText("Web-Sourced")).toBeVisible();
});

test("the worker is down: the PDF waits, and is read later by itself", async ({
  page,
  request,
}) => {
  await page.goto("/documents");
  stop("worker");
  await choose(page, "notes.pdf", makePdf(NOTES));
  await expect(row(page, "notes.pdf").getByRole("status")).toHaveText("Waiting");
  await start("worker", request);
  await expect(row(page, "notes.pdf").getByRole("status")).toHaveText("Ready", {
    timeout: 90_000,
  });
});

for (const [service, message] of [
  ["api", "The service is not available right now."],
  ["db", BUSY],
  ["redis", BUSY],
] as const) {
  test(`${service} is down: a clear message, and everything works again later`, async ({
    page,
    request,
    openBrowser,
  }) => {
    await upload(page, "notes.pdf", NOTES);
    await page.goto("/chat");
    await expect(page.getByLabel("Your question")).toBeVisible();
    stop(service);
    await ask(page, QUESTION);
    await expect(page.getByRole("alert").getByText(message).first()).toBeVisible({
      timeout: 60_000,
    });
    await expect(page.getByLabel("Your question")).toHaveValue(QUESTION);

    // Somebody who arrives now can still open the page.
    const visitor = await openBrowser();
    await visitor.goto("/login");
    await visitor.getByLabel("Email").fill("somebody@example.com");
    await visitor.getByLabel("Password").fill("some password");
    await visitor.getByRole("button", { name: "Log in" }).click();
    await expect(visitor.getByRole("alert").getByText(message)).toBeVisible({ timeout: 60_000 });

    await start(service, request);
    await expectAnswer(page);
  });
}

test("the API is down while a page opens: one click continues", async ({ page, request }) => {
  await upload(page, "notes.pdf", NOTES);
  stop("api");
  await page.goto("/documents");
  await expect(page.getByText("The service is not available right now.")).toBeVisible();
  await start("api", request);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(row(page, "notes.pdf")).toBeVisible();
});

test("the API breaks down while an answer is written", async ({ page, request }) => {
  await upload(page, "notes.pdf", NOTES);
  await page.goto("/chat");
  await ask(page, "Explain atomic slowly");
  await expect(
    page.getByText("Searching your documents…").or(page.getByText(/^Reading notes/)),
  ).toBeVisible();
  stop("api", "kill");
  await expect(
    page.getByText("The connection was lost before the answer was complete. Please try again."),
  ).toBeVisible({ timeout: 60_000 });
  await start("api", request);
  await expect(page.getByLabel("Your question")).toHaveValue("Explain atomic slowly");
  await expectAnswer(page);
});
