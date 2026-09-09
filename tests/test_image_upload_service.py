import base64

import pytest


def _service_class():
    try:
        from api.services.image_upload_service import ImageUploadService
    except ModuleNotFoundError:
        pytest.fail("Image upload service module is missing")
    return ImageUploadService


def test_decode_and_store_returns_none_without_image(tmp_path):
    service_class = _service_class()
    target = tmp_path / "upload.bin"
    service = service_class(target)

    assert service.decode_and_store(None) is None
    assert not target.exists()


def test_decode_and_store_writes_decoded_bytes(tmp_path):
    service_class = _service_class()
    target = tmp_path / "upload.bin"
    service = service_class(target)
    encoded = base64.b64encode(b"robot-image").decode("ascii")

    result = service.decode_and_store(encoded)

    assert result == b"robot-image"
    assert target.read_bytes() == b"robot-image"
