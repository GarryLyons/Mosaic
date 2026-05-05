"""
exporter.py — Save / export the finished mosaic image.
"""

import os
import logging
from PIL import Image

logger = logging.getLogger(__name__)


def save_mosaic(
    image: Image.Image,
    path: str,
    jpeg_quality: int = 95,
) -> None:
    """
    Save *image* to *path*.

    The format is inferred from the file extension:
      .png  → PNG (lossless)
      .jpg / .jpeg → JPEG (quality = *jpeg_quality*)

    Raises:
        ValueError: If the extension is unsupported.
        OSError: If the file cannot be written.
    """
    ext = os.path.splitext(path)[1].lower()

    if ext == ".png":
        image.save(path, format="PNG")
    elif ext in (".jpg", ".jpeg"):
        # JPEG does not support alpha; ensure RGB mode
        if image.mode != "RGB":
            image = image.convert("RGB")
        image.save(path, format="JPEG", quality=jpeg_quality)
    else:
        raise ValueError(
            f"Unsupported file format '{ext}'. Use .png, .jpg, or .jpeg."
        )

    logger.info("Mosaic saved to %s (%dx%d)", path, image.width, image.height)
