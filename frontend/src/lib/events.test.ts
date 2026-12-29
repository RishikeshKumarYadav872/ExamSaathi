import { expect, test } from "vitest";

import { readEvents } from "./events";

async function read(chunks: Uint8Array[]) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
  const events = [];
  for await (const event of readEvents(body)) events.push(event);
  return events;
}

const TEXT =
  'event: status\ndata: {"stage": "writing"}\n\nevent: done\ndata: {"text":"हिन्दी\\n"}\n\n';
const EVENTS = [
  { name: "status", data: '{"stage": "writing"}' },
  { name: "done", data: '{"text":"हिन्दी\\n"}' },
];

test("events can arrive in one piece or byte by byte", async () => {
  const bytes = new TextEncoder().encode(TEXT);
  expect(await read([bytes])).toEqual(EVENTS);
  expect(await read(Array.from(bytes, (byte) => new Uint8Array([byte])))).toEqual(EVENTS);
});

test("half an event is not an event", async () => {
  expect(await read([new TextEncoder().encode(TEXT.slice(0, -1))])).toEqual(EVENTS.slice(0, 1));
});
