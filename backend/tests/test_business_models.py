from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models import (
    ClassroomSession,
    College,
    Course,
    CourseInvitation,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    LearningEvent,
    Major,
    Presentation,
    School,
    Slide,
    StoredFile,
    User,
)


def _setup(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'models.db'}")

    @event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):  # pragma: no cover - sqlite 测试开关
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)


def _hierarchy(session):
    school = School(name="测试大学", code="TEST-SCHOOL")
    session.add(school)
    session.flush()

    college = College(school_id=school.id, name="测试学院")
    session.add(college)
    session.flush()

    major = Major(
        school_id=school.id,
        college_id=college.id,
        name="测试专业",
        degree="经济学学士",
        duration_years=4,
    )
    session.add(major)
    session.flush()

    teacher = User(
        school_id=school.id,
        email="teacher@test.edu",
        name="测试教师",
        role="teacher",
        major_id=major.id,
    )
    student = User(
        school_id=school.id,
        email="student@test.edu",
        name="测试学生",
        role="student",
        major_id=major.id,
    )
    session.add_all([teacher, student])
    session.flush()

    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版培养方案",
        total_credits=175,
        duration_years=4,
    )
    session.add(version)
    session.flush()

    cc = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观经济学",
        category="discipline_basic",
        credits=2.5,
        suggested_term="2",
    )
    session.add(cc)
    session.flush()

    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=cc.id,
        teacher_id=teacher.id,
        name="微观经济学",
        term="2024-2025-1",
        class_name="1 班",
    )
    session.add(course)
    session.flush()

    return {
        "school_id": school.id,
        "major_id": major.id,
        "teacher_id": teacher.id,
        "student_id": student.id,
        "version_id": version.id,
        "curriculum_course_id": cc.id,
        "course_id": course.id,
    }


def _file_and_presentation(session, data):
    stored = StoredFile(
        school_id=data["school_id"],
        course_id=data["course_id"],
        owner_id=data["teacher_id"],
        purpose="presentation",
        original_name="第1讲.pptx",
        storage_key="uploads/test/lesson1.pptx",
        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        size_bytes=1024,
        sha256="a" * 64,
    )
    session.add(stored)
    session.flush()
    presentation = Presentation(
        school_id=data["school_id"],
        course_id=data["course_id"],
        file_id=stored.id,
        title="第1讲",
        uploaded_by=data["teacher_id"],
        slide_count=2,
    )
    session.add(presentation)
    session.flush()
    return stored, presentation


def test_business_hierarchy_crud(tmp_path: Path) -> None:
    engine, maker = _setup(tmp_path)
    try:
        with maker() as session:
            data = _hierarchy(session)
            session.commit()

            course = session.execute(
                select(Course).where(Course.id == data["course_id"])
            ).scalar_one()
            assert course.curriculum_version_id == data["version_id"]
            assert course.teacher_id == data["teacher_id"]

            event = LearningEvent(
                school_id=data["school_id"],
                student_id=data["student_id"],
                course_id=course.id,
                event_type="question",
                source="system",
                occurred_at=datetime.now(timezone.utc),
                evidence={"message": "什么是边际效用"},
            )
            session.add(event)
            session.commit()
            assert event.id is not None
            assert isinstance(event.evidence, dict)

            _, presentation = _file_and_presentation(session, data)
            classroom = ClassroomSession(
                school_id=data["school_id"],
                course_id=course.id,
                teacher_id=data["teacher_id"],
                presentation_id=presentation.id,
                title="第一堂课",
                invite_code="BIZMODEL01",
            )
            session.add(classroom)
            session.commit()
            assert classroom.current_slide_index == 1
    finally:
        engine.dispose()


def test_course_member_unique_and_fk(tmp_path: Path) -> None:
    engine, maker = _setup(tmp_path)
    try:
        with maker() as session:
            data = _hierarchy(session)
            session.add(
                CourseMember(
                    course_id=data["course_id"], user_id=data["student_id"]
                )
            )
            session.commit()

            session.add(
                CourseMember(
                    course_id=data["course_id"], user_id=data["student_id"]
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            session.add(
                CourseMember(course_id="missing-course", user_id=data["student_id"])
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_invitation_constraints(tmp_path: Path) -> None:
    engine, maker = _setup(tmp_path)
    try:
        with maker() as session:
            data = _hierarchy(session)
            base = {
                "course_id": data["course_id"],
                "code_hash": "hash-1",
                "code_prefix": "ABC",
                "expires_at": datetime.now(timezone.utc) + timedelta(days=7),
                "created_by": data["teacher_id"],
            }
            session.add(CourseInvitation(**base))
            session.commit()

            session.add(
                CourseInvitation(**{**base, "code_hash": "hash-2", "valid_days": 31})
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            session.add(
                CourseInvitation(**{**base, "code_hash": "hash-3", "max_uses": 501})
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            session.add(CourseInvitation(**{**base, "code_hash": "hash-1"}))
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_slide_unique_and_cascade(tmp_path: Path) -> None:
    engine, maker = _setup(tmp_path)
    try:
        with maker() as session:
            data = _hierarchy(session)
            _, presentation = _file_and_presentation(session, data)
            presentation_id = presentation.id
            session.add_all(
                [
                    Slide(presentation_id=presentation_id, slide_index=1, title="封面"),
                    Slide(presentation_id=presentation_id, slide_index=2, title="目录"),
                ]
            )
            session.commit()

            session.add(
                Slide(presentation_id=presentation_id, slide_index=1, title="重复")
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            session.delete(session.get(Presentation, presentation_id))
            session.commit()
            count = session.execute(
                select(func.count())
                .select_from(Slide)
                .where(Slide.presentation_id == presentation_id)
            ).scalar_one()
            assert count == 0
    finally:
        engine.dispose()


def test_course_offering_and_curriculum_unique(tmp_path: Path) -> None:
    engine, maker = _setup(tmp_path)
    try:
        with maker() as session:
            data = _hierarchy(session)
            session.add(
                Course(
                    school_id=data["school_id"],
                    major_id=data["major_id"],
                    curriculum_version_id=data["version_id"],
                    curriculum_course_id=data["curriculum_course_id"],
                    teacher_id=data["teacher_id"],
                    name="微观经济学",
                    term="2024-2025-1",
                    class_name="1 班",
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            session.add(
                CurriculumVersion(
                    school_id=data["school_id"],
                    major_id=data["major_id"],
                    version_code="2024",
                    title="重复版本",
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_learning_event_supports_optional_links(tmp_path: Path) -> None:
    engine, maker = _setup(tmp_path)
    try:
        with maker() as session:
            data = _hierarchy(session)
            event = LearningEvent(
                school_id=data["school_id"],
                student_id=data["student_id"],
                course_id=data["course_id"],
                event_type="feedback",
                source="user",
                occurred_at=datetime.now(timezone.utc),
                evidence={"rating": 4},
                knowledge_point_id="future-knowledge-point",
                message_id=None,
            )
            session.add(event)
            session.commit()
            assert event.id is not None
            assert event.knowledge_point_id == "future-knowledge-point"
    finally:
        engine.dispose()
