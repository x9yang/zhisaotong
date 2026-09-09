"""Image payload decoding and persistence for chat requests."""
import base64
from pathlib import Path

from utils.path_tool import get_abs_path


class ImageUploadService:
    """Decode an optional image while preserving the current upload path."""

    def __init__(self, target_path: str | Path | None = None):
        self.target_path = Path(target_path or get_abs_path("data/_upload_image.bin"))

    def decode_and_store(self, image_base64: str | None) -> bytes | None:
        if not image_base64:
            return None
        image_bytes = base64.b64decode(image_base64)
        self.target_path.write_bytes(image_bytes)
        return image_bytes
