from __future__ import annotations

from typing import Final

PLATFORM_ADMIN: Final = "platform_admin"
TEACHER: Final = "teacher"
STUDENT: Final = "student"

ALL_ROLES: Final[tuple[str, ...]] = (PLATFORM_ADMIN, TEACHER, STUDENT)
