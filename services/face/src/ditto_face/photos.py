"""The photos in the person's exports, and which of them are profile photos.

Works on the folders the platforms hand out:

- Instagram keeps every photo in `media/other/` and says which ones were profile
  pictures in `your_instagram_activity/media/profile_photos.json`.
- Elsewhere (Facebook's "Profile pictures" album, older exports), a photo with
  "profile" in one of its folder names counts as a profile photo.
"""

import json
from pathlib import Path

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}

# Folders that hold things which are not photos of anyone (stickers, emoji, ad images).
# Photos sent in direct messages are mostly of other people, or memes: never the portrait.
SKIPPED_FOLDERS = {"stickers", "emoji", "ads_information", "thumbnails", "messages"}

INSTAGRAM_PROFILE_PHOTOS = "profile_photos.json"


def instagram_profile_photos(raw: Path) -> set[Path]:
    """The photos Instagram's export lists as profile pictures, as resolved paths."""
    found: set[Path] = set()
    for listing in raw.rglob(INSTAGRAM_PROFILE_PHOTOS):
        # <export>/your_instagram_activity/media/profile_photos.json; uris are relative to <export>.
        export = listing.parent.parent.parent
        try:
            data = json.loads(listing.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = data.get("ig_profile_picture", []) if isinstance(data, dict) else []
        for entry in entries:
            uri = entry.get("uri") if isinstance(entry, dict) else None
            if isinstance(uri, str) and uri:
                found.add((export / uri).resolve())
    return found


def in_profile_folder(path: Path, root: Path) -> bool:
    folders = [part.lower() for part in path.relative_to(root).parts[:-1]]
    return any("profile" in folder for folder in folders)


def find_photos(raw: Path) -> list[tuple[Path, bool]]:
    """Every photo under raw, sorted, each with whether it is a profile photo."""
    listed = instagram_profile_photos(raw)
    found = []
    for path in sorted(raw.rglob("*")):
        if path.suffix.lower() not in PHOTO_SUFFIXES or not path.is_file():
            continue
        parts = {part.lower() for part in path.relative_to(raw).parts[:-1]}
        if parts & SKIPPED_FOLDERS:
            continue
        profile = path.resolve() in listed or in_profile_folder(path, raw)
        found.append((path, profile))
    return found
