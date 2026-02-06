"""
Data model for a single exam question and its options.

Each question extracted from Gemini is represented as a Question object
containing the question text, options A-E, optional figures, and metadata.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class OptionType(Enum):
    """Whether an answer option is plain text (possibly with LaTeX) or an image."""
    TEXT = "text"
    IMAGE = "image"


@dataclass
class BoundingBox:
    """
    Normalized bounding box as returned by Gemini (0-1000 scale).

    Attributes:
        ymin: Top edge (0-1000)
        xmin: Left edge (0-1000)
        ymax: Bottom edge (0-1000)
        xmax: Right edge (0-1000)
    """
    ymin: float
    xmin: float
    ymax: float
    xmax: float

    def to_pixel_coords(self, img_width: int, img_height: int) -> tuple[int, int, int, int]:
        """
        Convert normalized [0-1000] coordinates to pixel coordinates.

        Returns:
            (left, upper, right, lower) tuple for PIL crop.
        """
        left = int(self.xmin / 1000.0 * img_width)
        upper = int(self.ymin / 1000.0 * img_height)
        right = int(self.xmax / 1000.0 * img_width)
        lower = int(self.ymax / 1000.0 * img_height)
        # Clamp to image bounds
        left = max(0, min(left, img_width))
        upper = max(0, min(upper, img_height))
        right = max(0, min(right, img_width))
        lower = max(0, min(lower, img_height))
        return (left, upper, right, lower)

    @classmethod
    def from_list(cls, coords: list[float]) -> BoundingBox:
        """Create from [ymin, xmin, ymax, xmax] list."""
        if len(coords) != 4:
            raise ValueError(f"Expected 4 coordinates, got {len(coords)}")
        return cls(ymin=coords[0], xmin=coords[1], ymax=coords[2], xmax=coords[3])


@dataclass
class OptionItem:
    """
    A single answer option (A through E).

    Attributes:
        label: The option letter (A, B, C, D, E)
        option_type: TEXT or IMAGE
        text: The option text (may contain inline LaTeX like $...$). Empty if IMAGE type.
        image_path: Path to the cropped option image on disk. None if TEXT type.
        bbox: Original bounding box from Gemini if this option was an image.
    """
    label: str
    option_type: OptionType = OptionType.TEXT
    text: str = ""
    image_path: Optional[Path] = None
    bbox: Optional[BoundingBox] = None


@dataclass
class Figure:
    """
    An embedded figure or diagram within a question.

    Attributes:
        bbox: Bounding box from Gemini for this figure.
        image_path: Path to the cropped figure image on disk (set after cropping).
        caption: Optional caption or description.
    """
    bbox: BoundingBox
    image_path: Optional[Path] = None
    caption: str = ""


@dataclass
class Question:
    """
    Complete representation of a single exam question.

    Attributes:
        id: Unique identifier for this question.
        number: Question number in the paper (1-indexed).
        text: The question text, possibly containing inline LaTeX ($...$).
        options: List of 5 OptionItems (A-E).
        figures: List of Figure objects embedded in the question.
        source_image_path: Path to the original uploaded image.
        raw_json: The raw JSON response from Gemini for debugging.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    number: int = 0
    text: str = ""
    options: list[OptionItem] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    source_image_path: Optional[Path] = None
    raw_json: Optional[dict] = None

    def get_option(self, label: str) -> Optional[OptionItem]:
        """Get an option by its label (A-E)."""
        for opt in self.options:
            if opt.label.upper() == label.upper():
                return opt
        return None

    def is_complete(self) -> bool:
        """Check if the question has text and at least 2 options."""
        return bool(self.text) and len(self.options) >= 2

    def to_dict(self) -> dict:
        """Serialize to dictionary for debugging or saving."""
        return {
            "id": self.id,
            "number": self.number,
            "text": self.text,
            "options": [
                {
                    "label": o.label,
                    "type": o.option_type.value,
                    "text": o.text,
                    "image_path": str(o.image_path) if o.image_path else None,
                }
                for o in self.options
            ],
            "figures": [
                {
                    "caption": f.caption,
                    "image_path": str(f.image_path) if f.image_path else None,
                }
                for f in self.figures
            ],
        }
