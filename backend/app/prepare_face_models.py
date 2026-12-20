import os
from pathlib import Path
from tempfile import TemporaryDirectory

PREPARED_MODEL_DIR = Path(__file__).resolve().parents[1] / ".face-models"


def main() -> None:
    if os.environ.get("FACE_MODEL_NAME", "buffalo_l") != "buffalo_l" or PREPARED_MODEL_DIR.is_dir():
        return

    import onnx
    from insightface.utils import ensure_available

    source = Path(ensure_available(
        "models", "buffalo_l", root=os.environ.get("FACE_MODEL_ROOT", "~/.insightface"),
    ))
    # Keep tensor data outside the ONNX graph so model parsing need not copy it.
    with TemporaryDirectory(dir=PREPARED_MODEL_DIR.parent) as temporary_dir:
        output = Path(temporary_dir) / "models"
        output.mkdir()
        for name in ("det_10g.onnx", "w600k_r50.onnx"):
            onnx.save_model(
                onnx.load_model(source / name),
                output / name,
                save_as_external_data=True,
                location=f"{name}.data",
                size_threshold=1024,
            )
        output.rename(PREPARED_MODEL_DIR)
    print("Prepared SCRFD and ArcFace with external weights.")


if __name__ == "__main__":
    main()
