"""Documents (.docx, .pdf, .txt, .md) and notes (.txt, .md) the subject wrote.

One file is one conversation of kind monologue, with a single message that holds
the whole text. The date comes from a `YYYY-MM-DD` prefix in the file name, then
from the document's own properties, then from the file's modification time.
"""

import re
import zipfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

from .base import RawConversation, RawMessage

DOCUMENT_SOURCE = "document"
NOTE_SOURCE = "note"

_TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}
_DOCUMENT_EXTENSIONS = _TEXT_EXTENSIONS | {".docx", ".pdf"}

_DATE_PREFIX = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ _-]+")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DCTERMS = "{http://purl.org/dc/terms/}"


def read_documents(folder: Path) -> Iterator[RawConversation]:
    return _read(folder, DOCUMENT_SOURCE, _DOCUMENT_EXTENSIONS)


def read_notes(folder: Path) -> Iterator[RawConversation]:
    return _read(folder, NOTE_SOURCE, _TEXT_EXTENSIONS)


def _read(folder: Path, source: str, extensions: set[str]) -> Iterator[RawConversation]:
    for path in sorted(folder.rglob("*")):
        extension = path.suffix.lower()
        if not path.is_file() or extension not in extensions:
            continue
        written = None
        if extension == ".docx":
            text, written = _docx(path)
        elif extension == ".pdf":
            text = _pdf(path)
        else:
            text = _plain(path)
        text = text.strip()
        if not text:
            continue

        title = path.stem
        dated = _DATE_PREFIX.match(title)
        if dated:
            try:
                written = datetime(*map(int, dated.groups()))
                title = title[dated.end() :]
            except ValueError:
                pass  # digits that are not a date: keep the name as it is
        written = written or datetime.fromtimestamp(path.stat().st_mtime).replace(microsecond=0)
        yield RawConversation(
            source=source,
            key=path.relative_to(folder).as_posix(),
            title=title,
            messages=[RawMessage(written, None, text)],
            monologue=True,
        )


def _plain(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1253"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _docx(path: Path) -> tuple[str, datetime | None]:
    """The paragraphs of a Word file, and when it was last modified."""
    with zipfile.ZipFile(path) as archive:
        body = ElementTree.fromstring(archive.read("word/document.xml"))
        paragraphs = []
        for paragraph in body.iter(f"{_W}p"):
            parts = []
            for node in paragraph.iter():
                if node.tag == f"{_W}t":
                    parts.append(node.text or "")
                elif node.tag in (f"{_W}tab", f"{_W}br"):
                    parts.append(" ")
            paragraphs.append("".join(parts))
        modified = None
        if "docProps/core.xml" in archive.namelist():
            core = ElementTree.fromstring(archive.read("docProps/core.xml"))
            node = core.find(f"{_DCTERMS}modified")
            if node is not None and node.text:
                try:
                    stamp = datetime.fromisoformat(node.text.replace("Z", "+00:00"))
                    modified = stamp.replace(tzinfo=None)
                except ValueError:
                    pass
    return "\n".join(paragraphs), modified


def _pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    return "\n".join(page.extract_text() or "" for page in reader.pages)
