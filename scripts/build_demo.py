"""Render the synthetic persona's sources into export-shaped files.

    python scripts/build_demo.py

Reads demo/source/ (compact, easy to edit) and writes demo/persona/raw/ in the
formats the real exports have: WhatsApp .txt (Android and iPhone), a Gmail-style
.mbox and .docx documents. Everything in demo/ is invented. The output is
committed, so a clean clone needs no build step; a test checks it is up to date.
"""

import argparse
import io
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "demo" / "source"
DEFAULT_OUT = REPO / "demo" / "persona" / "raw"

ENCRYPTION_NOTICE = (
    "Messages and calls are end-to-end encrypted. "
    "Only people in this chat can read, listen to, or share them. Learn more."
)


# --- WhatsApp -----------------------------------------------------------------


def render_chat(text: str) -> tuple[str, str, str]:
    """(title, format, rendered export) for one .chat source."""
    head, _, body = text.partition("\n---\n")
    meta: dict[str, str] = {}
    names: dict[str, str] = {}
    for line in head.splitlines():
        if ":" in line and "=" not in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
        elif "=" in line:
            key, _, value = line.partition("=")
            names[key.strip()] = value.strip()
    title, fmt = meta["title"], meta["format"]
    ios = fmt == "ios"

    out: list[str] = []
    now: datetime | None = None
    previous_author = None
    media_count = 0

    def stamp(moment: datetime) -> str:
        if ios:
            return f"[{moment:%d/%m/%Y, %H:%M:%S}] "
        return f"{moment:%d/%m/%Y, %H:%M} - "

    for index, line in enumerate(body.splitlines()):
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            now = datetime.strptime(line[1:].strip(), "%Y-%m-%d %H:%M")
            previous_author = None
            if not out:
                notice = f"{title}: \u200e{ENCRYPTION_NOTICE}" if ios else ENCRYPTION_NOTICE
                out.append(stamp(now) + notice)
            continue
        code, _, message = line.partition(": ")
        author = names[code]
        if author == previous_author:
            gap = 15 + (len(message) * 7 + index * 13) % 75
        else:
            gap = 40 + (len(message) * 11 + index * 29) % 200
        now += timedelta(seconds=gap)
        previous_author = author

        if message in ("<media>", "<photo>", "<voice>"):
            media_count += 1
            if message == "<media>":
                message = "\u200eimage omitted" if ios else "<Media omitted>"
            else:
                kind, ext = ("PTT", "opus") if message == "<voice>" else ("IMG", "jpg")
                if ios:
                    label = "AUDIO" if kind == "PTT" else "PHOTO"
                    name = f"{media_count:08d}-{label}-{now:%Y-%m-%d-%H-%M-%S}.{ext}"
                    message = f"\u200e<attached: {name}>"
                else:
                    name = f"{kind}-{now:%Y%m%d}-WA{media_count:04d}.{ext}"
                    message = f"{name} (file attached)"
        out.append(stamp(now) + f"{author}: " + message.replace("\\n", "\n"))

    return title, fmt, "\n".join(out) + "\n"


def build_whatsapp(out: Path) -> None:
    for source in sorted((SOURCE / "whatsapp").glob("*.chat")):
        title, fmt, rendered = render_chat(source.read_text(encoding="utf-8"))
        if fmt == "ios":
            target = out / "whatsapp" / f"WhatsApp Chat - {title}" / "_chat.txt"
        else:
            target = out / "whatsapp" / f"WhatsApp Chat with {title}.txt"
        write(target, rendered.encode("utf-8"))


# --- Email --------------------------------------------------------------------


def build_email(out: Path) -> None:
    blocks = (SOURCE / "email" / "emails.txt").read_text(encoding="utf-8").split("\n=====\n")
    threads: dict[str, list[str]] = {}
    chunks: list[bytes] = []
    for number, block in enumerate(blocks, start=1):
        head, _, body = block.strip("\n").partition("\n\n")
        fields = dict(line.split(": ", 1) for line in head.splitlines())
        sent = datetime.strptime(fields["Date"], "%Y-%m-%d %H:%M %z")

        message = EmailMessage()
        message["From"] = fields["From"]
        message["To"] = fields["To"]
        if "Cc" in fields:
            message["Cc"] = fields["Cc"]
        message["Subject"] = fields["Subject"]
        message["Date"] = format_datetime(sent)
        message_id = f"<{number:04d}.{fields['Thread']}@mail.example.com>"
        message["Message-ID"] = message_id
        earlier = threads.setdefault(fields["Thread"], [])
        if earlier:
            message["In-Reply-To"] = earlier[-1]
            message["References"] = " ".join(earlier)
        earlier.append(message_id)
        if "Labels" in fields:
            message["X-Gmail-Labels"] = fields["Labels"]
        message.set_content(body.strip("\n") + "\n", cte="base64")

        utc = sent.astimezone(UTC)
        separator = f"From {number:019d}@xxx {utc:%a %b %d %H:%M:%S +0000 %Y}\n"
        chunks.append(separator.encode("ascii") + message.as_bytes() + b"\n")
    write(out / "email" / "All mail Including Spam and Trash.mbox", b"".join(chunks))


# --- Documents ----------------------------------------------------------------

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-'
    'package.core-properties+xml"/>'
    "</Types>"
)
RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/'
    'relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    "</Relationships>"
)


def docx_bytes(paragraphs: list[str], modified: str) -> bytes:
    """A minimal .docx that Word opens: one run of text per paragraph."""
    body = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{escape(p)}</w:t></w:r></w:p>' for p in paragraphs
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
        'core-properties" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{modified}</dcterms:modified>'
        "</cp:coreProperties>"
    )
    parts = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": RELS,
        "word/document.xml": document,
        "docProps/core.xml": core,
    }
    buffer = io.BytesIO()
    # Stored, not compressed, and with a fixed "created on" system: compressed bytes and
    # that field differ between platforms, and the output must be identical everywhere.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name, content in parts.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, content.encode("utf-8"))
    return buffer.getvalue()


def build_documents(out: Path) -> None:
    for source in sorted((SOURCE / "documents").glob("*.docx.txt")):
        first, _, rest = source.read_text(encoding="utf-8").partition("\n")
        modified = first.removeprefix("modified:").strip()
        paragraphs = [p.strip() for p in rest.split("\n") if p.strip()]
        target = out / "documents" / source.name.removesuffix(".txt")
        write(target, docx_bytes(paragraphs, modified))


# ------------------------------------------------------------------------------


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def build(out: Path) -> None:
    build_whatsapp(out)
    build_email(out)
    build_documents(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    build(args.out)
    print(f"Demo persona written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
