/** Builds a small PDF with one line of text on each page. An empty line looks like a scan. */
export function makePdf(pages: string[]): Buffer {
  const kids = pages.map((_, index) => `${4 + 2 * index} 0 R`).join(" ");
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    `<< /Type /Pages /Kids [${kids}] /Count ${pages.length} >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  pages.forEach((line, index) => {
    const text = line.replace(/[\\()]/g, "\\$&");
    const drawing = `BT /F1 12 Tf 72 720 Td (${text}) Tj ET`;
    objects.push(
      "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]" +
        ` /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + 2 * index} 0 R >>`,
      `<< /Length ${drawing.length} >>\nstream\n${drawing}\nendstream`,
    );
  });

  let file = "%PDF-1.4\n";
  const table = objects.map((body, index) => {
    const start = String(file.length).padStart(10, "0");
    file += `${index + 1} 0 obj\n${body}\nendobj\n`;
    return `${start} 00000 n \n`;
  });
  const end = file.length;
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${table.join("")}`;
  file += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${end}\n%%EOF\n`;
  return Buffer.from(file, "latin1");
}
