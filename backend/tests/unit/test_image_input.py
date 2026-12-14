"""Screenshot validation and re-encoding (Task 23)."""

import asyncio
import threading
import time
from io import BytesIO

import pytest
from PIL import Image

from app.core.errors import AppError
from app.services.image_input import (
    ImageLimits,
    ImageProcessor,
    ProcessedImage,
    normalise_mime,
    process_image,
    read_upload,
    sniff_format,
)
from tests.image_helpers import (
    animated_gif_as_png_declared,
    animated_png,
    animated_webp,
    encode,
    jpeg_bytes,
    png_bytes,
    png_header_only,
    sample,
    webp_bytes,
)

LIMITS = ImageLimits(max_bytes=200_000, max_width=400, max_height=400, max_pixels=100_000)


def code_of(raw, mime, limits=LIMITS):
    with pytest.raises(AppError) as info:
        process_image(raw, mime, limits)
    return info.value.code, info.value.details


@pytest.mark.parametrize(
    ("raw", "mime", "size"),
    [
        (jpeg_bytes(), "image/jpeg", (64, 48)),
        (png_bytes(), "image/png", (64, 48)),
        (webp_bytes(), "image/webp", (64, 48)),
        (png_bytes(), "IMAGE/PNG; charset=binary", (64, 48)),
    ],
)
def test_valid_images_become_jpegs(raw, mime, size):
    out = process_image(raw, mime, LIMITS)
    assert out.mime_type == "image/jpeg" and (out.width, out.height) == size
    with Image.open(BytesIO(out.data)) as decoded:
        assert decoded.format == "JPEG" and decoded.mode == "RGB"


def test_source_digest_is_of_the_original_bytes_and_bytes_stay_out_of_repr():
    import hashlib

    raw = png_bytes()
    out = process_image(raw, "image/png", LIMITS)
    assert out.source_sha256 == hashlib.sha256(raw).hexdigest()
    assert out.data != raw
    assert "data=" not in repr(out) and repr(out.data) not in repr(out)


def test_empty_file_is_a_validation_error():
    code, details = code_of(b"", "image/png")
    assert code == "validation_error" and details["fields"][0]["location"] == "body.file"


@pytest.mark.parametrize("mime", [None, "", "text/plain", "image/gif", "application/pdf"])
def test_declared_type_must_be_allowed(mime):
    assert code_of(jpeg_bytes(), mime) == (
        "unsupported_media_type",
        {"reason": "declared_type_not_allowed"},
    )


def test_content_that_is_not_an_image_is_unsupported():
    code, details = code_of(b"%PDF-1.4 not an image", "image/png")
    assert code == "unsupported_media_type" and details["reason"].startswith("content_not")


def test_gif_content_is_rejected_even_when_declared_png():
    assert code_of(animated_gif_as_png_declared(), "image/png")[0] == "unsupported_media_type"


@pytest.mark.parametrize(
    ("raw", "mime"),
    [(jpeg_bytes(), "image/png"), (png_bytes(), "image/jpeg"), (webp_bytes(), "image/png")],
)
def test_wrong_declared_type_is_rejected(raw, mime):
    assert code_of(raw, mime) == (
        "unsupported_media_type",
        {"reason": "content_does_not_match_declared_type"},
    )


def test_oversized_file_is_payload_too_large():
    limits = ImageLimits(max_bytes=500, max_width=400, max_height=400, max_pixels=100_000)
    raw = encode(sample((200, 200)), "PNG")
    big = raw + b"\0" * 1000
    assert code_of(big, "image/png", limits)[0] == "payload_too_large"


def test_file_exactly_at_the_limit_is_accepted():
    raw = png_bytes()
    limits = ImageLimits(len(raw), 400, 400, 100_000)
    assert process_image(raw, "image/png", limits).width == 64


@pytest.mark.parametrize("raw", [jpeg_bytes()[:-400], jpeg_bytes()[:60]])
def test_truncated_jpeg_is_invalid(raw):
    assert code_of(raw, "image/jpeg") == ("invalid_image", {"reason": "corrupt_or_unreadable"})


def test_truncated_png_is_invalid():
    raw = png_bytes((200, 200))
    assert code_of(raw[: len(raw) // 2], "image/png")[0] == "invalid_image"


def test_corrupt_data_after_valid_signature_is_invalid():
    raw = b"\x89PNG\r\n\x1a\n" + b"garbage" * 20
    assert code_of(raw, "image/png") == ("invalid_image", {"reason": "corrupt_or_unreadable"})


@pytest.mark.parametrize(
    ("size", "reason"),
    [
        ((401, 10), "dimensions_exceeded"),
        ((10, 401), "dimensions_exceeded"),
        ((400, 400), "pixel_count_exceeded"),
    ],
)
def test_dimension_and_pixel_limits_use_the_header_only(size, reason):
    # The header claims the size and carries no pixel data, so nothing large is ever allocated.
    assert code_of(png_header_only(*size), "image/png") == ("invalid_image", {"reason": reason})


def test_huge_claimed_dimensions_are_rejected_without_decoding():
    # Pillow's own guard may reject first. Either way it is invalid_image, with no decoding.
    code, details = code_of(png_header_only(60000, 60000), "image/png")
    assert code == "invalid_image"
    assert details["reason"] in {"dimensions_exceeded", "decompression_bomb"}


def test_dimensions_at_the_limit_pass():
    limits = ImageLimits(200_000, 100, 100, 10_000)
    assert process_image(png_bytes((100, 100)), "image/png", limits).width == 100


def test_decompression_bomb_is_rejected_not_decoded():
    from PIL import Image as PILImage

    old = PILImage.MAX_IMAGE_PIXELS
    try:
        PILImage.MAX_IMAGE_PIXELS = 50  # test-only: shrink Pillow's own guard temporarily
        limits = ImageLimits(200_000, 400, 400, 10**9)
        assert code_of(png_bytes((64, 48)), "image/png", limits)[1]["reason"] in {
            "decompression_bomb",
            "corrupt_or_unreadable",
        }
    finally:
        PILImage.MAX_IMAGE_PIXELS = old


@pytest.mark.parametrize(
    ("raw", "mime"), [(animated_png(), "image/png"), (animated_webp(), "image/webp")]
)
def test_animated_images_are_rejected(raw, mime):
    assert code_of(raw, mime) == (
        "invalid_image",
        {"reason": "animated_or_multi_frame_not_supported"},
    )


def test_exif_orientation_is_applied_and_metadata_removed():
    image = Image.new("RGB", (60, 20), (255, 0, 0))
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees clockwise to display
    exif[0x010F] = "SyntheticCameraMaker"
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"
    gps[2] = (12.0, 34.0, 56.0)
    raw = encode(image, "JPEG", exif=exif)
    assert b"SyntheticCameraMaker" in raw
    out = process_image(raw, "image/jpeg", LIMITS)
    assert (out.width, out.height) == (20, 60)  # rotated
    assert b"SyntheticCameraMaker" not in out.data
    with Image.open(BytesIO(out.data)) as decoded:
        assert not decoded.getexif() and "exif" not in decoded.info
        assert "icc_profile" not in decoded.info


def test_png_text_chunks_and_icc_profile_are_dropped():
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Comment", "SyntheticSecretComment")
    raw = encode(sample(), "PNG", pnginfo=info, icc_profile=b"x" * 10)
    out = process_image(raw, "image/png", LIMITS)
    assert b"SyntheticSecretComment" not in out.data


def test_transparent_png_is_flattened_onto_white():
    raw = png_bytes((20, 20), mode="RGBA", color=(0, 0, 0, 0))  # fully transparent
    out = process_image(raw, "image/png", LIMITS)
    with Image.open(BytesIO(out.data)) as decoded:
        r, g, b = decoded.getpixel((10, 10))
    assert min(r, g, b) >= 250


def test_palette_png_with_transparency_is_flattened():
    image = Image.new("P", (10, 10), 0)
    image.info["transparency"] = 0
    out = process_image(encode(image, "PNG", transparency=0), "image/png", LIMITS)
    with Image.open(BytesIO(out.data)) as decoded:
        assert min(decoded.getpixel((5, 5))) >= 250


def test_sniffing_and_mime_normalisation():
    assert sniff_format(jpeg_bytes()) == "JPEG"
    assert sniff_format(png_bytes()) == "PNG"
    assert sniff_format(webp_bytes()) == "WEBP"
    assert sniff_format(b"GIF89a") is None
    assert normalise_mime(" Image/JPEG ; q=1") == "image/jpeg"


def test_global_pillow_settings_are_not_changed_by_processing():
    before = Image.MAX_IMAGE_PIXELS
    process_image(png_bytes(), "image/png", LIMITS)
    assert Image.MAX_IMAGE_PIXELS == before


async def test_read_upload_stops_at_the_limit():
    class Upload:
        def __init__(self, data):
            self.buffer, self.reads = BytesIO(data), 0

        async def read(self, size=-1):
            self.reads += 1
            return self.buffer.read(size)

    ok = await read_upload(Upload(b"a" * 100_000), 100_000)
    assert len(ok) == 100_000
    upload = Upload(b"a" * 10_000_000)
    with pytest.raises(AppError) as info:
        await read_upload(upload, 70_000)
    assert info.value.code == "payload_too_large" and upload.reads <= 3


# ---- the processor: bounded concurrency, cancellation, cleanup ---------------------------------


def make_slow(counter, gate):
    def slow(raw, mime, limits):
        with counter["lock"]:
            counter["now"] += 1
            counter["max"] = max(counter["max"], counter["now"])
        gate.wait(5)
        with counter["lock"]:
            counter["now"] -= 1
        return ProcessedImage(b"x", "image/jpeg", 1, 1, "0" * 64)

    return slow


def new_counter():
    return {"lock": threading.Lock(), "now": 0, "max": 0}


async def test_at_most_two_jobs_run_at_once():
    counter, gate = new_counter(), threading.Event()
    processor = ImageProcessor(function=make_slow(counter, gate))
    tasks = [asyncio.create_task(processor.process(b"a", "image/png", LIMITS)) for _ in range(5)]
    await asyncio.sleep(0.2)
    assert processor.running == 2 and counter["max"] == 2
    gate.set()
    await asyncio.gather(*tasks)
    assert counter["max"] == 2 and processor.running == 0 and processor.waiting == 0


async def test_too_many_waiting_requests_are_turned_away_as_busy():
    counter, gate = new_counter(), threading.Event()
    processor = ImageProcessor(1, 1, function=make_slow(counter, gate))
    first = asyncio.create_task(processor.process(b"a", "image/png", LIMITS))
    await asyncio.sleep(0.1)
    second = asyncio.create_task(processor.process(b"a", "image/png", LIMITS))
    await asyncio.sleep(0.1)
    with pytest.raises(AppError) as info:
        await processor.process(b"a", "image/png", LIMITS)
    assert info.value.code == "service_busy"
    gate.set()
    await asyncio.gather(first, second)


async def test_cancelled_requests_do_not_accumulate_running_jobs():
    counter, gate = new_counter(), threading.Event()
    processor = ImageProcessor(2, 8, function=make_slow(counter, gate))
    tasks = [asyncio.create_task(processor.process(b"a", "image/png", LIMITS)) for _ in range(6)]
    await asyncio.sleep(0.1)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(0.1)
    assert counter["now"] <= 2  # worker threads are still bounded
    gate.set()
    for _ in range(50):
        if processor.running == 0 and processor.waiting == 0:
            break
        await asyncio.sleep(0.05)
    assert processor.running == 0 and counter["max"] <= 2
    fresh = await processor.process(b"a", "image/png", LIMITS)  # slots were released
    assert fresh.width == 1


async def test_a_failed_job_releases_its_slot():
    processor = ImageProcessor(1, 1)
    for _ in range(3):
        with pytest.raises(AppError):
            await processor.process(b"not an image", "image/png", LIMITS)
    assert processor.running == 0
    ok = await processor.process(png_bytes(), "image/png", LIMITS)
    assert ok.width == 64


async def test_event_loop_stays_responsive_while_processing():
    def slow(raw, mime, limits):
        time.sleep(0.4)
        return ProcessedImage(b"x", "image/jpeg", 1, 1, "0" * 64)

    processor = ImageProcessor(function=slow)
    task = asyncio.create_task(processor.process(b"a", "image/png", LIMITS))
    ticks = 0
    while not task.done():
        await asyncio.sleep(0.02)
        ticks += 1
    assert ticks >= 8
