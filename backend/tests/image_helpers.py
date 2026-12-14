"""Synthetic images for tests. Everything is generated in memory."""

from io import BytesIO
from pathlib import Path

from PIL import Image

IMAGES_DIR = Path(__file__).parent / "ai" / "eval" / "images"


def encode(image: Image.Image, fmt: str, **options) -> bytes:
    out = BytesIO()
    image.save(out, format=fmt, **options)
    return out.getvalue()


def sample(size=(64, 48), color=(200, 30, 30), mode="RGB") -> Image.Image:
    return Image.new(mode, size, color)


def jpeg_bytes(size=(64, 48), **options) -> bytes:
    return encode(sample(size), "JPEG", **options)


def png_bytes(size=(64, 48), mode="RGB", color=(200, 30, 30)) -> bytes:
    return encode(sample(size, color, mode), "PNG")


def webp_bytes(size=(64, 48)) -> bytes:
    return encode(sample(size), "WEBP")


def png_header_only(width: int, height: int) -> bytes:
    """A PNG whose header claims a huge size. No pixel data: only the header is ever read."""
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IEND", b"")


def animated_png() -> bytes:
    frames = [sample((16, 16), (i * 60, 0, 0)) for i in range(3)]
    return encode(frames[0], "PNG", save_all=True, append_images=frames[1:], duration=50, loop=0)


def animated_webp() -> bytes:
    frames = [sample((16, 16), (i * 60, 0, 0)) for i in range(3)]
    return encode(frames[0], "WEBP", save_all=True, append_images=frames[1:], duration=50)


def animated_gif_as_png_declared() -> bytes:
    frames = [sample((16, 16), (i * 60, 0, 0)) for i in range(3)]
    return encode(frames[0], "GIF", save_all=True, append_images=frames[1:], duration=50)


def fixture_bytes(name: str) -> bytes:
    return (IMAGES_DIR / name).read_bytes()
