from locator.core.errors import InvalidInputError, NotFoundError


class JobNotFoundError(NotFoundError):
    code = "job_not_found"


class UnsupportedMediaError(InvalidInputError):
    code = "unsupported_media"


class UploadTooLargeError(InvalidInputError):
    code = "upload_too_large"
