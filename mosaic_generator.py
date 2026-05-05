"""
mosaic_generator.py — Core mosaic generation logic.

Divides a target image into a grid, matches each cell to the best source
tile by color distance, and assembles the final mosaic.
"""

import math
import random
import logging
from dataclasses import dataclass
from typing import List, Tuple, Optional, Callable
from threading import Event

from PIL import Image, ImageChops, ImageEnhance

from image_loader import TileData

logger = logging.getLogger(__name__)


@dataclass
class MosaicSettings:
    """Configuration for mosaic generation."""
    tile_width: int = 32
    tile_height: int = 32
    output_width: int = 3000
    max_usages: int = 1
    overlay_strength: float = 0.0  # 0.0 = pure mosaic, 1.0 = pure original


class MosaicGenerator:
    """
    Generates a photo mosaic from a target image and a set of source tiles.

    Usage:
        gen = MosaicGenerator(settings)
        mosaic = gen.generate(target_img, source_tiles, ...)
    """

    def __init__(self, settings: MosaicSettings):
        self.settings = settings

    # --------------------------------------------------------------------- #
    #  Public API                                                             #
    # --------------------------------------------------------------------- #

    def generate(
        self,
        target: Image.Image,
        tiles: List[TileData],
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_event: Optional[Event] = None,
    ) -> Optional[Image.Image]:
        """
        Build the mosaic.

        Args:
            target: The target image (will be resized internally).
            tiles: Processed source tiles from ImageLoader.
            progress_callback: Called with (current, total, phase_label).
            cancel_event: Set this event to cancel generation.

        Returns:
            The final mosaic Image, or None if cancelled.
        """
        if not tiles:
            raise ValueError("No source tiles provided.")

        s = self.settings
        tw, th = s.tile_width, s.tile_height

        # ----- Resize target to output dimensions -----
        target_rgb = target.convert("RGB")
        target_w, target_h = target_rgb.size
        aspect = target_h / target_w

        if s.max_usages > 0:
            max_tiles = len(tiles) * s.max_usages
            ratio_rows_cols = aspect * (tw / th)
            
            cols = int(math.sqrt(max_tiles / ratio_rows_cols))
            rows = int(cols * ratio_rows_cols)
            
            cols = max(1, cols)
            rows = max(1, rows)
            
            while cols * rows > max_tiles:
                if cols > rows:
                    cols -= 1
                else:
                    rows -= 1
                    
            cols = max(1, cols)
            rows = max(1, rows)
            
            out_w = cols * tw
            out_h = rows * th
        else:
            out_w = s.output_width
            out_h = int(out_w * aspect)

            # Snap output dimensions to whole multiples of tile size
            cols = max(1, out_w // tw)
            rows = max(1, out_h // th)
            out_w = cols * tw
            out_h = rows * th

        target_resized = target_rgb.resize((out_w, out_h), Image.LANCZOS)
        total_cells = rows * cols

        logger.info(
            "Mosaic grid: %d cols × %d rows = %d cells  (output %d×%d)",
            cols, rows, total_cells, out_w, out_h,
        )

        # ----- Compute average color for every grid cell -----
        if progress_callback:
            progress_callback(0, total_cells, "Analysing target…")

        grid_colors: List[Tuple[int, int, int]] = []
        for row in range(rows):
            if cancel_event and cancel_event.is_set():
                return None
            for col in range(cols):
                x0, y0 = col * tw, row * th
                region = target_resized.crop((x0, y0, x0 + tw, y0 + th))
                avg = self._average_color(region)
                grid_colors.append(avg)

        # ----- Match each cell to a source tile -----
        if progress_callback:
            progress_callback(0, total_cells, "Matching tiles…")

        matches = self._match_tiles(
            grid_colors, tiles, cancel_event, progress_callback, total_cells
        )
        if matches is None:
            return None  # cancelled

        # ----- Assemble the mosaic -----
        if progress_callback:
            progress_callback(0, total_cells, "Assembling mosaic…")

        mosaic = Image.new("RGB", (out_w, out_h))
        for idx, tile_data in enumerate(matches):
            if cancel_event and cancel_event.is_set():
                return None
            col = idx % cols
            row = idx // cols
            x, y = col * tw, row * th

            # Resize tile thumbnail to exact tile size (should already be, but be safe)
            thumb = tile_data.thumbnail.resize((tw, th), Image.LANCZOS)
            mosaic.paste(thumb, (x, y))

            if progress_callback and idx % max(1, total_cells // 100) == 0:
                progress_callback(idx + 1, total_cells, "Assembling mosaic…")

        if progress_callback:
            progress_callback(total_cells, total_cells, "Assembling mosaic…")

        # ----- Optional overlay blend -----
        if s.overlay_strength > 0:
            if progress_callback:
                progress_callback(total_cells, total_cells, "Applying overlay…")
            mosaic = Image.blend(mosaic, target_resized, s.overlay_strength)

        return mosaic

    # --------------------------------------------------------------------- #
    #  Tile matching                                                          #
    # --------------------------------------------------------------------- #

    def _match_tiles(
        self,
        grid_colors: List[Tuple[int, int, int]],
        tiles: List[TileData],
        cancel_event: Optional[Event],
        progress_callback: Optional[Callable],
        total_cells: int,
    ) -> Optional[List[TileData]]:
        """
        For each grid cell, find the best-matching source tile.

        When reuse is disabled, each tile is removed from the pool after use.
        If the pool runs out, it is refilled (with a warning).
        """
        max_uses = self.settings.max_usages
        matches: List[TileData] = []

        # Build a mutable list of available tiles
        available = list(tiles)

        # Usage counter for repeat-limiting when reuse is on
        usage_count: dict[str, int] = {}

        for idx, target_color in enumerate(grid_colors):
            if cancel_event and cancel_event.is_set():
                return None

            if not available:
                raise ValueError(
                    f"Not enough unique source images. "
                    f"Grid requires {total_cells} images, but only {len(tiles)} were provided. "
                    "Please add more images, increase the tile size, or increase 'Max uses per image'."
                )

            best = self._find_best_match(target_color, available, usage_count)
            matches.append(best)

            uses = usage_count.get(best.path, 0) + 1
            usage_count[best.path] = uses
            if max_uses > 0 and uses >= max_uses:
                available.remove(best)

            if progress_callback and idx % max(1, total_cells // 100) == 0:
                progress_callback(idx + 1, total_cells, "Matching tiles…")

        return matches

    def _find_best_match(
        self,
        target_color: Tuple[int, int, int],
        available: List[TileData],
        usage_count: dict[str, int],
    ) -> TileData:
        """
        Return the tile from *available* whose average color is closest to
        *target_color* (Euclidean distance in RGB space).

        A small random jitter and usage penalty discourage excessive repetition
        when reuse is enabled.
        """
        best_tile = available[0]
        best_dist = float("inf")

        for tile in available:
            dist = self._color_distance(target_color, tile.avg_color)

            # Add a small usage penalty to spread variety
            uses = usage_count.get(tile.path, 0)
            dist += uses * 2.0

            # Tiny random jitter for variety among equally-close tiles
            dist += random.uniform(0, 1.5)

            if dist < best_dist:
                best_dist = dist
                best_tile = tile

        return best_tile

    # --------------------------------------------------------------------- #
    #  Helpers                                                                #
    # --------------------------------------------------------------------- #

    @staticmethod
    def _color_distance(
        c1: Tuple[int, int, int], c2: Tuple[int, int, int]
    ) -> float:
        """Euclidean distance between two RGB colours."""
        return math.sqrt(
            (c1[0] - c2[0]) ** 2 +
            (c1[1] - c2[1]) ** 2 +
            (c1[2] - c2[2]) ** 2
        )

    @staticmethod
    def _average_color(img: Image.Image) -> Tuple[int, int, int]:
        """Return the (R, G, B) average of all pixels in *img*."""
        pixel = img.resize((1, 1), Image.LANCZOS).getpixel((0, 0))
        return (pixel[0], pixel[1], pixel[2])
