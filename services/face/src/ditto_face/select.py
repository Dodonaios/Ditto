"""Which faces are the person, and which photo shows them best. No models here.

The faces come from the person's own exports, but other people appear in those
photos too. Only the person's faces leave this module; everything about the
others stays in memory for the length of one run and is never written.
"""

from dataclasses import dataclass, field

import numpy as np

# SFace's threshold for "same person" on cosine similarity (OpenCV model zoo).
SAME_PERSON = 0.363


@dataclass
class Face:
    photo: int  # index of the photo in the run
    box: tuple[float, float, float, float]  # x, y, width, height in pixels
    points: np.ndarray  # five points: right eye, left eye, nose, mouth corners (x, y)
    score: float  # detector confidence
    feature: np.ndarray  # identity embedding, unit length
    sharpness: float = 0.0
    image_size: tuple[int, int] = (0, 0)  # width, height of the photo
    extra: dict = field(default_factory=dict)


def unit(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm else vector


def largest(faces: list[Face]) -> Face:
    return max(faces, key=lambda face: face.box[2] * face.box[3])


def identity_from_anchors(faces: list[Face], anchor_photos: set[int]) -> np.ndarray | None:
    """The person's face from their profile photos: the largest face in each, averaged.

    Profile photos almost always show the person; when one does not, it is outvoted:
    the face that the most other profile photos agree with wins, and only the
    profile photos that agree with it count.
    """
    anchors = [
        largest([f for f in faces if f.photo == photo])
        for photo in sorted(anchor_photos)
        if any(f.photo == photo for f in faces)
    ]
    if not anchors:
        return None
    support = [sum(float(a.feature @ b.feature) >= SAME_PERSON for b in anchors) for a in anchors]
    best = max(support)
    if len(anchors) > 1 and best == 1:
        return None  # every profile photo shows someone different: no way to tell
    if support.count(best) > 1:
        leaders = [a for a, s in zip(anchors, support, strict=True) if s == best]
        if any(float(a.feature @ leaders[0].feature) < SAME_PERSON for a in leaders[1:]):
            return None  # two people with equal backing
    leader = anchors[support.index(best)]
    agreeing = [a for a in anchors if float(a.feature @ leader.feature) >= SAME_PERSON]
    return unit(np.mean([a.feature for a in agreeing], axis=0))


def identity_from_clusters(faces: list[Face]) -> np.ndarray | None:
    """Without profile photos: the face that appears in the most photos, if at least two."""
    clusters: list[list[Face]] = []
    for face in sorted(faces, key=lambda f: -f.score):
        best, best_similarity = None, SAME_PERSON
        for cluster in clusters:
            similarity = float(face.feature @ unit(np.mean([f.feature for f in cluster], axis=0)))
            if similarity >= best_similarity:
                best, best_similarity = cluster, similarity
        if best is None:
            clusters.append([face])
        else:
            best.append(face)
    ranked = sorted(clusters, key=lambda c: -len({f.photo for f in c}))
    if not ranked or len({f.photo for f in ranked[0]}) < 2:
        return None
    if len(ranked) > 1 and len({f.photo for f in ranked[1]}) == len({f.photo for f in ranked[0]}):
        return None  # two people tie: no way to tell which one is the person
    return unit(np.mean([f.feature for f in ranked[0]], axis=0))


def frontalness(face: Face) -> float:
    """1 for a face looking straight at the camera, lower as the head turns aside.

    A tilted head (eyes not level) does not count against it: the portrait is
    rotated until the eyes are level. Turning aside cannot be undone that way.
    """
    right_eye, left_eye, nose = face.points[0], face.points[1], face.points[2]
    axis = left_eye - right_eye
    eye_distance = float(np.linalg.norm(axis))
    if eye_distance <= 0:
        return 0.0
    # How far the nose sits from the middle of the eyes, measured along the eye line.
    offset = float((nose - (right_eye + left_eye) / 2) @ axis) / eye_distance
    return max(0.0, 1.0 - 2.0 * abs(offset) / eye_distance)


def quality(face: Face) -> float:
    """How good a portrait this face makes: frontal, large, sharp, confidently found."""
    width, height = face.image_size
    size = face.box[2] / max(1, min(width, height)) if width and height else 0.0
    size_score = min(1.0, size / 0.35)  # a face a third of the photo wide is plenty
    sharp_score = min(1.0, face.sharpness / 150.0)
    # The portrait is 512 pixels: a face of fewer than ~200 pixels comes out blurry.
    pixel_score = min(1.0, face.box[2] / 200.0)
    return (
        frontalness(face)
        * (0.4 + 0.6 * size_score)
        * (0.5 + 0.5 * sharp_score)
        * (0.2 + 0.8 * pixel_score)
        * face.score
    )


@dataclass
class Choice:
    method: str  # "profile" or "cluster", or "none" when the person was not found
    subject_faces: list[Face]
    ranked: list[Face]  # the person's faces, best portrait first


def choose(faces: list[Face], anchor_photos: set[int]) -> Choice:
    """Find the person among all faces and rank their faces as portraits."""
    method = "profile"
    identity = identity_from_anchors(faces, anchor_photos)
    if identity is None:
        method = "cluster"
        identity = identity_from_clusters(faces)
    if identity is None:
        return Choice("none", [], [])
    subject = [f for f in faces if float(f.feature @ identity) >= SAME_PERSON]
    return Choice(method, subject, sorted(subject, key=quality, reverse=True))
