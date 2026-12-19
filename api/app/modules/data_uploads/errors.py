"""Typed errors. Messages are safe to show to users: they never echo file contents."""


class DataUploadError(Exception):
    code = "data_upload_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnsafeEnvironmentError(DataUploadError):
    code = "unsafe_environment"


class UnsupportedFileTypeError(DataUploadError):
    code = "unsupported_file_type"


class MacroFileError(DataUploadError):
    code = "macro_file"


class CorruptFileError(DataUploadError):
    code = "corrupt_file"


class LimitExceededError(DataUploadError):
    code = "limit_exceeded"

    def __init__(self, limit: str, message: str) -> None:
        super().__init__(message)
        self.limit = limit


class MappingError(DataUploadError):
    code = "mapping_error"

    def __init__(self, code: str, message: str, fields: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.code = code
        self.fields = fields


class TemplateOutdatedError(DataUploadError):
    code = "template_outdated"

    def __init__(self, uploaded: int, current: int) -> None:
        super().__init__(
            f"This file uses template version {uploaded} but version {current} is current. "
            "Download the new template and copy your data into it."
        )
        self.uploaded = uploaded
        self.current = current
