"""The four small models of the face step, all on CPU.

- YuNet finds faces and five points on each (OpenCV model zoo, MIT).
- SFace turns a face into an identity embedding (OpenCV model zoo, Apache 2.0).
- MediaPipe Face Landmarker gives 478 points with depth (Apache 2.0).
- MediaPipe Selfie Segmenter tells the person from the background (Apache 2.0).

The Dockerfile downloads them into MODELS_DIR at build time, checked by hash.
"""

import os
from pathlib import Path

import numpy as np

MODELS_DIR = Path(os.environ.get("DITTO_FACE_MODELS", "/opt/face-models"))
DETECTOR = "face_detection_yunet_2023mar.onnx"
RECOGNIZER = "face_recognition_sface_2021dec.onnx"
LANDMARKER = "face_landmarker.task"
SEGMENTER = "selfie_segmenter.tflite"

MIN_SCORE = 0.85  # detector confidence below this is not a face we trust
MIN_FACE = 64  # pixels: smaller faces are too blurry to recognise or to use
MAX_SIDE = 1280  # photos are scaled down to this before detection
PORTRAIT_SIZE = 512
DETECT_SIDE = 640  # faces are searched on a copy no larger than this
HEIF_SUFFIXES = {".heic", ".heif"}
SHARPNESS_SIZE = 192  # faces are compared for sharpness at this size


class FaceModels:
    def __init__(self, models_dir: Path = MODELS_DIR) -> None:
        import cv2

        self._cv2 = cv2
        self._detector = cv2.FaceDetectorYN.create(
            str(models_dir / DETECTOR), "", (320, 320), MIN_SCORE
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(models_dir / RECOGNIZER), "")
        self._landmarker_path = models_dir / LANDMARKER
        self._landmarker = None
        self._segmenter_path = models_dir / SEGMENTER
        self._segmenter = None

    def read(self, path: Path) -> np.ndarray | None:
        """The photo as BGR pixels, scaled down if large; None if it cannot be read."""
        cv2 = self._cv2
        if path.suffix.lower() in HEIF_SUFFIXES:
            image = self._read_heif(path)
        else:
            data = np.fromfile(str(path), dtype=np.uint8)
            image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
        if image is None:
            return None
        scale = MAX_SIDE / max(image.shape[:2])
        if scale < 1:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        return image

    def _read_heif(self, path: Path) -> np.ndarray | None:
        """HEIC/HEIF, as iPhones and Instagram exports save photos; OpenCV cannot read it."""
        import pillow_heif
        from PIL import Image, ImageOps

        pillow_heif.register_heif_opener()
        try:
            with Image.open(path) as photo:
                rgb = np.asarray(ImageOps.exif_transpose(photo).convert("RGB"))
        except (OSError, ValueError):
            return None
        return self._cv2.cvtColor(rgb, self._cv2.COLOR_RGB2BGR)

    def _detect(self, image: np.ndarray) -> list[np.ndarray]:
        """Faces found on a copy no larger than DETECT_SIDE, positions in the image's pixels.

        YuNet is far more confident on smaller pictures: a close-up it scores 0.77
        at 1080 pixels scores 0.94 at 540.
        """
        scale = min(1.0, DETECT_SIDE / max(image.shape[:2]))
        small = image
        if scale < 1:
            small = self._cv2.resize(
                image, None, fx=scale, fy=scale, interpolation=self._cv2.INTER_AREA
            )
        height, width = small.shape[:2]
        self._detector.setInputSize((width, height))
        _, rows = self._detector.detect(small)
        if rows is None:
            return []
        found = []
        for row in rows:
            row = row.copy()
            row[:14] /= scale  # box and five points; the score stays
            found.append(row)
        return found

    def detect(self, image: np.ndarray) -> list[np.ndarray]:
        """Rows of 15 numbers: box (4), five points (10), score.

        A close-up whose face fills the frame (a typical profile photo) can still be
        missed; then the photo is searched again with a margin around it, as if
        taken from further away, and the positions are brought back.
        """
        rows = self._detect(image)
        if not rows:
            pad = max(image.shape[:2]) // 3
            framed = self._cv2.copyMakeBorder(image, pad, pad, pad, pad, self._cv2.BORDER_REPLICATE)
            for row in self._detect(framed):
                row[0:2] -= pad  # x, y of the box (width and height stay)
                row[4:14] -= pad  # x, y of each of the five points
                rows.append(row)
        return [row for row in rows if row[2] >= MIN_FACE and row[3] >= MIN_FACE]

    def feature(self, image: np.ndarray, row: np.ndarray) -> np.ndarray:
        aligned = self._recognizer.alignCrop(image, row)
        vector = self._recognizer.feature(aligned).flatten().astype(np.float64)
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm else vector

    def sharpness(self, image: np.ndarray, row: np.ndarray) -> float:
        """Variance of the Laplacian inside the face box: higher is sharper.

        Every face is first brought to the same size, so a small face scaled up
        counts as blurry, as it will look in the portrait.
        """
        cv2 = self._cv2
        x, y, w, h = (int(round(v)) for v in row[:4])
        crop = image[max(0, y) : max(0, y + h), max(0, x) : max(0, x + w)]
        if crop.size == 0:
            return 0.0
        crop = cv2.resize(crop, (SHARPNESS_SIZE, SHARPNESS_SIZE), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    def portrait(self, image: np.ndarray, box, points, other_boxes) -> np.ndarray:
        """A square around the face, eyes level, with room for hair and chin.

        Other faces in the photo are blacked out before anything else.
        """
        cv2 = self._cv2
        x, y, w, h = box
        height, width = image.shape[:2]
        cx, cy = x + w / 2, y + h / 2 - 0.08 * h
        # Twice the face, but never more than the photo: a close-up keeps a tighter frame
        # instead of being padded with made-up edges. The frame is moved to stay inside.
        size = int(round(min(2.0 * max(w, h), width, height)))
        left = int(round(min(max(cx - size / 2, 0), width - size)))
        top = int(round(min(max(cy - size / 2, 0), height - size)))
        canvas = image.copy()
        for ox, oy, ow, oh in other_boxes:
            corner = (int(round(ox)), int(round(oy)))
            cv2.rectangle(canvas, corner, (int(round(ox + ow)), int(round(oy + oh))), 0, -1)
        # Level the eyes: turn the photo around the face by the angle of the eye line.
        right_eye, left_eye = points[0], points[1]
        angle = float(
            np.degrees(np.arctan2(left_eye[1] - right_eye[1], left_eye[0] - right_eye[0]))
        )
        turn = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
        canvas = cv2.warpAffine(canvas, turn, (width, height), borderMode=cv2.BORDER_REPLICATE)
        pad = max(0, -left, -top, left + size - width, top + size - height)
        if pad:
            canvas = cv2.copyMakeBorder(canvas, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        crop = canvas[top + pad : top + pad + size, left + pad : left + pad + size]
        return cv2.resize(crop, (PORTRAIT_SIZE, PORTRAIT_SIZE), interpolation=cv2.INTER_AREA)

    def write_jpeg(self, path: Path, image: np.ndarray) -> None:
        ok, data = self._cv2.imencode(".jpg", image, [self._cv2.IMWRITE_JPEG_QUALITY, 92])
        if ok:
            path.write_bytes(data.tobytes())

    def write_png(self, path: Path, image: np.ndarray) -> None:
        ok, data = self._cv2.imencode(".png", image)
        if ok:
            path.write_bytes(data.tobytes())

    def person_mask(self, image: np.ndarray) -> np.ndarray | None:
        """How surely each pixel of the portrait is the person, hair and neck included (0..255).

        The page shows the person without the wall behind them. None without the model.
        """
        cv2 = self._cv2
        if not self._segmenter_path.is_file():
            return None
        import mediapipe as mp
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        if self._segmenter is None:
            options = vision.ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_path=str(self._segmenter_path)),
                output_confidence_masks=True,
                output_category_mask=False,
            )
            self._segmenter = vision.ImageSegmenter.create_from_options(options)
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        frame = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        masks = self._segmenter.segment(frame).confidence_masks
        if not masks:
            return None
        # One mask: how surely each pixel is the person.
        height, width = image.shape[:2]
        person = np.asarray(masks[0].numpy_view(), dtype=np.float32).squeeze()
        person = cv2.resize(person, (width, height), interpolation=cv2.INTER_LINEAR)
        # Follow the photo's own edges (hair against the wall), not the model's coarser grid.
        guide = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        person = cv2.ximgproc.guidedFilter(guide, person, 8, 1e-3)
        # A firmer edge: below a quarter sure is wall, above three quarters is the person.
        person = np.clip((person - 0.25) / 0.5, 0.0, 1.0)
        return np.round(person * 255).astype(np.uint8)

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None
        if self._segmenter is not None:
            self._segmenter.close()
            self._segmenter = None

    def landmarks(self, image: np.ndarray) -> list[list[float]] | None:
        """478 points (x, y in 0..1 of the image, z relative depth), or None if no face."""
        import mediapipe as mp
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        if self._landmarker is None:
            options = vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(self._landmarker_path)),
                num_faces=1,
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
        rgb = self._cv2.cvtColor(image, self._cv2.COLOR_BGR2RGB)
        result = self._landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not result.face_landmarks:
            return None
        return [[round(p.x, 5), round(p.y, 5), round(p.z, 5)] for p in result.face_landmarks[0]]
