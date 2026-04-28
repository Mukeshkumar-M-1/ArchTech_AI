"""
Production-Grade Requirement Extraction — Image Preprocessor
============================================================
Pre-processing pipeline for scanned PDF pages before OCR:
  1. Grayscale conversion
  2. Noise removal (Gaussian blur + median filter)
  3. Deskew (Hough transform or projection profile)
  4. Binarization (adaptive threshold)
  5. Border removal

Dependencies: Pillow, numpy, scipy (optional for advanced deskew)
"""

import logging
import math
from typing import Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

try:
    from PIL import Image, ImageFilter, ImageOps
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    logger.warning("Pillow not installed. Image preprocessing disabled.")


def preprocess_for_ocr(image: Image.Image) -> Image.Image:
    """
    Full preprocessing pipeline for a single page image.
    Returns a cleaned, deskewed, binarized image ready for Tesseract.
    """
    if not PIL_AVAILABLE:
        return image

    img = image.convert("L")  # Grayscale
    img = remove_noise(img)
    img = deskew(img)
    img = adaptive_binarize(img)
    img = remove_borders(img)
    return img


def remove_noise(image: Image.Image) -> Image.Image:
    """Apply median filter to remove salt-and-pepper noise."""
    if not PIL_AVAILABLE:
        return image
    # Median filter is excellent for document noise
    return image.filter(ImageFilter.MedianFilter(size=3))


def deskew(image: Image.Image, max_skew: float = 10.0) -> Image.Image:
    """
    Detect and correct skew angle using projection profile method.
    Falls back to no deskew if calculation fails.
    """
    if not PIL_AVAILABLE:
        return image

    try:
        # Convert to numpy array
        arr = np.array(image)

        # Binarize for deskew calculation
        binary = (arr < 128).astype(np.uint8)

        # Calculate projection profile for different angles
        angles = np.linspace(-max_skew, max_skew, 41)
        scores = []

        for angle in angles:
            rotated = _rotate_binary(binary, angle)
            # Score = variance of row sums (peaks at text lines)
            row_sums = rotated.sum(axis=1)
            score = np.var(row_sums)
            scores.append(score)

        best_angle = angles[np.argmax(scores)]

        if abs(best_angle) < 0.5:
            return image  # Nearly straight, skip rotation

        logger.debug("Deskewing by %.2f degrees", best_angle)
        return image.rotate(best_angle, resample=Image.BICUBIC, expand=True, fillcolor=255)

    except Exception as exc:
        logger.warning("Deskew failed: %s", exc)
        return image


def _rotate_binary(binary: np.ndarray, angle: float) -> np.ndarray:
    """Rotate binary image array by given angle (degrees)."""
    if not PIL_AVAILABLE:
        return binary
    img = Image.fromarray((binary * 255).astype(np.uint8))
    rotated = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
    return np.array(rotated) < 128


def adaptive_binarize(image: Image.Image, block_size: int = 15, c: int = 10) -> Image.Image:
    """
    Adaptive thresholding (Sauvola-like) for uneven lighting.
    Uses integral image for efficiency.
    """
    if not PIL_AVAILABLE:
        return image

    arr = np.array(image, dtype=np.float32)
    h, w = arr.shape

    # Simple adaptive: local mean threshold
    pad = block_size // 2
    padded = np.pad(arr, pad, mode="edge")

    # Use integral image for fast mean calculation
    integral = padded.cumsum(axis=0).cumsum(axis=1)

    result = np.zeros_like(arr, dtype=np.uint8)
    for y in range(h):
        for x in range(w):
            y1, x1 = y, x
            y2, x2 = y + block_size, x + block_size
            # Clamp to padded bounds
            y1p, x1p = y1, x1
            y2p, x2p = min(y2 + 2 * pad, integral.shape[0] - 1), min(x2 + 2 * pad, integral.shape[1] - 1)

            # Mean in window
            total = integral[y2p, x2p] - integral[y1p, x2p] - integral[y2p, x1p] + integral[y1p, x1p]
            count = (y2p - y1p) * (x2p - x1p)
            mean = total / count if count > 0 else 128

            result[y, x] = 0 if arr[y, x] < mean - c else 255

    return Image.fromarray(result, mode="L")


def remove_borders(image: Image.Image, border_threshold: int = 245) -> Image.Image:
    """Remove white borders around scanned pages."""
    if not PIL_AVAILABLE:
        return image

    arr = np.array(image)
    h, w = arr.shape

    # Find content boundaries
    row_means = arr.mean(axis=1)
    col_means = arr.mean(axis=0)

    top = next((i for i, m in enumerate(row_means) if m < border_threshold), 0)
    bottom = next((i for i in range(h - 1, -1, -1) if row_means[i] < border_threshold), h - 1)
    left = next((i for i, m in enumerate(col_means) if m < border_threshold), 0)
    right = next((i for i in range(w - 1, -1, -1) if col_means[i] < border_threshold), w - 1)

    # Add small padding
    padding = 10
    top = max(0, top - padding)
    left = max(0, left - padding)
    bottom = min(h - 1, bottom + padding)
    right = min(w - 1, right + padding)

    if bottom <= top or right <= left:
        return image

    return image.crop((left, top, right, bottom))


def enhance_contrast(image: Image.Image) -> Image.Image:
    """Apply contrast stretching for faded scans."""
    if not PIL_AVAILABLE:
        return image
    arr = np.array(image)
    p2, p98 = np.percentile(arr, (2, 98))
    if p98 > p2:
        arr = np.clip((arr - p2) / (p98 - p2) * 255, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, mode="L")
    return image