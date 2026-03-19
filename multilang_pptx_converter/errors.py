class PptxProcessingError(Exception):
    """Base error class for user-facing processing failures."""


class MissingJABlockError(PptxProcessingError):
    """Raised when a slide has no JP source block in notes."""


class DictionaryFormatError(PptxProcessingError):
    """Raised when the JP reading dictionary format is invalid."""


class GlossaryFormatError(PptxProcessingError):
    """Raised when the JP->EN glossary format is invalid."""


class TranslationApiError(PptxProcessingError):
    """Raised when the OpenAI-compatible API call fails."""


class ProcessingCancelledError(PptxProcessingError):
    """Raised when a running batch process is cancelled by user action."""
