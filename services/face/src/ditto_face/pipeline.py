"""raw photos → the person's best portrait and its 3D points, in the face folder.

What is written: one square portrait of the person, a mask that tells them from the
background, the points of their face, and a report with counts. No other face, no list
of photos, no file names.

Besides the best one, up to CHOICES other portraits of the same person are kept in
face/choices/<n>/, each the same three files, so the person can choose another photo on
the page (ditto_builder): the chosen one is copied over the portrait, and the same
picture becomes the profile photo and the 3D face. A choice is remembered by a key made
from the photo, never its name, and kept when the twin is built again.
"""

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from .photos import find_photos
from .select import Face, choose

PORTRAIT_FILE = "portrait.jpg"
MASK_FILE = "portrait_mask.png"
MESH_FILE = "face_mesh.json"
REPORT_FILE = "face_report.json"
CHOICES_DIR = "choices"
KEY_FILE = "key.txt"  # in each choice: which photo it came from, as a hash
CHOSEN_FILE = "chosen.json"  # the key of the photo the person chose, if they did
CHOICES = 8  # portraits kept to choose from, the best first
TRIES = 16  # portraits to try, best first, to find them
SAME_PHOTO = 6.0  # mean difference (0..255) under which two portraits are the same photo


def clear(out: Path) -> None:
    """Remove an earlier result, so a run that finds nothing never leaves an old face.
    The person's choice stays: it is used again if the same photo is found again."""
    for name in (PORTRAIT_FILE, MASK_FILE, MESH_FILE):
        (out / name).unlink(missing_ok=True)
    shutil.rmtree(out / CHOICES_DIR, ignore_errors=True)


def photo_key(raw: Path, photo: Path, box) -> str:
    """Which photo (and which face in it) a portrait came from, without its name."""
    try:
        name = photo.relative_to(raw).as_posix()
    except ValueError:
        name = photo.as_posix()
    where = f"{name}|{','.join(str(round(v)) for v in box)}"
    return hashlib.sha256(where.encode("utf-8")).hexdigest()[:16]


def choices(out: Path) -> list[Path]:
    """The kept portraits to choose from, the best first."""
    folder = out / CHOICES_DIR
    if not folder.is_dir():
        return []
    return sorted(
        (f for f in folder.iterdir() if f.is_dir() and (f / PORTRAIT_FILE).is_file()),
        key=lambda f: int(f.name) if f.name.isdigit() else 1_000_000,
    )


def chosen_key(out: Path) -> str | None:
    try:
        return json.loads((out / CHOSEN_FILE).read_text(encoding="utf-8")).get("key")
    except (OSError, ValueError, AttributeError):
        return None


def use_choice(out: Path, choice: Path) -> None:
    """Make one kept portrait the portrait: its picture, its mask and its points."""
    for name in (PORTRAIT_FILE, MESH_FILE):
        shutil.copyfile(choice / name, out / name)
    if (choice / MASK_FILE).is_file():
        shutil.copyfile(choice / MASK_FILE, out / MASK_FILE)
    else:
        (out / MASK_FILE).unlink(missing_ok=True)


def choose_portrait(out: Path, number: int) -> bool:
    """The person's choice, from the page: the kept portrait `number` becomes the portrait,
    and stays so when the face step runs again. False if there is no such portrait."""
    found = {f.name: f for f in choices(out)}
    choice = found.get(str(number))
    if choice is None:
        return False
    use_choice(out, choice)
    marked = choice / KEY_FILE
    key = marked.read_text(encoding="utf-8").strip() if marked.is_file() else None
    (out / CHOSEN_FILE).write_text(json.dumps({"key": key}) + "\n", encoding="utf-8")
    return True


def _thumb(square: np.ndarray) -> np.ndarray:
    step = max(1, square.shape[0] // 16)
    return square[::step, ::step].astype(np.float32).mean(axis=2)


def run(root: Path, models=None) -> dict:
    """Find the person in their photos and write the portrait. Returns counts only."""
    if models is None:
        from .models import FaceModels

        models = FaceModels()
    out = root / "face"
    photos = find_photos(root / "raw")
    faces: list[Face] = []
    anchors: set[int] = set()
    for index, (path, profile) in enumerate(photos):
        image = models.read(path)
        if image is None:
            continue
        if profile:
            anchors.add(index)
        height, width = image.shape[:2]
        for row in models.detect(image):
            faces.append(
                Face(
                    photo=index,
                    box=tuple(float(v) for v in row[:4]),
                    points=np.asarray(row[4:14], dtype=np.float64).reshape(5, 2),
                    score=float(row[14]),
                    feature=models.feature(image, row),
                    sharpness=models.sharpness(image, row),
                    image_size=(width, height),
                )
            )

    choice = choose(faces, anchors)
    report = {
        "photos": len(photos),
        "profile_photos": sum(1 for _, profile in photos if profile),
        "faces": len(faces),
        "subject_faces": len(choice.subject_faces),
        "method": choice.method,
        "portrait": False,
        "mask": False,
        "choices": 0,
    }
    clear(out)
    kept: list[Path] = []
    seen: list[np.ndarray] = []
    for face in choice.ranked[:TRIES]:
        if len(kept) >= CHOICES:
            break
        image = models.read(photos[face.photo][0])
        others = [f for f in faces if f.photo == face.photo and f is not face]
        square = models.portrait(image, face.box, face.points, [o.box for o in others])
        thumb = _thumb(square)
        if any(float(np.abs(thumb - other).mean()) < SAME_PHOTO for other in seen):
            continue  # the same photo again (exports often hold copies)
        points = models.landmarks(square)
        if points is None:
            continue
        seen.append(thumb)
        folder = out / CHOICES_DIR / str(len(kept))
        folder.mkdir(parents=True, exist_ok=True)
        models.write_jpeg(folder / PORTRAIT_FILE, square)
        mask = models.person_mask(square)
        if mask is not None:
            models.write_png(folder / MASK_FILE, mask)
        mesh = {"size": int(square.shape[0]), "landmarks": points}
        (folder / MESH_FILE).write_text(json.dumps(mesh, separators=(",", ":")), encoding="utf-8")
        key = photo_key(root / "raw", photos[face.photo][0], face.box)
        (folder / KEY_FILE).write_text(key + "\n", encoding="utf-8")
        kept.append(folder)
    if kept:
        # The person's earlier choice if that photo is still there, else the best portrait.
        wanted = chosen_key(out)
        keys = [(f / KEY_FILE).read_text(encoding="utf-8").strip() for f in kept]
        use_choice(out, kept[keys.index(wanted)] if wanted in keys else kept[0])
        report["portrait"] = True
        report["mask"] = (out / MASK_FILE).is_file()
        report["choices"] = len(kept)
    if hasattr(models, "close"):
        models.close()
    (out / REPORT_FILE).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return report
