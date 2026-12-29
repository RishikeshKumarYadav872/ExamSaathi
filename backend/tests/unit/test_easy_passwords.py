import pytest

from app.core.easy_passwords import is_easy


def _easy(password: str) -> bool:
    return is_easy(password, email="asha.rao92@example.com", full_name="Asha Rao")


@pytest.mark.parametrize(
    "password",
    [
        "password123",
        "Password2026!",
        "P@ssw0rd2026!",
        "p4ssw0rd!!!!",
        "!!qwertyuiop!!",
        "adminadmin1",
        "12345678901",
        "9876543210",
        "aaaaaaaaaa",
        "abababababab",
        "!!!!!!!!!!##$%&",
        "examsaathi2026",
        "Asha123456",
        "asharao2005",
        "RaoAsha!2005",
        "asha.rao92!!",
        "pass2468word",
    ],
)
def test_passwords_that_attackers_try_first(password: str) -> None:
    assert _easy(password)


@pytest.mark.parametrize(
    "password",
    [
        "correct-horse-battery",
        "long-enough-pw",
        "purple tiger 42 lamps",
        "my password is a green kettle",
        "Kx9#mQ2$vL",
        "banana-bandana",
        "मेरा नया पासवर्ड है",
    ],
)
def test_other_passwords_are_fine(password: str) -> None:
    assert not _easy(password)


def test_every_own_word_counts_alone_and_together() -> None:
    def easy(password: str) -> bool:
        return is_easy(password, email="tiger.lamp7@example.com", full_name="Asha Rao")

    assert easy("tigerlamp2005")
    assert easy("asharao2005")
    assert not easy("tigerasha2005")


def test_a_name_without_letters_does_not_block_everything() -> None:
    assert not is_easy("purple tiger 42 lamps", email="1@example.com", full_name="7")
