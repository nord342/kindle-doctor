"""Shared pytest fixtures and helpers.

These tests never touch a real Kindle, real Calibre, or the network. Every
filesystem interaction uses ``tmp_path`` and every subprocess call is mocked.
"""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def read_fixture(name: str) -> str:
    """Return the text contents of a file in tests/fixtures/."""
    return (FIXTURES_DIR / name).read_text()


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def fake_kindle_volume(tmp_path: Path) -> Path:
    """Create a realistic fake Kindle volume on disk and return its path."""
    root = tmp_path / "KINDLE"
    documents = root / "documents"
    system = root / "system"
    documents.mkdir(parents=True)
    system.mkdir(parents=True)

    (system / "version.txt").write_text("Kindle 5.16.2.1.1 (3823680002)\n")

    # A few ebook files + one non-ebook file.
    (documents / "Moby Dick.azw3").write_text("fake book")
    (documents / "War and Peace.mobi").write_text("fake book")
    (documents / "Manual.pdf").write_text("fake pdf")
    (documents / "cover.jpg").write_text("not a book")

    # Nested book to exercise recursive counting.
    nested = documents / "Collection"
    nested.mkdir()
    (nested / "Essay.txt").write_text("fake essay")

    (documents / "My Clippings.txt").write_text(
        "The Title (Author)\n- Your Highlight\n\nSome highlighted text\n=========="
    )

    vocab_dir = system / "vocabulary"
    vocab_dir.mkdir()
    (vocab_dir / "vocab.db").write_text("fake sqlite")

    return root
