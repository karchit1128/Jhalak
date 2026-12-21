from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from app.config import settings
from app.prepare_face_models import PREPARED_MODEL_DIR

_model_lock = Lock()
register_heif_opener()


@lru_cache(maxsize=1)
def _load_face_analysis():
    size = settings.face_detection_size
    providers = ["CPUExecutionProvider"]
    if settings.face_model_name != "buffalo_l":
        from insightface.app import FaceAnalysis

        app = FaceAnalysis(
            name=settings.face_model_name,
            root=settings.face_model_root,
            providers=providers,
            allowed_modules=["detection", "recognition"],
        )
        app.prepare(ctx_id=0, det_size=(size, size))
        return app.det_model, app.models.get("recognition")

    import onnxruntime as ort
    from insightface.model_zoo.arcface_onnx import ArcFaceONNX
    from insightface.model_zoo.scrfd import SCRFD
    from insightface.utils import ensure_available

    # Keep the model weights unchanged while reducing the CPU memory peak.
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.enable_cpu_mem_arena = False
    options.add_session_config_entry("session.disable_prepacking", "1")

    model_dir = PREPARED_MODEL_DIR
    if not model_dir.is_dir():
        model_dir = Path(ensure_available("models", "buffalo_l", root=settings.face_model_root))
    detector_path = str(model_dir / "det_10g.onnx")
    recognition_path = str(model_dir / "w600k_r50.onnx")
    detector = SCRFD(model_file=detector_path, session=ort.InferenceSession(
        detector_path, sess_options=options, providers=providers,
    ))
    recognition = ArcFaceONNX(model_file=recognition_path, session=ort.InferenceSession(
        recognition_path, sess_options=options, providers=providers,
    ))
    detector.prepare(ctx_id=0, input_size=(size, size), det_thresh=0.5)
    recognition.prepare(ctx_id=0)
    return detector, recognition


def face_analysis():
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
            # Read the default still image in formats that OpenCV may not decode.
            if source.format in {"HEIF", "AVIF", "GIF", "BMP", "TIFF"}:
                rgb = ImageOps.exif_transpose(source).convert("RGB")
                return cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
            # MPO stores its primary image as the first JPEG.
            if source.format not in {"JPEG", "MPO", "PNG", "WEBP"}:
                raise ValueError("Unsupported image format")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Uploaded file is not a valid image") from exc

    array = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Downloaded file could not be decoded as an image")
    return image


def extract_faces(image_bytes: bytes, *, max_pixels: int | None = None):
    from insightface.app.common import Face

    image = decode_image(image_bytes, max_pixels=max_pixels)
    detector, recognition = face_analysis()
    boxes, landmarks = detector.detect(image, max_num=0, metric="default")
    check_group = max_pixels is not None and settings.face_group_second_pass and image.shape[1] > image.shape[0] * 1.2
    fallback_size = settings.face_detection_fallback_size
    if (len(boxes) == 0 or check_group) and fallback_size > settings.face_detection_size:
        larger_boxes, larger_landmarks = detector.detect(image, input_size=(fallback_size, fallback_size))
        if len(larger_boxes) > len(boxes):
            boxes, landmarks = larger_boxes, larger_landmarks

    faces = []
    for index, box in enumerate(boxes):
        face = Face(bbox=box[:4], kps=landmarks[index] if landmarks is not None else None, det_score=box[4])
        if recognition is not None:
            recognition.get(image, face)
        faces.append(face)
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
