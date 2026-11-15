"""Show the SHAPE of real exports, never their content (PLAN.md 3.1).

A person runs this on their own raw folder and sends the output to whoever
writes the connectors, so the connectors can be checked against the real
formats without anyone else seeing the data:

    python scripts/inspect_export_structure.py <DATA_DIR>/<SUBJECT_ID>/raw

What it prints: file counts per type, the shape of WhatsApp date prefixes
(digits become 9, letters become a), how many lines and distinct authors a chat
has, the names of email headers, and counts. It prints no names, addresses,
titles or message text, with one exception that is marked below: placeholders
WhatsApp writes itself (such as "<Media omitted>"), and only when the same line
appears many times. READ THE OUTPUT BEFORE YOU SEND IT.
"""

import mailbox
import re
import sys
from collections import Counter
from pathlib import Path

PREFIX = re.compile(r"^(\W{0,3}\d{1,4}[./-]\d{1,2}[./-]\d{1,4}.{0,20}?(?:\]\s|\s-\s))(.*)$")
PLACEHOLDER_MIN_REPEATS = 5


def shape(text: str) -> str:
    out = []
    for char in text:
        if char.isdigit():
            out.append("9")
        elif char.isalpha():
            out.append("a")
        elif ord(char) > 0x2000 and not char.isprintable():
            out.append(f"<U+{ord(char):04X}>")
        else:
            out.append(char)
    return "".join(out)


def inspect_whatsapp(folder: Path) -> None:
    files = sorted(folder.rglob("*.txt"))
    print(f"whatsapp: {len(files)} .txt files")
    prefixes: Counter = Counter()
    placeholders: Counter = Counter()
    suffixes: Counter = Counter()
    name_shapes: Counter = Counter()
    for file in files:
        name_shapes[shape(file.stem if file.stem != "_chat" else f"{file.parent.name}/_chat")] += 1
        lines = continuation = system = 0
        authors = set()
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            lines += 1
            match = PREFIX.match(line)
            if not match:
                continuation += 1
                continue
            prefixes[shape(match[1])] += 1
            author, separator, text = match[2].partition(": ")
            if not separator:
                system += 1
                continue
            authors.add(author)
            text = text.strip("\u200e\u200f ")
            if re.fullmatch(r"<[^<>]{3,60}>", text) or re.fullmatch(r"\w+ omitted", text):
                placeholders[text] += 1
            attached = re.search(r"\.(\w{2,5}) (\([^()]{3,40}\))$", text)
            if attached:
                suffixes[f"*.{attached[1].lower()} {attached[2]}"] += 1
        print(
            f"  chat: lines={lines}, continuation={continuation}, system={system}, "
            f"authors={len(authors)}"
        )
    print("  file name shapes:")
    for item, count in name_shapes.most_common(10):
        print(f"    {count:6d}  {item}")
    print("  date prefix shapes:")
    for item, count in prefixes.most_common(10):
        print(f"    {count:6d}  {item!r}")
    print(f"  placeholders seen at least {PLACEHOLDER_MIN_REPEATS} times (check before sending):")
    for item, count in (placeholders + suffixes).most_common(30):
        if count >= PLACEHOLDER_MIN_REPEATS:
            print(f"    {count:6d}  {item}")


def inspect_email(folder: Path) -> None:
    files = sorted(folder.rglob("*.mbox"))
    print(f"email: {len(files)} .mbox files")
    headers: Counter = Counter()
    content_types: Counter = Counter()
    total = 0
    for file in files:
        box = mailbox.mbox(file, create=False)
        try:
            for mail in box:
                total += 1
                headers.update({key.lower() for key in mail.keys()})
                for part in mail.walk():
                    content_types[part.get_content_type()] += 1
        finally:
            box.close()
    print(f"  messages: {total}")
    print("  headers (how many messages have each):")
    for item, count in headers.most_common(40):
        print(f"    {count:6d}  {item}")
    print("  content types:")
    for item, count in content_types.most_common(15):
        print(f"    {count:6d}  {item}")


def inspect_files(folder: Path, label: str) -> None:
    extensions = Counter(p.suffix.lower() or "(none)" for p in folder.rglob("*") if p.is_file())
    dated = sum(
        bool(re.match(r"\d{4}-\d{2}-\d{2}", p.name)) for p in folder.rglob("*") if p.is_file()
    )
    print(f"{label}: {sum(extensions.values())} files, {dated} with a date in the name")
    for item, count in extensions.most_common(15):
        print(f"    {count:6d}  {item}")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    raw = Path(argv[1])
    if not raw.is_dir():
        print(f"Not a folder: {raw}")
        return 2
    known = ("whatsapp", "email", "documents", "notes")
    found = [name for name in known if (raw / name).is_dir()]
    others = sum(1 for p in raw.iterdir() if p.name not in known)
    print(f"Folders the connectors read: {', '.join(found) or 'none'}. Other entries: {others}.")
    if (raw / "whatsapp").is_dir():
        inspect_whatsapp(raw / "whatsapp")
    if (raw / "email").is_dir():
        inspect_email(raw / "email")
    for name in ("documents", "notes"):
        if (raw / name).is_dir():
            inspect_files(raw / name, name)
    print("\nRead this output before you send it: it must contain no names and no message text.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
