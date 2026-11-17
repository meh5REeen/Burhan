"""
Image preprocessing pipeline for document OCR.

Handles: deskewing, denoising, Sauvola binarization, CLAHE contrast
enhancement, DPI upscaling, and Pakistani stamp paper header cropping.

Key design decision: Uses Sauvola adaptive binarization instead of Otsu
because global Otsu destroys the delicate 1-pixel dots (nuqtas) that
distinguish Urdu characters (ب vs پ vs ت vs ٹ vs ث).
"""

import cv2
import numpy as np
from PIL import Image
from typing import Optional
from dataclasses import dataclass


@dataclass
class PreprocessingConfig:
    """Configuration for image preprocessing."""
    target_dpi: int = 300
    sauvola_window_size: int = 25
    sauvola_k: float = 0.2
    clahe_clip_limit: float = 2.0
    clahe_grid_size: tuple[int, int] = (8, 8)
    denoise_strength: int = 10
    stamp_header_crop_inches: float = 0.0  # 0 = no cropping
    enable_binarization: bool = False  # VLMs often work better with grayscale
    enable_deskew: bool = True
    enable_denoise: bool = True
    enable_clahe: bool = True


class ImagePreprocessor:
    """
    Preprocessing pipeline optimized for Pakistani legal documents.
    
    Handles stamp paper headers, thumb impressions, seal interference,
    and the delicate Nastaliq script nuqta preservation.
    """

    def __init__(self, config: Optional[PreprocessingConfig] = None):
        self.config = config or PreprocessingConfig()

    def preprocess(self, image: Image.Image, source_dpi: int = 0) -> Image.Image:
        """
        Run the full preprocessing pipeline.
        
        Args:
            image: Input PIL Image
            source_dpi: Original DPI if known (0 = unknown)
            
        Returns:
            Preprocessed PIL Image ready for OCR
        """
        # Convert PIL -> OpenCV (BGR)
        img = np.array(image)
        if len(img.shape) == 2:
            # Already grayscale
            gray = img
        else:
            # Convert to grayscale for processing
            gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)

        # Step 1: DPI upscaling (if source is low-res)
        if source_dpi > 0 and source_dpi < self.config.target_dpi:
            scale_factor = self.config.target_dpi / source_dpi
            gray = self._upscale(gray, scale_factor)

        # Step 2: Crop stamp paper header (if configured)
        if self.config.stamp_header_crop_inches > 0 and source_dpi > 0:
            gray = self._crop_stamp_header(gray, source_dpi)

        # Step 3: Deskew
        if self.config.enable_deskew:
            gray = self._deskew(gray)

        # Step 4: Denoise
        if self.config.enable_denoise:
            gray = self._denoise(gray)

        # Step 5: CLAHE contrast enhancement
        if self.config.enable_clahe:
            gray = self._apply_clahe(gray)

        # Step 6: Binarization (optional — VLMs often prefer grayscale)
        if self.config.enable_binarization:
            gray = self._sauvola_binarize(gray)

        # Convert back to PIL
        return Image.fromarray(gray)

    def _upscale(self, img: np.ndarray, scale_factor: float) -> np.ndarray:
        """Upscale image using bicubic interpolation."""
        new_w = int(img.shape[1] * scale_factor)
        new_h = int(img.shape[0] * scale_factor)
        return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)

    def _crop_stamp_header(self, img: np.ndarray, dpi: int) -> np.ndarray:
        """
        Crop the ornate government stamp paper header.
        
        Pakistani stamp papers have a 4.0-6.3 inch engraved header 
        (traditional) or e-stamp challan (modern) that should be excluded
        from OCR to avoid garbage text.
        """
        crop_pixels = int(self.config.stamp_header_crop_inches * dpi)
        if crop_pixels < img.shape[0]:
            return img[crop_pixels:, :]
        return img

    def _deskew(self, img: np.ndarray) -> np.ndarray:
        """
        Correct document skew using Hough line transform on margins.
        
        IMPORTANT: We detect skew from page margins/edges, NOT from text lines,
        because Nastaliq's natural 30-45° diagonal slope would be incorrectly
        "corrected" by text-line-based deskewing algorithms.
        """
        # Edge detection
        edges = cv2.Canny(img, 50, 150, apertureSize=3)

        # Detect long lines (likely page borders or ruled lines)
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180,
            threshold=100,
            minLineLength=img.shape[1] // 3,  # At least 1/3 page width
            maxLineGap=20
        )

        if lines is None or len(lines) == 0:
            return img

        # Calculate median angle of detected lines
        angles = []
        for line in lines:
            x1, y1, x2, y2 = line[0]
            angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            # Only consider near-horizontal lines (within ±15° of horizontal)
            if abs(angle) < 15:
                angles.append(angle)

        if not angles:
            return img

        median_angle = np.median(angles)

        # Skip tiny corrections (< 0.5°)
        if abs(median_angle) < 0.5:
            return img

        # Rotate to correct skew
        (h, w) = img.shape[:2]
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, median_angle, 1.0)
        rotated = cv2.warpAffine(
            img, rotation_matrix, (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE
        )
        return rotated

    def _denoise(self, img: np.ndarray) -> np.ndarray:
        """Remove noise while preserving thin strokes and dots."""
        return cv2.fastNlMeansDenoising(
            img,
            h=self.config.denoise_strength,
            templateWindowSize=7,
            searchWindowSize=21
        )

    def _apply_clahe(self, img: np.ndarray) -> np.ndarray:
        """
        Contrast Limited Adaptive Histogram Equalization.
        Enhances local contrast, especially useful for faded prints
        and scans with uneven lighting.
        """
        clahe = cv2.createCLAHE(
            clipLimit=self.config.clahe_clip_limit,
            tileGridSize=self.config.clahe_grid_size
        )
        return clahe.apply(img)

    def _sauvola_binarize(self, img: np.ndarray) -> np.ndarray:
        """
        Sauvola adaptive binarization — CRITICAL for Nastaliq.
        
        Unlike global Otsu which uses a single threshold for the entire page
        (destroying delicate nuqta dots), Sauvola evaluates local neighborhoods
        to preserve the tiny diacritical dots that distinguish:
        ب (1 dot below) vs پ (3 dots below) vs ت (2 dots above) vs ٹ (1 toya above)
        """
        window_size = self.config.sauvola_window_size
        k = self.config.sauvola_k

        # Ensure window size is odd
        if window_size % 2 == 0:
            window_size += 1

        # Compute local mean and standard deviation
        mean = cv2.blur(img.astype(np.float64), (window_size, window_size))
        mean_sq = cv2.blur(
            (img.astype(np.float64)) ** 2, (window_size, window_size)
        )
        std = np.sqrt(np.maximum(mean_sq - mean ** 2, 0))

        # Dynamic range of standard deviation
        R = 128.0  # Half the dynamic range for 8-bit images

        # Sauvola threshold: T(x,y) = mean * (1 + k * (std/R - 1))
        threshold = mean * (1.0 + k * (std / R - 1.0))

        # Apply threshold
        binary = np.where(img > threshold, 255, 0).astype(np.uint8)
        return binary

    def estimate_dpi(self, image: Image.Image) -> int:
        """
        Estimate the DPI of an image from its metadata.
        Returns 0 if DPI cannot be determined.
        """
        dpi_info = image.info.get("dpi")
        if dpi_info:
            # DPI is usually a tuple (x_dpi, y_dpi)
            if isinstance(dpi_info, tuple):
                return int(dpi_info[0])
            return int(dpi_info)
        return 0
