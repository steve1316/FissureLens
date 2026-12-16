"""Find and read text with PP-OCRv5 on the CPU.

The two model files in `api/models/` come from RapidOCR 3.10.1 and are Apache-2.0. Their paths are given to the library, so it never downloads any.
The version is pinned because PP-OCRv6, the library's default, reads these titles worse.
"""

import os
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image
from PIL import ImageDraw
from rapidocr import LangRec
from rapidocr import ModelType
from rapidocr import OCRVersion
from rapidocr import RapidOCR

from api.layout.fit import Box

MODEL_DIR = Path(__file__).resolve().parent.parent / "models"
DETECTION_MODEL = "ch_PP-OCRv5_det_mobile.onnx"
RECOGNITION_MODEL = "en_PP-OCRv5_rec_mobile.onnx"

# Detection input width in pixels. Larger strips are shrunk to it to stay fast. Smaller ones are enlarged to it, or small titles are missed.
DETECTION_SIDE = 960
# Line height in pixels that the recognition model was trained on.
READ_HEIGHT = 48
# Threads per model. The library's default is one per core. That was 30% slower while other programs were busy, and used four times the CPU.
THREADS = 4


class Strip(NamedTuple):
    """The title strip cut out of the game window."""

    # Rows, columns, then blue, green and red.
    pixels: np.ndarray
    # Where the strip's top left corner is in the window.
    left: int
    top: int


class Line(NamedTuple):
    """One line of text that was read."""

    # Empty when nothing was readable.
    text: str
    # How sure the model is, 0 to 1.
    score: float


def resize(pixels: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize a picture smoothly.

    Args:
        pixels: The picture.
        width: New width in pixels.
        height: New height in pixels.

    Returns:
        The resized picture.
    """
    return np.asarray(Image.fromarray(pixels).resize((width, height), Image.Resampling.BICUBIC))


class OcrEngine:
    """Text detection and recognition. Keep one for the whole run, because loading the models is slow."""

    def __init__(self, model_dir: Path = MODEL_DIR) -> None:
        """Set up the models. They load on first use, so call `warm_up` before the first real screen.

        Args:
            model_dir: Folder that holds the two model files.
        """
        self._ocr = RapidOCR(
            params={
                "Global.log_level": "error",
                "EngineConfig.onnxruntime.intra_op_num_threads": min(THREADS, os.cpu_count() or 1),
                "Det.model_path": str(model_dir / DETECTION_MODEL),
                "Det.ocr_version": OCRVersion.PPOCRV5,
                "Det.model_type": ModelType.MOBILE,
                "Det.limit_type": "max",
                "Det.limit_side_len": DETECTION_SIDE,
                "Rec.model_path": str(model_dir / RECOGNITION_MODEL),
                "Rec.ocr_version": OCRVersion.PPOCRV5,
                "Rec.model_type": ModelType.MOBILE,
                "Rec.lang_type": LangRec.EN,
            }
        )

    def find_boxes(self, strip: Strip) -> list[Box]:
        """Find where there is text. One title can come back as several boxes, one per word.

        Args:
            strip: The title strip.

        Returns:
            The boxes in window pixels, in no useful order.
        """
        height, width = strip.pixels.shape[:2]
        grow = max(1.0, DETECTION_SIDE / width)
        pixels = resize(strip.pixels, round(width * grow), round(height * grow)) if grow > 1 else strip.pixels
        corners = self._ocr(pixels, use_det=True, use_cls=False, use_rec=False).boxes
        if corners is None:
            return []
        found = [np.asarray(box) / grow + (strip.left, strip.top) for box in corners]
        return [Box(float(box[:, 0].min()), float(box[:, 1].min()), float(box[:, 0].max()), float(box[:, 1].max())) for box in found]

    def read_lines(self, crops: list[np.ndarray]) -> list[Line]:
        """Read one line of text from each picture.

        Args:
            crops: Pictures of single lines, `READ_HEIGHT` pixels tall.

        Returns:
            One line per picture, in the same order.
        """
        if not crops:
            return []
        result = self._ocr.recognize_txt(crops)
        return [Line(text, float(score)) for text, score in zip(result.txts, result.scores, strict=True)]

    def warm_up(self) -> None:
        """Load both models and read made-up titles twice, so the first real screen is as fast as the later ones."""
        picture = Image.new("RGB", (DETECTION_SIDE, 100))
        draw = ImageDraw.Draw(picture)
        for slot in range(4):
            draw.text((slot * 240 + 20, 30), "Warm Up Prime\nBlueprint", "white", font_size=24)
        strip = Strip(np.asarray(picture), 0, 0)
        for _ in range(2):
            self.find_boxes(strip)
            self.read_lines([resize(strip.pixels[28:58, slot * 240 : slot * 240 + 220], width, READ_HEIGHT) for slot in range(4) for width in (200, 350)])
