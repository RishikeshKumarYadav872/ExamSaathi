// Copies the files that PDF.js loads while it runs to public/pdfjs. This happens before every
// build, so they always have the same version as the library itself.
import { cpSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const from = dirname(fileURLToPath(import.meta.resolve("pdfjs-dist/package.json")));
const to = fileURLToPath(new URL("../public/pdfjs/", import.meta.url));

rmSync(to, { recursive: true, force: true });
mkdirSync(to, { recursive: true });
cpSync(join(from, "build/pdf.worker.min.mjs"), join(to, "pdf.worker.min.mjs"));
// Letters, fonts and picture formats that some PDFs use without containing them.
for (const folder of ["cmaps", "standard_fonts", "wasm", "iccs"]) {
  cpSync(join(from, folder), join(to, folder), { recursive: true });
}
