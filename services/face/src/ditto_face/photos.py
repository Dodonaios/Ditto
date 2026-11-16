"""The photos in the person's exports, and which of them are profile photos.

Works on the folders the platforms hand out, without needing to know each one:
an Instagram export keeps profile photos under `media/profile/` and posts under
`media/posts/`; Facebook puts them in a "Profile pictures" album. Any photo with
"profile" in one of its folder names counts as a profile photo.
"""

from pathlib import Path

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}

# Folders that hold things which are not photos of anyone (stickers, emoji, ad images).
SKIPPED_FOLDERS = {"stickers", "emoji", "ads_information", "thumbnails"}


def is_profile(path: Path, root: Path) -> bool:
    folders = [part.lower() for part in path.relative_to(root).parts[:-1]]
    return any("profile" in folder for folder in folders)


def find_photos(raw: Path) -> list[tuple[Path, bool]]:
    """Every photo under raw, sorted, each with whether it is a profile photo."""
    found = []
    for path in sorted(raw.rglob("*")):
        if path.suffix.lower() not in PHOTO_SUFFIXES or not path.is_file():
            continue
        parts = {part.lower() for part in path.relative_to(raw).parts[:-1]}
        if parts & SKIPPED_FOLDERS:
            continue
        found.append((path, is_profile(path, raw)))
    return found
