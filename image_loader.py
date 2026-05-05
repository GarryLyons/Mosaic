"""
image_loader.py — Source image scanning, loading, and color analysis.

Scans a folder for supported image types, produces tile-sized thumbnails,
and computes average RGB colors for mosaic matching.
"""

import os
import logging
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Callable

from PIL import Image

logger = logging.getLogger(__name__)

# Supported image file extensions (lowercase)
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass
class TileData:
    """Holds a processed source tile and its metadata."""
    path: str
    thumbnail: Image.Image
    avg_color: Tuple[int, int, int]


class ImageLoader:
    """
    Scans a directory for images, processes them into tiles of a given size,
    and computes average colors for mosaic matching.
    """

    def __init__(self, tile_size: Tuple[int, int] = (32, 32)):
        """
        Args:
            tile_size: (width, height) for each source tile thumbnail.
        """
        self.tile_size = tile_size
        self._cache: dict[str, TileData] = {}

    # --------------------------------------------------------------------- #
    #  Public API                                                             #
    # --------------------------------------------------------------------- #

    def scan_folder(self, folder_path: str) -> List[str]:
        """
        Return a sorted list of supported image file paths in *folder_path*.
        Searches recursively.
        """
        paths: List[str] = []
        for root, _dirs, files in os.walk(folder_path):
            for fname in files:
                ext = os.path.splitext(fname)[1].lower()
                if ext in SUPPORTED_EXTENSIONS:
                    paths.append(os.path.join(root, fname))
        paths.sort()
        return paths

    def load_tiles(
        self,
        image_paths: List[str],
        progress_callback: Optional[Callable[[int, int], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> List[TileData]:
        """
        Process each image path into a TileData (thumbnail + average color).

        Uses an internal cache keyed by (path, tile_size) so re-processing
        the same folder is fast.

        Args:
            image_paths: List of image file paths.
            progress_callback: Called with (current_index, total) after each image.
            cancel_check: Called before each image; return True to abort.

        Returns:
            List of successfully loaded TileData objects.
        """
        tiles: List[TileData] = []
        total = len(image_paths)

        for idx, path in enumerate(image_paths):
            # Check for cancellation
            if cancel_check and cancel_check():
                logger.info("Tile loading cancelled at %d/%d", idx, total)
                return tiles

            # Try cache first
            cache_key = (path, self.tile_size)
            if cache_key in self._cache:
                tiles.append(self._cache[cache_key])
            else:
                tile = self._process_single(path)
                if tile is not None:
                    self._cache[cache_key] = tile
                    tiles.append(tile)

            if progress_callback:
                progress_callback(idx + 1, total)

        return tiles

    def clear_cache(self) -> None:
        """Clear the internal thumbnail / color cache."""
        self._cache.clear()

    # --------------------------------------------------------------------- #
    #  Internals                                                              #
    # --------------------------------------------------------------------- #

    def _process_single(self, path: str) -> Optional[TileData]:
        """Load, crop to square, resize to tile_size, compute avg color."""
        try:
            img = Image.open(path)
            img = img.convert("RGB")

            # Center-crop to square
            img = self._center_crop_square(img)

            # Resize to tile dimensions
            img = img.resize(self.tile_size, Image.LANCZOS)

            avg = self._average_color(img)
            return TileData(path=path, thumbnail=img, avg_color=avg)

        except Exception as exc:
            logger.warning("Skipping unreadable image %s: %s", path, exc)
            return None

    @staticmethod
    def _center_crop_square(img: Image.Image) -> Image.Image:
        """Crop the largest centered square from an image."""
        w, h = img.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        return img.crop((left, top, left + side, top + side))

    @staticmethod
    def _average_color(img: Image.Image) -> Tuple[int, int, int]:
        """Return the (R, G, B) average of all pixels in *img*."""
        # Resize to 1×1 is the fastest way to get the average
        pixel = img.resize((1, 1), Image.LANCZOS).getpixel((0, 0))
        return (pixel[0], pixel[1], pixel[2])
