"""Screenshot validation and safe re-encoding.

An uploaded image is untrusted. It is checked, fully decoded, normalised and re-encoded as a
fresh JPEG, so nothing from the original file (metadata, EXIF, GPS, colour profiles, extra
chunks) reaches the provider, the logs or storage. Nothing is written to disk.

``process_image`` is a plain synchronous function so it can be tested directly.
``ImageProcessor`` runs it off the event loop with at most two jobs at once.
"""

import asyncio
import hashlib
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Protocol

from PIL import Image, ImageOps

from app.core.config import Settings
from app.core.errors import AppError

ALLOWED_MIME_TYPES: dict[str, str] = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}
PROCESSED_MIME_TYPE = "image/jpeg"
JPEG_QUALITY = 90
MULTIPART_OVERHEAD_BYTES = 64 * 1024
READ_CHUNK_BYTES = 64 * 1024
MAX_CONCURRENT_IMAGE_JOBS = 2
MAX_WAITING_IMAGE_JOBS = 8

# One-time, process-wide: Pillow reports an over-large image as a warning before it raises. Turn
# that warning into an error so it is rejected. This is set once at import, never per request.
warnings.filterwarnings("error", category=Image.DecompressionBombWarning)


@dataclass(frozen=True)
class ImageLimits:
    max_bytes: int
    max_width: int
    max_height: int
    max_pixels: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "ImageLimits":
        return cls(
            max_bytes=settings.max_image_bytes,
            max_width=settings.max_image_width,
            max_height=settings.max_image_height,
            max_pixels=settings.max_image_pixels,
        )


@dataclass(frozen=True)
class ProcessedImage:
    """The re-encoded image. The bytes are kept out of ``repr`` so they cannot reach a log."""

    data: bytes = field(repr=False)
    mime_type: str
    width: int
    height: int
    source_sha256: str


def normalise_mime(declared: str | None) -> str:
    """Lower-case media type without parameters ("image/PNG; charset=x" becomes "image/png")."""
    return (declared or "").split(";", 1)[0].strip().lower()


def sniff_format(raw: bytes) -> str | None:
    """Identify JPEG, PNG or WebP from the first bytes, ignoring any declared type."""
    if raw.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "WEBP"
    return None


def _invalid(reason: str) -> AppError:
    return AppError("invalid_image", details={"reason": reason})


def _unsupported(reason: str) -> AppError:
    return AppError("unsupported_media_type", details={"reason": reason})


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """Convert to RGB. Transparency is flattened onto white so text stays readable."""
    has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    if not has_alpha:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    background = Image.new("RGB", rgba.size, (255, 255, 255))
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def process_image(raw: bytes, declared_mime: str | None, limits: ImageLimits) -> ProcessedImage:
    """Validate an upload and re-encode it as a metadata-free JPEG (quality 90).

    Raises ``AppError`` with the documented codes: ``validation_error`` (empty),
    ``unsupported_media_type``, ``payload_too_large`` and ``invalid_image``.
    """
    mime = normalise_mime(declared_mime)
    if mime not in ALLOWED_MIME_TYPES:
        raise _unsupported("declared_type_not_allowed")
    if not raw:
        raise AppError(
            "validation_error",
            details={"fields": [{"location": "body.file", "reason": "The file is empty."}]},
        )
    if len(raw) > limits.max_bytes:
        raise AppError("payload_too_large")

    detected = sniff_format(raw)
    if detected is None:
        raise _unsupported("content_not_jpeg_png_or_webp")
    if detected != ALLOWED_MIME_TYPES[mime]:
        raise _unsupported("content_does_not_match_declared_type")

    source_sha256 = hashlib.sha256(raw).hexdigest()  # of the original bytes, before re-encoding
    try:
        with Image.open(BytesIO(raw), formats=[detected]) as opened:
            width, height = opened.size
            # Checked from the header, before any pixel data is decoded.
            if width > limits.max_width or height > limits.max_height:
                raise _invalid("dimensions_exceeded")
            if width * height > limits.max_pixels:
                raise _invalid("pixel_count_exceeded")
            if getattr(opened, "is_animated", False) or getattr(opened, "n_frames", 1) > 1:
                raise _invalid("animated_or_multi_frame_not_supported")
            opened.load()  # full decode: corrupt and truncated files fail here
            upright = ImageOps.exif_transpose(opened)  # applies EXIF orientation, drops the tag
            rgb = _flatten_to_rgb(upright)
    except AppError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise _invalid("decompression_bomb") from None
    except Exception:
        raise _invalid("corrupt_or_unreadable") from None

    out = BytesIO()
    # Nothing is passed for exif, icc_profile or comments, so none are written.
    rgb.save(out, format="JPEG", quality=JPEG_QUALITY)
    return ProcessedImage(
        data=out.getvalue(),
        mime_type=PROCESSED_MIME_TYPE,
        width=rgb.width,
        height=rgb.height,
        source_sha256=source_sha256,
    )


class _Upload(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


async def read_upload(upload: _Upload, max_bytes: int) -> bytes:
    """Read an upload in bounded chunks. Stops as soon as the limit is exceeded."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError("payload_too_large")
        chunks.append(chunk)
    return b"".join(chunks)


class ImageProcessor:
    """Runs ``process_image`` in worker threads, at most ``max_concurrent`` at a time.

    A worker thread cannot be interrupted. When the awaiting request is cancelled, the job still
    finishes, so the slot is released only when the thread really ends. That keeps the number of
    running jobs bounded no matter how many requests are cancelled. At most ``max_waiting``
    further requests may queue for a slot, the rest are turned away as busy.
    """

    def __init__(
        self,
        max_concurrent: int = MAX_CONCURRENT_IMAGE_JOBS,
        max_waiting: int = MAX_WAITING_IMAGE_JOBS,
        *,
        function: Callable[[bytes, str | None, ImageLimits], ProcessedImage] = process_image,
    ) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_waiting = max_waiting
        self._function = function
        self._waiting = 0
        self._running = 0

    @property
    def running(self) -> int:
        return self._running

    @property
    def waiting(self) -> int:
        return self._waiting

    def _finished(self, future: "asyncio.Future[Any]") -> None:
        self._running -= 1
        self._semaphore.release()
        if not future.cancelled():
            future.exception()  # mark any error as retrieved: nobody is waiting for it any more

    async def process(
        self, raw: bytes, declared_mime: str | None, limits: ImageLimits
    ) -> ProcessedImage:
        if self._waiting >= self._max_waiting:
            raise AppError("service_busy")
        self._waiting += 1
        try:
            await self._semaphore.acquire()
        finally:
            self._waiting -= 1
        self._running += 1
        future = asyncio.ensure_future(
            asyncio.to_thread(self._function, raw, declared_mime, limits)
        )
        future.add_done_callback(self._finished)
        return await asyncio.shield(future)
