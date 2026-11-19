"""The face step: which photos, which faces are the person, what is written. No real photos.

The models are replaced by a fake that "detects" faces from a plan: identity
vectors are made up, so these tests need no image, no OpenCV and no MediaPipe.
"""

import json
import re

import numpy as np
import pytest

from ditto_face import pipeline
from ditto_face.__main__ import main as face_main
from ditto_face.photos import find_photos
from ditto_face.select import SAME_PERSON, Face, choose, frontalness, quality

rng = np.random.default_rng(7)


def identity() -> np.ndarray:
    vector = rng.normal(size=128)
    return vector / np.linalg.norm(vector)


PERSON, FRIEND, STRANGER = identity(), identity(), identity()


def near(vector: np.ndarray, noise: float = 0.15) -> np.ndarray:
    """Another photo of the same face: close to it, never identical."""
    other = vector + noise * rng.normal(size=vector.size) / np.sqrt(vector.size)
    return other / np.linalg.norm(other)


STRAIGHT = np.array([[40, 50], [80, 50], [60, 70], [45, 90], [75, 90]], dtype=float)
TURNED = np.array([[40, 50], [80, 50], [78, 70], [45, 90], [75, 90]], dtype=float)
# The same straight face, the whole head tilted by 20 degrees.
_tilt = np.radians(20)
TILTED = (STRAIGHT - 60) @ np.array(
    [[np.cos(_tilt), np.sin(_tilt)], [-np.sin(_tilt), np.cos(_tilt)]]
) + 60


def face(photo, vector, size=120.0, points=STRAIGHT, sharp=200.0, box_x=10.0) -> Face:
    return Face(
        photo=photo,
        box=(box_x, 10.0, size, size),
        points=points,
        score=0.95,
        feature=vector,
        sharpness=sharp,
        image_size=(400, 400),
    )


def test_identities_are_really_different():
    assert float(PERSON @ FRIEND) < SAME_PERSON
    assert float(PERSON @ near(PERSON)) > SAME_PERSON


def test_photos_profile_folders_and_skipped_folders(tmp_path):
    raw = tmp_path / "raw"
    for name in [
        "instagram/media/profile/202601/a.jpg",
        "instagram/media/posts/202602/b.JPG",
        "instagram/media/posts/202602/c.mp4",
        "facebook/photos/Profile pictures/d.png",
        "whatsapp/stickers/e.webp",
        "notes/f.md",
    ]:
        path = raw / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    found = {path.name: profile for path, profile in find_photos(raw)}

    assert found == {"a.jpg": True, "b.JPG": False, "d.png": True}


def test_instagram_export_lists_its_profile_photos(tmp_path):
    # A real Instagram export keeps every photo in media/other/ (mostly HEIC) and
    # names the profile pictures only in profile_photos.json, by path from the export root.
    export = tmp_path / "raw" / "instagram-someone-2026-11-16"
    for name in ["18141813061628658.jpg", "18134548720705522.heic", "18116947616627235.HEIC"]:
        path = export / "media" / "other" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    listing = export / "your_instagram_activity" / "media" / "profile_photos.json"
    listing.parent.mkdir(parents=True)
    listing.write_text(
        json.dumps({"ig_profile_picture": [{"uri": "media/other/18141813061628658.jpg"}]})
    )

    found = {path.name: profile for path, profile in find_photos(tmp_path / "raw")}

    assert found == {
        "18141813061628658.jpg": True,
        "18134548720705522.heic": False,
        "18116947616627235.HEIC": False,
    }


def test_a_broken_profile_listing_is_ignored(tmp_path):
    listing = (
        tmp_path / "raw" / "export" / "your_instagram_activity" / "media" / "profile_photos.json"
    )
    listing.parent.mkdir(parents=True)
    listing.write_text("{not json")
    (tmp_path / "raw" / "export" / "a.jpg").write_bytes(b"x")

    assert find_photos(tmp_path / "raw") == [(tmp_path / "raw" / "export" / "a.jpg", False)]


def test_profile_photos_decide_who_the_person_is():
    faces = [
        face(0, near(PERSON)),  # profile
        face(1, near(PERSON)),  # profile
        face(2, near(PERSON)),
        face(2, near(FRIEND), box_x=200),
        face(3, near(FRIEND)),
        face(4, near(FRIEND)),
        face(5, near(FRIEND)),  # the friend is in more photos than the person
    ]

    choice = choose(faces, anchor_photos={0, 1})

    assert choice.method == "profile"
    assert {f.photo for f in choice.subject_faces} == {0, 1, 2}
    assert all(float(f.feature @ PERSON) > SAME_PERSON for f in choice.subject_faces)


def test_a_profile_photo_of_someone_else_is_outvoted():
    faces = [face(0, near(PERSON)), face(1, near(PERSON)), face(2, near(STRANGER))]

    choice = choose(faces, anchor_photos={0, 1, 2})

    assert {f.photo for f in choice.subject_faces} == {0, 1}


def test_without_profile_photos_the_most_frequent_face_is_the_person():
    faces = [face(0, near(PERSON)), face(1, near(PERSON)), face(2, near(PERSON))]
    faces += [face(1, near(FRIEND), box_x=200), face(3, near(STRANGER))]

    choice = choose(faces, anchor_photos=set())

    assert choice.method == "cluster"
    assert {f.photo for f in choice.subject_faces} == {0, 1, 2}


def test_no_guess_when_nobody_stands_out():
    two_people = [face(0, near(PERSON)), face(1, near(FRIEND))]
    tie = [face(0, near(PERSON)), face(1, near(PERSON))]
    tie += [face(2, near(FRIEND)), face(3, near(FRIEND))]

    assert choose(two_people, anchor_photos=set()).method == "none"
    assert choose(tie, anchor_photos=set()).method == "none"
    assert choose([], anchor_photos={0}).ranked == []


def test_the_best_portrait_is_frontal_large_and_sharp():
    straight = face(0, near(PERSON))
    turned = face(1, near(PERSON), points=TURNED)
    small = face(2, near(PERSON), size=40)
    blurry = face(3, near(PERSON), sharp=10)

    assert frontalness(straight) == pytest.approx(1.0)
    assert frontalness(turned) < 0.2
    # A tilted head is levelled in the portrait, so it is still a frontal face.
    assert frontalness(face(4, near(PERSON), points=TILTED)) == pytest.approx(1.0)
    ranked = choose([turned, small, blurry, straight], anchor_photos={0}).ranked
    assert ranked[0] is straight
    assert quality(straight) > max(quality(turned), quality(small), quality(blurry))


class FakeModels:
    """Detects the faces a plan says each photo has; draws nothing, reads nothing."""

    def __init__(self, plan: dict[str, list[np.ndarray]], landmarks=True) -> None:
        self.plan = plan
        self.with_landmarks = landmarks
        self.portraits: list[tuple] = []
        self.closed = False

    def read(self, path):
        image = np.zeros((400, 400, 3), dtype=np.uint8)
        image[0, 0, 0] = list(self.plan).index(path.name)  # which photo this is
        return image

    def detect(self, image):
        vectors = self.plan[list(self.plan)[int(image[0, 0, 0])]]
        rows = []
        for n, vector in enumerate(vectors):
            row = np.zeros(15)
            row[:4] = [10 + 180 * n, 10, 120, 120]
            row[4:14] = STRAIGHT.flatten()
            row[14] = 0.95
            row = row.copy()
            rows.append((row, vector))
        self._vectors = {id(r): v for r, v in rows}
        return [r for r, _ in rows]

    def feature(self, image, row):
        return self._vectors[id(row)]

    def sharpness(self, image, row):
        return 200.0

    def portrait(self, image, box, points, other_boxes):
        self.portraits.append((box, list(other_boxes)))
        return np.zeros((512, 512, 3), dtype=np.uint8)

    def landmarks(self, image):
        return [[0.5, 0.5, 0.0]] * 478 if self.with_landmarks else None

    def write_jpeg(self, path, image):
        path.write_bytes(b"jpeg")

    def person_mask(self, image):
        return np.full(image.shape[:2], 255, dtype=np.uint8)

    def write_png(self, path, image):
        path.write_bytes(b"png")

    def close(self):
        self.closed = True


def export(tmp_path, names: list[str]):
    for name in names:
        path = tmp_path / "raw" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    (tmp_path / "face").mkdir()


def test_run_writes_the_portrait_and_only_counts(tmp_path):
    export(tmp_path, ["media/profile/p.jpg", "media/posts/group.jpg", "media/posts/friend.jpg"])
    models = FakeModels(
        {
            "group.jpg": [near(FRIEND), near(PERSON)],
            "friend.jpg": [near(FRIEND)],
            "p.jpg": [near(PERSON)],
        }
    )

    report = pipeline.run(tmp_path, models)

    assert report == {
        "photos": 3,
        "profile_photos": 1,
        "faces": 4,
        "subject_faces": 2,
        "method": "profile",
        "portrait": True,
        "mask": True,
        "choices": 1,  # the fake models draw every portrait the same: one photo
    }
    out = tmp_path / "face"
    written = sorted(p.name for p in out.iterdir())
    assert written == [
        "choices",
        "face_mesh.json",
        "face_report.json",
        "portrait.jpg",
        "portrait_mask.png",
    ]
    kept = sorted(p.name for p in (out / "choices" / "0").iterdir())
    assert kept == ["face_mesh.json", "key.txt", "portrait.jpg", "portrait_mask.png"]
    assert len(json.loads((out / "face_mesh.json").read_text())["landmarks"]) == 478
    assert json.loads((out / "face_report.json").read_text()) == report
    assert models.closed


def test_other_faces_in_the_chosen_photo_are_blacked_out(tmp_path):
    # Equal portraits: the first photo in path order, the group photo, is chosen.
    export(tmp_path, ["media/posts/group.jpg", "media/profile/p.jpg"])
    group = [near(FRIEND), near(PERSON), near(STRANGER)]
    models = FakeModels({"group.jpg": group, "p.jpg": [near(PERSON)]})

    pipeline.run(tmp_path, models)

    box, others = models.portraits[0]
    assert box[0] == 10 + 180 * 1  # the person's face, the second in the group photo
    assert len(others) == 2 and box not in others


def test_finding_nobody_removes_an_old_portrait(tmp_path):
    export(tmp_path, ["media/posts/a.jpg", "media/posts/b.jpg"])
    (tmp_path / "face" / "portrait.jpg").write_bytes(b"old")
    (tmp_path / "face" / "portrait_mask.png").write_bytes(b"old")
    (tmp_path / "face" / "face_mesh.json").write_text("{}")

    report = pipeline.run(tmp_path, FakeModels({"a.jpg": [near(PERSON)], "b.jpg": [near(FRIEND)]}))

    assert report["method"] == "none" and report["portrait"] is False
    assert sorted(p.name for p in (tmp_path / "face").iterdir()) == ["face_report.json"]


def test_check_reports_missing_folders(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))

    assert face_main(["check"]) == 1
    assert "raw: MISSING" in capsys.readouterr().out


class DistinctModels(FakeModels):
    """Each portrait a different picture, except those of the same photo."""

    def portrait(self, image, box, points, other_boxes):
        self.portraits.append((box, list(other_boxes)))
        shade = (int(image[0, 0, 0]) * 40 + 20) % 250
        return np.full((512, 512, 3), shade, dtype=np.uint8)

    def write_jpeg(self, path, image):
        path.write_bytes(bytes([int(image[0, 0, 0])]) * 8)


def test_several_portraits_are_kept_to_choose_from_and_a_choice_stays(tmp_path):
    names = ["media/profile/p.jpg", "media/posts/a.jpg", "media/posts/b.jpg", "media/posts/c.jpg"]
    export(tmp_path, names)
    plan = {name.split("/")[-1]: [near(PERSON)] for name in names}
    out = tmp_path / "face"

    report = pipeline.run(tmp_path, DistinctModels(plan))

    kept = pipeline.choices(out)
    assert report["choices"] == len(kept) == 4
    assert (out / "portrait.jpg").read_bytes() == (kept[0] / "portrait.jpg").read_bytes()
    # No file names: each choice knows its photo only as a hash.
    keys = [(choice / "key.txt").read_text().strip() for choice in kept]
    assert all(re.fullmatch(r"[0-9a-f]{16}", key) for key in keys) and len(set(keys)) == 4

    assert pipeline.choose_portrait(out, 2)
    assert (out / "portrait.jpg").read_bytes() == (kept[2] / "portrait.jpg").read_bytes()
    assert not pipeline.choose_portrait(out, 9)

    # Built again: the photo chosen is still the portrait, wherever it now ranks.
    pipeline.run(tmp_path, DistinctModels(plan))
    key_of = {(choice / "key.txt").read_text().strip(): choice for choice in pipeline.choices(out)}
    chosen = [key_of[keys[2]]]
    assert (out / "portrait.jpg").read_bytes() == (chosen[0] / "portrait.jpg").read_bytes()


def test_the_same_photo_twice_is_one_choice(tmp_path):
    export(tmp_path, ["media/posts/a.jpg", "media/posts/copy_of_a.jpg"])
    models = FakeModels({"a.jpg": [near(PERSON)], "copy_of_a.jpg": [near(PERSON)]})

    report = pipeline.run(tmp_path, models)

    assert report["choices"] == 1 and len(pipeline.choices(tmp_path / "face")) == 1
