"""Opens one PDF and prints what it found, as JSON.

This file runs as its own process (see pdf_check.py). It must not import other app code.
"""

import json
import sys


def limit_resources() -> None:
    """At most 1 GB of memory and 20 seconds of processor time for this process."""
    if sys.platform != "win32":  # Windows has no such limits; only the time limit applies.
        import resource

        gigabyte = 1024**3
        resource.setrlimit(resource.RLIMIT_AS, (gigabyte, gigabyte))
        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))


def main(path: str) -> None:
    limit_resources()

    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    try:
        document = pdfium.PdfDocument(path)
        page_count = len(document)
        document[0]  # A damaged file can open but have no usable first page.
        result: dict[str, object] = {"page_count": page_count}
    except pdfium.PdfiumError as exc:
        needs_password = getattr(exc, "err_code", None) == pdfium_c.FPDF_ERR_PASSWORD
        result = {"error": "password" if needs_password else "unreadable"}
    except IndexError:
        result = {"error": "unreadable"}
    print(json.dumps(result))


if __name__ == "__main__":
    main(sys.argv[1])
