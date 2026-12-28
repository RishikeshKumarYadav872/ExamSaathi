import pytest

from app.core.names import file_name_to_title, has_hidden_characters


@pytest.mark.parametrize(
    ("file_name", "title"),
    [
        ("DBMS notes.pdf", "DBMS notes.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\asha\\notes.pdf", "notes.pdf"),
        ("a\x00b\nc.pdf", "abc.pdf"),
        ("safe\u202efdp.exe", "safefdp.exe"),  # This character would reverse the text.
        ("क्\u200dष.pdf", "क्\u200dष.pdf"),  # Hindi needs this invisible one.
        ("", "Untitled"),
        ("folder/", "Untitled"),
        (" \u200b ", "Untitled"),
    ],
)
def test_file_name_becomes_a_safe_title(file_name: str, title: str) -> None:
    assert file_name_to_title(file_name, 200) == title


def test_long_names_are_cut() -> None:
    assert file_name_to_title("x" * 500, 200) == "x" * 200


def test_hidden_characters_are_found() -> None:
    assert has_hidden_characters("a\u202eb")
    assert not has_hidden_characters("नोट्स – Unit 1")
