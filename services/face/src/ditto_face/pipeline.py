"""raw photos → the person's best portrait and its 3D points, in the face folder.

What is written: one square portrait of the person, a mask that tells them from the
background, the points of their face, and a report with counts. No other face, no list
of photos, no file names.
"""

import json
from pathlib import Path

import numpy as np

from .photos import find_photos
from .select import Face, choose

PORTRAIT_FILE = "portrait.jpg"
MASK_FILE = "portrait_mask.png"
MESH_FILE = "face_mesh.json"
REPORT_FILE = "face_report.json"
TRIES = 5  # portraits to try, best first, until the landmarker finds the face


def clear(out: Path) -> None:
    """Remove an earlier result, so a run that finds nothing never leaves an old face."""
    for name in (PORTRAIT_FILE, MASK_FILE, MESH_FILE):
        (out / name).unlink(missing_ok=True)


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
    }
    clear(out)
    for face in choice.ranked[:TRIES]:
        image = models.read(photos[face.photo][0])
        others = [f for f in faces if f.photo == face.photo and f is not face]
        square = models.portrait(image, face.box, face.points, [o.box for o in others])
        points = models.landmarks(square)
        if points is None:
            continue
        models.write_jpeg(out / PORTRAIT_FILE, square)
        mask = models.person_mask(square)
        if mask is not None:
            models.write_png(out / MASK_FILE, mask)
            report["mask"] = True
        mesh = {"size": int(square.shape[0]), "landmarks": points}
        (out / MESH_FILE).write_text(json.dumps(mesh, separators=(",", ":")), encoding="utf-8")
        report["portrait"] = True
        break
    if hasattr(models, "close"):
        models.close()
    (out / REPORT_FILE).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return report
