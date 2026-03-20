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


class FigureLayout(Enum):
    """How figures are positioned relative to the question text."""
    CENTER = "center"       # Figure centred below question text (default)
    SIDE = "side"           # Figure floated to the right of question text


class SideOptionPlacement(Enum):
    """Where options appear when figure layout is SIDE."""
    UNDER_BOTH = "under_both"
    UNDER_QUESTION = "under_question"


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

    def to_pixel_coords(
        self, img_width: int, img_height: int, padding_pct: float = 0.0
    ) -> tuple[int, int, int, int]:
        """
        Convert normalized [0-1000] coordinates to pixel coordinates.

        Args:
            img_width: Source image width in pixels.
            img_height: Source image height in pixels.
            padding_pct: Extra padding as a fraction (e.g. 0.15 = 15% expansion
                         on each side). Helps capture content near bbox edges.

        Returns:
            (left, upper, right, lower) tuple for PIL crop.
        """
        left = self.xmin / 1000.0 * img_width
        upper = self.ymin / 1000.0 * img_height
        right = self.xmax / 1000.0 * img_width
        lower = self.ymax / 1000.0 * img_height

        # Apply padding
        if padding_pct > 0:
            box_w = right - left
            box_h = lower - upper
            pad_x = box_w * padding_pct
            pad_y = box_h * padding_pct
            left -= pad_x
            upper -= pad_y
            right += pad_x
            lower += pad_y

        # Clamp to image bounds and convert to int
        left = max(0, min(int(left), img_width - 1))
        upper = max(0, min(int(upper), img_height - 1))
        right = max(1, min(int(right), img_width))
        lower = max(1, min(int(lower), img_height))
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
        bbox: Bounding box from Gemini for this figure (None if added manually).
        image_path: Path to the cropped figure image on disk (set after cropping).
        caption: Optional caption or description.
    """
    bbox: Optional[BoundingBox] = None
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
        option_columns: How many columns to lay out options in (1/2/3/5).
        figure_layout: How figures are positioned (CENTER or SIDE).
        figure_width: Display width for figure images (pixels).
        option_image_height: Display height for image-type options (pixels).
        option_equation_scale: Scale for equation images in options (percent).
        side_option_placement: Placement of options for SIDE figure layout.
        source_image_path: Path to the original uploaded image.
        raw_json: The raw JSON response from Gemini for debugging.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    number: int = 0
    text: str = ""
    options: list[OptionItem] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    option_columns: int = 2
    figure_layout: FigureLayout = FigureLayout.CENTER
    figure_width: int = 350
    option_image_height: int = 60
    option_equation_scale: int = 100
    side_option_placement: SideOptionPlacement = SideOptionPlacement.UNDER_BOTH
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
            "side_option_placement": self.side_option_placement.value,
        }
