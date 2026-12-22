from typing import Annotated

from fastapi import Depends, HTTPException

from app.api.auth import CsrfHeader, CurrentIdentity, Identity, verify_csrf


def require_student(identity: CurrentIdentity) -> Identity:
    if identity.user.role != "student":
        raise HTTPException(403, "A student account is required.")
    return identity


Student = Annotated[Identity, Depends(require_student)]


def require_student_write(student: Student, csrf: CsrfHeader = None) -> Identity:
    verify_csrf(student, csrf)
    return student


StudentWrite = Annotated[Identity, Depends(require_student_write)]
