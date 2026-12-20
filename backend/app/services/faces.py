from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from threading import Lock
from typing import TYPE_CHECKING

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

if TYPE_CHECKING:
    from insightface.app import FaceAnalysis

_model_lock = Lock()


@lru_cache(maxsize=1)
def _load_face_analysis() -> FaceAnalysis:
    from insightface.app import FaceAnalysis

    app = FaceAnalysis(
        name=settings.face_model_name,
        root=settings.face_model_root,
        providers=["CPUExecutionProvider"],
        allowed_modules=["detection", "recognition"],
    )
    size = settings.face_detection_size
    app.prepare(ctx_id=0, det_size=(size, size))
    return app


def face_analysis() -> FaceAnalysis:
    with _model_lock:
        return _load_face_analysis()


def decode_image(image_bytes: bytes, *, max_pixels: int | None = None) -> np.ndarray:
    pixel_limit = settings.max_image_pixels if max_pixels is None else max_pixels
    try:
        with Image.open(BytesIO(image_bytes)) as source:
            width, height = source.size
            if width <= 0 or height <= 0:
                raise ValueError("Image dimensions are invalid")
            if width * height > pixel_limit:
                raise ValueError("Image dimensions are too large")
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Unsupported image format")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Uploaded file is not a valid image") from exc

    array = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Downloaded file could not be decoded as an image")
    return image


def extract_faces(image_bytes: bytes, *, max_pixels: int | None = None):
    image = decode_image(image_bytes, max_pixels=max_pixels)
    app = face_analysis()
    faces = app.get(image)
    check_group = max_pixels is not None and settings.face_group_second_pass and image.shape[1] > image.shape[0] * 1.2
    if faces and not check_group:
        return faces

    fallback_size = settings.face_detection_fallback_size
    if fallback_size > settings.face_detection_size:
        boxes, landmarks = app.det_model.detect(image, input_size=(fallback_size, fallback_size))
        if len(boxes) > len(faces):
            from insightface.app.common import Face

            recognition = app.models.get("recognition")
            larger_faces = []
            for index, box in enumerate(boxes):
                face = Face(bbox=box[:4], kps=landmarks[index] if landmarks is not None else None, det_score=box[4])
                if recognition is not None:
                    recognition.get(image, face)
                larger_faces.append(face)
            return larger_faces

    return faces


def make_preview(image_bytes: bytes) -> bytes:
    with Image.open(BytesIO(image_bytes)) as source:
        source.draft("RGB", (1280, 1280))
        source = ImageOps.exif_transpose(source)
        source.thumbnail((800, 800))
        target = BytesIO()
        source.convert("RGB").save(target, format="JPEG", quality=82)
        return target.getvalue()


def primary_face_embedding(image_bytes: bytes) -> list[float]:
    try:
        faces = extract_faces(image_bytes)
    except ValueError as exc:
        raise ValueError("This selfie could not be read. Try a smaller JPEG, PNG, or WebP.") from exc
    if not faces:
        raise ValueError("No face detected in the uploaded selfie.")
    if len(faces) > 1:
        raise ValueError("More than one face was found. Upload a selfie with only your face.")
    embedding = getattr(faces[0], "embedding", None)
    if embedding is None:
        raise ValueError("No usable face embedding produced")
    return np.asarray(embedding, dtype=np.float32).tolist()
