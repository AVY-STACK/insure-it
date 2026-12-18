"""Data uploads engine: feed definitions, safe readers, mapping, validation, Excel outputs, feed sources.

Pure Python; no database access. Public entry points are re-exported here."""

from app.modules.data_uploads.errors import (
    CorruptFileError,
    DataUploadError,
    LimitExceededError,
    MacroFileError,
    MappingError,
    TemplateOutdatedError,
    UnsafeEnvironmentError,
    UnsupportedFileTypeError,
)
from app.modules.data_uploads.exports import blank_template_xlsx, current_data_xlsx, error_report_xlsx
from app.modules.data_uploads.feeds import (
    FEEDS,
    ColumnDef,
    ColumnType,
    FeedDef,
    FeedName,
    columns_json,
    get_feed,
)
from app.modules.data_uploads.mapping import apply_mapping, suggest_mapping
from app.modules.data_uploads.readers import Limits, read_table
from app.modules.data_uploads.source import FeedSource, SapApiSource, UploadSource
from app.modules.data_uploads.validation import (
    Accepted,
    Rejected,
    Row,
    RowError,
    ValidationContext,
    validate,
    validate_upload,
)

__all__ = [
    "FEEDS", "Accepted", "ColumnDef", "ColumnType", "CorruptFileError", "DataUploadError", "FeedDef",
    "FeedName", "FeedSource", "LimitExceededError", "Limits", "MacroFileError", "MappingError", "Rejected",
    "Row", "RowError", "SapApiSource", "TemplateOutdatedError", "UnsafeEnvironmentError",
    "UnsupportedFileTypeError", "UploadSource", "ValidationContext", "apply_mapping", "blank_template_xlsx",
    "columns_json", "current_data_xlsx", "error_report_xlsx", "get_feed", "read_table", "suggest_mapping",
    "validate", "validate_upload",
]  # fmt: skip
