"""Builds small PDF files for tests, so we need no files of unknown origin."""

from collections.abc import Sequence
from itertools import pairwise


def make_pdf(
    pages: list[str],
    *,
    encrypted: bool = False,
    bookmarks: Sequence[tuple[int, str, int]] = (),
) -> bytes:
    """One page per text. A new line in the text is a new line on the page. ASCII only.

    A bookmark is its level (0 is the highest), its title and its page.
    """
    count = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for index, page_text in enumerate(pages):
        escaped = page_text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        lines = " T* ".join(f"({line}) Tj" for line in escaped.split("\n"))
        stream = f"BT /F1 12 Tf 14 TL 72 720 Td {lines} ET"
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * index} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    if bookmarks:
        objects[0] = f"<< /Type /Catalog /Pages 2 0 R /Outlines {len(objects) + 1} 0 R >>"
        objects += _outline(bookmarks, len(objects) + 1)
    trailer_extra = ""
    if encrypted:
        # The check values match no password, so every reader asks for one.
        objects.append(f"<< /Filter /Standard /V 1 /R 2 /P -4 /O <{'11' * 32}> /U <{'22' * 32}> >>")
        trailer_extra = f" /Encrypt {len(objects)} 0 R /ID [<{'33' * 16}> <{'33' * 16}>]"

    output = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    output += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    output += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R{trailer_extra} >>\n"
    output += f"startxref\n{xref}\n%%EOF\n"
    return output.encode("ascii")


def _outline(bookmarks: Sequence[tuple[int, str, int]], root: int) -> list[str]:
    """Bookmarks are a tree in a PDF, where each one also points to its neighbours."""
    entries: dict[int, list[str]] = {root: ["/Type /Outlines"]}
    children: dict[int, list[int]] = {root: []}
    parents = [root]  # The last bookmark of each level above.
    for number, (level, title, page) in enumerate(bookmarks, start=root + 1):
        parent = parents[level]
        parents[level + 1 :] = [number]
        children[parent].append(number)
        children[number] = []
        target = f"/Dest [{4 + 2 * (page - 1)} 0 R /Fit]" if page else ""
        entries[number] = [f"/Title ({title}) /Parent {parent} 0 R {target}"]
    for parent, numbers in children.items():
        if numbers:
            entries[parent].append(f"/First {numbers[0]} 0 R /Last {numbers[-1]} 0 R")
        for left, right in pairwise(numbers):
            entries[left].append(f"/Next {right} 0 R")
            entries[right].append(f"/Prev {left} 0 R")
    return [f"<< {' '.join(parts)} >>" for parts in entries.values()]
