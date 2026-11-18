"""Exports uploaded from the page, saved under raw/ where the connectors look for them.

Only what the project uses is ever written to disk. From an Instagram or Facebook
export that is the photos, the list of profile pictures, and the direct messages the
person took part in (as with a WhatsApp chat, a conversation reaches the twin only if
everyone in it has consented). Photos and videos sent in messages, message requests,
and the details of the account stay in the upload and are dropped with it.

Zip and rar files are opened defensively: no paths outside the target folder, no
links, and limits on how much may come out of them.
"""

import re
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import rarfile

KINDS = ("auto", "whatsapp", "email", "instagram", "facebook", "documents", "notes")

# raw/ folder for each kind; the first four are read by the ingest connectors.
FOLDERS = {
    "whatsapp": "whatsapp",
    "email": "email",
    "documents": "documents",
    "notes": "notes",
    "instagram": "instagram",
    "facebook": "facebook",
}

PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
TEXTS = {".txt", ".md"}
DOCUMENTS = {".docx", ".pdf", ".txt", ".md"}
ARCHIVES = {".zip", ".rar"}

MAX_UNPACKED = 4 * 1024**3  # bytes that may come out of one zip
MAX_ENTRIES = 50_000

# The start of a WhatsApp export line: "12/03/2026, 21:04 - " (Android) or "[12/03/2026, 21:04:10]".
_WHATSAPP_LINE = re.compile(r"^‎?\[?\d{1,2}[./-]\d{1,2}[./-]\d{2,4},?\s+\d{1,2}:\d{2}")


class UploadError(ValueError):
    pass


def safe_name(name: str) -> str:
    """The file name alone, without folders or characters that could escape them."""
    base = PurePosixPath(name.replace("\\", "/")).name
    base = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base).strip(" .")
    return base or "upload"


def looks_like_whatsapp(head: str) -> bool:
    lines = [line for line in head.splitlines() if line.strip()][:5]
    return sum(bool(_WHATSAPP_LINE.match(line)) for line in lines) >= 2


def _inside(folder: Path, relative: str) -> Path:
    """folder/relative, refusing anything that would land outside folder."""
    parts = [
        part for part in PurePosixPath(relative.replace("\\", "/")).parts if part not in ("", ".")
    ]
    if not parts or any(part == ".." for part in parts) or relative.startswith(("/", "\\")):
        raise UploadError("unsafe path")
    target = folder.joinpath(*[safe_name(part) for part in parts])
    if not target.resolve().is_relative_to(folder.resolve()):
        raise UploadError("unsafe path")
    return target


def zip_kind(names: list[str]) -> str:
    """What a zip export is, from the names inside it."""
    joined = "\n".join(names)
    if "your_instagram_activity/" in joined:
        return "instagram"
    if "your_facebook_activity/" in joined or "your_activity_across_facebook/" in joined:
        return "facebook"
    if any(name.lower().endswith(".mbox") for name in names):
        return "email"
    if any(PurePosixPath(name).name == "_chat.txt" or "WhatsApp" in name for name in names):
        return "whatsapp"
    return "documents"


def _keep(kind: str, name: str) -> bool:
    """Whether an entry of a zip of this kind is something the project uses."""
    path = PurePosixPath(name)
    suffix = path.suffix.lower()
    parts = {part.lower() for part in path.parts[:-1]}
    if kind in ("instagram", "facebook"):
        if "messages" in parts:
            # Only the text of conversations the person took part in: no media, no requests.
            folders = path.parts[:-1]
            in_thread = len(folders) >= 2 and folders[-2] in ("inbox", "e2ee_cutover")
            return in_thread and path.name.startswith("message_") and suffix == ".json"
        listing = "your_instagram_activity/media/" in name and suffix == ".json"
        return suffix in PHOTOS or listing
    if kind == "whatsapp":
        return suffix == ".txt"
    if kind == "email":
        return suffix == ".mbox"
    return suffix in DOCUMENTS


# The first bytes of archives that are not zip, though they are sometimes named .zip.
# A RAR is not among them: it is read as a RAR, whatever its name (WinRAR's "Add to
# archive" makes a RAR even when the name ends in .zip).
_NOT_ZIP = {b"7z\xbc\xaf": "this is a 7z, not a zip"}


def _not_a_zip(archive: Path) -> UploadError:
    with archive.open("rb") as file:
        head = file.read(6)
    for signature, reason in _NOT_ZIP.items():
        if head.startswith(signature):
            return UploadError(reason)
    return UploadError("not a valid zip")


def _is_link(entry: zipfile.ZipInfo | rarfile.RarInfo) -> bool:
    """A symbolic link, or in a rar any entry that points elsewhere instead of holding data."""
    if isinstance(entry, rarfile.RarInfo):
        return entry.is_symlink() or getattr(entry, "file_redir", None) is not None
    return (entry.external_attr >> 16) & 0o170000 == 0o120000


def unpack(archive: Path, kind: str, raw: Path) -> dict:
    """Unpack what is useful from a zip or a rar into raw/<folder>/<name of the archive>/."""
    if rarfile.is_rarfile(archive):
        try:
            # strict: a damaged rar is refused, not read as far as it goes.
            with rarfile.RarFile(archive, errors="strict") as bundle:
                if bundle.needs_password():
                    raise UploadError("the rar needs a password")
                return _unpack(bundle, archive, kind, raw)
        except rarfile.PasswordRequired as error:
            raise UploadError("the rar needs a password") from error
        except rarfile.RarCannotExec as error:
            raise UploadError("no tool to open rar files") from error
        except rarfile.Error as error:
            raise UploadError("the rar could not be read") from error
    if not zipfile.is_zipfile(archive):
        if archive.suffix.lower() == ".rar":
            raise UploadError("the rar could not be read")
        raise _not_a_zip(archive)
    with zipfile.ZipFile(archive) as bundle:
        return _unpack(bundle, archive, kind, raw)


def _unpack(bundle: zipfile.ZipFile | rarfile.RarFile, archive: Path, kind: str, raw: Path) -> dict:
    entries = [entry for entry in bundle.infolist() if not entry.is_dir()]
    if len(entries) > MAX_ENTRIES:
        raise UploadError("too many files in the zip")
    if kind == "auto":
        kind = zip_kind([entry.filename for entry in entries])
    wanted = [entry for entry in entries if _keep(kind, entry.filename)]
    if sum(entry.file_size for entry in wanted) > MAX_UNPACKED:
        raise UploadError("the zip unpacks to too much data")
    if isinstance(bundle, rarfile.RarFile) and any(
        entry.compress_type != rarfile.RAR_M0 for entry in wanted
    ):
        rarfile.tool_setup()  # compressed entries need an unrar tool: fail before writing
    target = raw / FOLDERS[kind] / safe_name(archive.stem)
    written = 0
    for entry in wanted:
        if _is_link(entry):
            continue
        destination = _inside(target, entry.filename)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with bundle.open(entry) as source, destination.open("wb") as out:
            shutil.copyfileobj(source, out)
        written += 1
    return {"kind": kind, "files": written, "dropped": len(entries) - len(wanted)}


def place(upload: Path, name: str, kind: str, raw: Path) -> dict:
    """Move one uploaded file to where its connector reads it. Returns what was done."""
    if kind not in KINDS:
        raise UploadError("unknown kind")
    suffix = Path(name).suffix.lower()
    if suffix in ARCHIVES:
        return unpack(upload, kind, raw)
    if kind == "auto":
        if suffix == ".mbox":
            kind = "email"
        elif suffix in TEXTS:
            head = upload.read_text(encoding="utf-8", errors="replace")[:2000]
            kind = "whatsapp" if looks_like_whatsapp(head) else "documents"
        elif suffix in DOCUMENTS:
            kind = "documents"
        else:
            raise UploadError("unknown file type")
    allowed = {
        "whatsapp": TEXTS,
        "email": {".mbox"},
        "documents": DOCUMENTS,
        "notes": DOCUMENTS,
    }.get(kind)
    if allowed is None or suffix not in allowed:
        raise UploadError("this file does not fit that kind")
    destination = _inside(raw / FOLDERS[kind], safe_name(name))
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(upload), destination)
    return {"kind": kind, "files": 1, "dropped": 0}


def listing(raw: Path) -> list[dict]:
    """What was uploaded, one row per upload: a file, or the folder a zip was unpacked into.
    Names, sizes and dates, for the person to see and delete on their own computer; never what
    is inside the files."""
    rows = []
    for kind, folder in FOLDERS.items():
        base = raw / folder
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            files = [entry] if entry.is_file() else [f for f in entry.rglob("*") if f.is_file()]
            if not files:
                continue
            stats = [f.stat() for f in files]
            rows.append(
                {
                    "kind": kind,
                    "name": entry.name,
                    "files": len(files),
                    "bytes": sum(stat.st_size for stat in stats),
                    "modified": datetime.fromtimestamp(
                        max(stat.st_mtime for stat in stats), UTC
                    ).isoformat(timespec="seconds"),
                }
            )
    rows.sort(key=lambda row: row["modified"], reverse=True)
    return rows


def remove(raw: Path, kind: str, name: str) -> None:
    """Delete one upload: a file, or the folder a zip was unpacked into. Only directly inside
    the folder of its kind, never anywhere else."""
    if kind not in FOLDERS:
        raise UploadError("unknown kind")
    if not name or name != safe_name(name) or name in (".", ".."):
        raise UploadError("unsafe path")
    base = (raw / FOLDERS[kind]).resolve()
    target = raw / FOLDERS[kind] / name
    if target.is_symlink():
        target.unlink()
        return
    if not target.exists() or target.resolve().parent != base:
        raise UploadError("no such upload")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()


MAX_NOTE_CHARS = 200_000


def save_note(raw: Path, title: str, text: str) -> dict:
    """Pasted text, kept as a note of the person's own, like a .txt they had uploaded."""
    text = text.strip()
    if not text:
        raise UploadError("empty note")
    if len(text) > MAX_NOTE_CHARS:
        raise UploadError("the note is too long")
    stem = safe_name(" ".join(title.split())[:60]) if title.strip() else "σημείωση"
    stem = stem.removesuffix(".txt") or "σημείωση"
    folder = raw / FOLDERS["notes"]
    folder.mkdir(parents=True, exist_ok=True)
    target = _inside(folder, f"{stem}.txt")
    number = 2
    while target.exists():
        target = _inside(folder, f"{stem}-{number}.txt")
        number += 1
    target.write_text(text + "\n", encoding="utf-8", newline="\n")
    return {"kind": "notes", "files": 1, "dropped": 0, "name": target.name}


def inventory(raw: Path) -> dict[str, int]:
    """How many files each source folder holds. Counts only, never names."""
    counts = {}
    for kind, folder in FOLDERS.items():
        path = raw / folder
        if path.is_dir():
            files = sum(1 for item in path.rglob("*") if item.is_file())
            if files:
                counts[kind] = files
    return counts
