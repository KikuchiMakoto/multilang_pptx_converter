class PptxProcessingError(Exception):
    """Base error class for user-facing processing failures."""


class MissingJABlockError(PptxProcessingError):
    """Raised when a slide has no JA block in notes."""


class DictionaryFormatError(PptxProcessingError):
    """Raised when the JA dictionary format is invalid."""


class TranslationApiError(PptxProcessingError):
    """Raised when the OpenAI-compatible API call fails."""
