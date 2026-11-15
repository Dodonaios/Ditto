"""The connectors, on invented exports in the shapes the real ones have."""

import importlib.util
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from ditto_ingest.connectors import files, mbox, whatsapp

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- WhatsApp -----------------------------------------------------------------


def test_whatsapp_android():
    text = (FIXTURES / "whatsapp" / "android_24h.txt").read_text(encoding="utf-8")
    chat = whatsapp.parse(text, "Λένα")

    assert [m.type for m in chat.messages] == ["system", "text", "text", "media", "voice", "text"]
    assert chat.messages[1].timestamp == datetime(2026, 3, 14, 21, 45)
    assert chat.messages[1].author == "Λένα Δοκιμή"
    assert chat.messages[2].content == "πρώτη γραμμή\nδεύτερη γραμμή"
    assert chat.messages[4].media_path == "PTT-20260314-WA0002.opus"
    assert chat.messages[5].content == "ok"  # the "edited" tag is dropped
    assert chat.participants == {"Λένα Δοκιμή", "Νίκος Τεστ"}
    assert not chat.is_group


def test_whatsapp_iphone():
    text = (FIXTURES / "whatsapp" / "iphone.txt").read_text(encoding="utf-8")
    chat = whatsapp.parse(text, "Λένα Δοκιμή")

    assert [m.type for m in chat.messages] == ["system", "text", "image", "image", "text"]
    assert chat.messages[1].timestamp == datetime(2026, 3, 14, 21, 45, 10)
    assert chat.messages[3].media_path == "00000012-PHOTO-2026-03-14-21-47-02.jpg"
    assert chat.participants == {"Λένα Δοκιμή", "Νίκος Τεστ"}


def test_whatsapp_month_first_with_am_pm():
    text = "3/14/26, 9:45 PM - A: one\n3/15/26, 12:05 AM - B: two\n"
    chat = whatsapp.parse(text, "x")

    assert [m.timestamp for m in chat.messages] == [
        datetime(2026, 3, 14, 21, 45),
        datetime(2026, 3, 15, 0, 5),
    ]


def test_whatsapp_greek_half_day_marks():
    text = "14/3/26, 9:45 μ.μ. - A: ένα\n15/3/26, 9:05 π.μ. - B: δύο\n"
    chat = whatsapp.parse(text, "x")

    assert [m.timestamp.hour for m in chat.messages] == [21, 9]


def test_whatsapp_deleted_messages_are_dropped():
    text = "14/03/2026, 21:45 - A: This message was deleted\n14/03/2026, 21:46 - A: ναι\n"

    assert [m.content for m in whatsapp.parse(text, "x").messages] == ["ναι"]


def test_whatsapp_recognises_group_chats():
    three = "\n".join(f"14/03/2026, 21:4{i} - {name}: γεια" for i, name in enumerate("ABC"))
    created = "14/03/2026, 21:40 - A created group “Παρέα”\n14/03/2026, 21:41 - A: γεια\n"
    iphone = "[14/03/2026, 21:40:00] Παρέα: \u200eA added B\n[14/03/2026, 21:41:00] A: γεια\n"

    assert whatsapp.parse(three, "Παρέα").is_group
    assert whatsapp.parse(created, "Παρέα").is_group
    chat = whatsapp.parse(iphone, "Παρέα")
    assert chat.is_group
    assert chat.participants == {"A"}  # the group's name is not a person


def test_whatsapp_reads_title_from_file_or_folder(tmp_path):
    android = tmp_path / "WhatsApp Chat with Λένα.txt"
    iphone = tmp_path / "WhatsApp Chat - Νίκος" / "_chat.txt"
    iphone.parent.mkdir()
    android.write_text("14/03/2026, 21:45 - Λένα: γεια\n", encoding="utf-8")
    iphone.write_text("[14/03/2026, 21:45:10] Νίκος: γεια\n", encoding="utf-8")

    assert sorted(chat.title for chat in whatsapp.read(tmp_path)) == ["Λένα", "Νίκος"]


# --- Email --------------------------------------------------------------------


def write_mbox(path: Path, mails: list[dict]) -> None:
    chunks = []
    for number, fields in enumerate(mails):
        mail = EmailMessage()
        body = fields.pop("body")
        html = fields.pop("html", False)
        for name, value in fields.items():
            mail[name] = value
        mail.set_content(body, subtype="html" if html else "plain", cte="base64")
        chunks.append(f"From {number}@xxx Mon Mar 02 10:00:00 +0000 2026\n".encode())
        chunks.append(mail.as_bytes() + b"\n")
    path.write_bytes(b"".join(chunks))


def test_mbox_threads_and_strips_quotes(tmp_path):
    write_mbox(
        tmp_path / "mail.mbox",
        [
            {
                "From": "Λένα <lena@example.com>",
                "To": "Nikos <NIKOS@example.com>",
                "Cc": "third@example.com",
                "Subject": "Σχέδιο",
                "Date": "Mon, 02 Mar 2026 10:00:00 +0200",
                "Message-ID": "<1@example.com>",
                "body": "Πρώτο μήνυμα.\n",
            },
            {
                "From": "nikos@example.com",
                "To": "lena@example.com",
                "Subject": "Re: Σχέδιο",
                "Date": "Mon, 02 Mar 2026 11:00:00 +0200",
                "Message-ID": "<2@example.com>",
                "References": "<1@example.com>",
                "body": "Συμφωνώ.\n\nΣτις Δευ 2 Μαρ 2026 ο χρήστης Λένα έγραψε:\n> Πρώτο μήνυμα.\n",
            },
            {
                "From": "lena@example.com",
                "To": "nikos@example.com",
                "Subject": "ΑΠ: Re: Σχέδιο",
                "Date": "Mon, 02 Mar 2026 12:00:00 +0200",
                "Message-ID": "<3@example.com>",
                "References": "<1@example.com> <2@example.com>",
                "body": "<p>Ωραία &amp; καλά</p>",
                "html": True,
            },
            {
                "From": "ads@example.com",
                "To": "lena@example.com",
                "Subject": "Προσφορά",
                "Date": "Mon, 02 Mar 2026 13:00:00 +0200",
                "Message-ID": "<4@example.com>",
                "X-Gmail-Labels": "Spam,Category Promotions",
                "body": "Αγόρασε.\n",
            },
        ],
    )

    threads = list(mbox.read(tmp_path))

    assert len(threads) == 1  # one thread; the spam mail is skipped
    thread = threads[0]
    assert thread.title == "Σχέδιο"
    assert thread.participants == {"lena@example.com", "nikos@example.com", "third@example.com"}
    assert [m.author for m in thread.messages] == [
        "lena@example.com",
        "nikos@example.com",
        "lena@example.com",
    ]
    assert [m.content for m in thread.messages] == ["Πρώτο μήνυμα.", "Συμφωνώ.", "Ωραία & καλά"]


# --- Documents and notes ------------------------------------------------------


def minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 18 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return out


def test_documents_read_docx_pdf_and_text(tmp_path):
    builder = load_script("build_demo")
    (tmp_path / "report.docx").write_bytes(
        builder.docx_bytes(["Τίτλος", "Δεύτερη παράγραφος."], "2026-05-02T18:30:00Z")
    )
    (tmp_path / "paper.pdf").write_bytes(minimal_pdf("Hello Ditto"))
    (tmp_path / "2026-03-01 Σχέδιο.txt").write_text("Απλό κείμενο.", encoding="utf-8")
    (tmp_path / "photo.jpg").write_bytes(b"not text")
    (tmp_path / "empty.md").write_text("  \n", encoding="utf-8")

    found = {doc.key: doc for doc in files.read_documents(tmp_path)}

    assert set(found) == {"report.docx", "paper.pdf", "2026-03-01 Σχέδιο.txt"}
    assert found["report.docx"].messages[0].content == "Τίτλος\nΔεύτερη παράγραφος."
    assert found["report.docx"].messages[0].timestamp == datetime(2026, 5, 2, 18, 30)
    assert "Hello Ditto" in found["paper.pdf"].messages[0].content
    dated = found["2026-03-01 Σχέδιο.txt"]
    assert dated.title == "Σχέδιο"
    assert dated.messages[0].timestamp == datetime(2026, 3, 1)
    assert all(doc.monologue for doc in found.values())


def test_notes_ignore_other_file_types(tmp_path):
    (tmp_path / "idea.md").write_text("# Ιδέα", encoding="utf-8")
    (tmp_path / "scan.pdf").write_bytes(minimal_pdf("x"))

    assert [note.key for note in files.read_notes(tmp_path)] == ["idea.md"]
