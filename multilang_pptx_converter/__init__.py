"""Multilingual PPTX note augmentation package."""

from .config import GenerationMode, TargetLanguage
from .processor import process_pptx

__all__ = ["GenerationMode", "TargetLanguage", "process_pptx"]
