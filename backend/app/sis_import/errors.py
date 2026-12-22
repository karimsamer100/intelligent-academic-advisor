"""Client-safe errors for the SIS import.  Messages never quote the paste."""

from __future__ import annotations

from app.core.exceptions import AppError


class SisPasteInvalidError(AppError):
    status_code = 422
    code = "SIS_PASTE_INVALID"
    message = "The pasted text is not a recognizable SIS profile page."


class SisProgramUnsupportedError(AppError):
    status_code = 422
    code = "SIS_PROGRAM_UNSUPPORTED"
    message = "The study plan in the pasted text is not supported."


class SisIdentityMismatchError(AppError):
    status_code = 422
    code = "SIS_IDENTITY_MISMATCH"
    message = "The pasted profile does not belong to the signed-in account."


class SisPasteTooLargeError(AppError):
    status_code = 413
    code = "PAYLOAD_TOO_LARGE"
    message = "The pasted text is too large."


class StudentRecordNotFoundError(AppError):
    status_code = 404
    code = "STUDENT_RECORD_NOT_FOUND"
    message = "No imported student record was found."


class PlanCoursesInvalidError(AppError):
    status_code = 422
    code = "PLAN_COURSES_INVALID"
    message = "The plan has an unknown, repeated or malformed course code."


class CurrentCoursesInvalidError(AppError):
    status_code = 422
    code = "CURRENT_COURSES_INVALID"
    message = "The list has an unknown, repeated or already passed course."


class RecordStoreUnavailableError(AppError):
    status_code = 503
    code = "RECORD_STORE_UNAVAILABLE"
    message = "The student record store is unavailable."
