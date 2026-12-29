"""Opens one PDF and prints what it found, as JSON.

This file runs as its own process (see pdf_reader.py). It must not import other app code.
"""

import json
import sys
from itertools import islice

# A normal 500-page book has about 1.5 million characters. A small harmful PDF can unpack
# to far more than that.
MAX_CHARACTERS = 5_000_000
CPU_SECONDS = {"count": 20, "outline": 20, "extract": 300}
# Enough for the chapters and sections of any book.
MAX_BOOKMARKS = 2000


def limit_resources(cpu_seconds: int) -> None:
    """At most 1 GB of memory, and a limit on processor time, for this process."""
    if sys.platform != "win32":  # Windows has no such limits; only the time limit applies.
        import resource

        gigabyte = 1024**3
        resource.setrlimit(resource.RLIMIT_AS, (gigabyte, gigabyte))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))


def read(command: str, path: str) -> dict[str, object]:
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    try:
        document = pdfium.PdfDocument(path)
        if command == "count":
            document[0]  # A damaged file can open but have no usable first page.
            return {"page_count": len(document)}
        if command == "outline":
            bookmarks = []
            for bookmark in islice(document.get_toc(max_depth=3), MAX_BOOKMARKS):
                target = bookmark.get_dest()
                index = target.get_index() if target else None
                if index is not None:
                    bookmarks.append([bookmark.level, bookmark.get_title()[:500], index + 1])
            return {"bookmarks": bookmarks}

        pages = []
        characters = 0
        for index in range(len(document)):
            try:
                # "Bounded" leaves out text that lies outside the visible page.
                page_text = document[index].get_textpage().get_text_bounded()
            except pdfium.PdfiumError:
                page_text = ""  # One damaged page must not cost the student the other 99.
            characters += len(page_text)
            if characters > MAX_CHARACTERS:
                return {"error": "too_much_text"}
            pages.append(page_text)
        return {"pages": pages}
    except pdfium.PdfiumError as exc:
        needs_password = getattr(exc, "err_code", None) == pdfium_c.FPDF_ERR_PASSWORD
        return {"error": "password" if needs_password else "unreadable"}
    except IndexError:
        return {"error": "unreadable"}


if __name__ == "__main__":
    limit_resources(CPU_SECONDS[sys.argv[1]])
    print(json.dumps(read(sys.argv[1], sys.argv[2])))
