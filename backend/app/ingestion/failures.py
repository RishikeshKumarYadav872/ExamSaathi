"""Why a document could not be processed, in words that help the student."""

FAILURE_MESSAGES = {
    "NO_TEXT_FOUND": (
        "We found no readable text. This looks like a scanned PDF, which contains pictures of"
        " pages. Try a PDF where you can select the text."
    ),
    "TOO_MUCH_TEXT": "This PDF contains too much text. Split it into smaller files.",
    "PDF_PASSWORD_PROTECTED": (
        "This PDF is protected with a password. Remove the password and upload it again."
    ),
    "PDF_UNREADABLE": "This PDF is damaged and cannot be read.",
    "PROCESSING_FAILED": "Something went wrong on our side. Please try again.",
}


class UnusableDocument(Exception):
    """The file itself is the problem, so trying again would not help."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
