from __future__ import annotations

import secrets
import string

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import registry
from app.events.classroom_bus import classroom_bus
from app.models import (
    ClassroomParticipant,
    ClassroomSession,
    Conversation,
    ConversationParticipant,
    Course,
    CourseMember,
    Presentation,
    User,
)
from app.schemas.classroom import (
    ClassroomParticipantOut,
    ClassroomSessionOut,
)
from app.schemas.conversation import ConversationUpdate
from app.security.timeutil import utcnow
from app.services import conversation_service

_INVITE_ALPHABET = string.ascii_uppercase + string.digits
_DEFAULT_CLASSROOM_AGENTS = ["alex", "mia", "ethan"]


def generate_invite_code(length: int = 12) -> str:
    return "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(length))


async def _is_active_course_member(
    db: AsyncSession, course_id: str, user_id: str
) -> bool:
    row = (
        await db.execute(
            select(CourseMember).where(
                CourseMember.course_id == course_id,
                CourseMember.user_id == user_id,
                CourseMember.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return row is not None


async def get_session(db: AsyncSession, session_id: str) -> ClassroomSession:
    session = await db.get(ClassroomSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="课堂会话不存在")
    return session


async def _active_participants(
    db: AsyncSession, session_id: str
) -> list[tuple[ClassroomParticipant, User]]:
    stmt = (
        select(ClassroomParticipant, User)
        .join(User, User.id == ClassroomParticipant.user_id)
        .where(ClassroomParticipant.classroom_session_id == session_id)
        .where(ClassroomParticipant.left_at.is_(None))
        .order_by(ClassroomParticipant.joined_at)
    )
    return list((await db.execute(stmt)).all())


async def build_session_out(
    db: AsyncSession, session: ClassroomSession, user: User | None = None
) -> ClassroomSessionOut:
    presentation = await db.get(Presentation, session.presentation_id)
    if presentation is None:
        raise HTTPException(status_code=404, detail="课件不存在")
    rows = await _active_participants(db, session.id)
    participants = [
        ClassroomParticipantOut(
            user_id=user.id,
            name=user.name,
            role=participant.role,
            joined_at=participant.joined_at,
            last_seen_at=participant.last_seen_at,
            left_at=participant.left_at,
        )
        for participant, user in rows
    ]
    my_slide_index = next(
        (
            participant.current_slide_index
            for participant, row_user in rows
            if user is not None and row_user.id == user.id
        ),
        None,
    )
    conversation = (
        await db.get(Conversation, session.conversation_id)
        if session.conversation_id
        else None
    )
    return ClassroomSessionOut(
        id=session.id,
        course_id=session.course_id,
        presentation_id=session.presentation_id,
        title=session.title,
        invite_code=session.invite_code,
        status=session.status,
        navigation_mode=session.navigation_mode,
        current_slide_index=session.current_slide_index,
        my_slide_index=my_slide_index,
        slide_count=presentation.slide_count or 0,
        presentation_title=presentation.title,
        started_at=session.started_at,
        ended_at=session.ended_at,
        participants=participants,
        conversation_id=session.conversation_id,
        agent_ids=list(conversation.selected_agent_ids) if conversation else [],
    )


async def get_or_create_session_conversation(
    db: AsyncSession,
    session: ClassroomSession,
    agent_ids: list[str] | None = None,
) -> Conversation:
    """一个课堂会话 1:1 绑定一个讨论对话（默认 alex/mia/ethan），懒创建。

    agent_ids 为教师创建课堂时选定的 Agent 组合；课堂对话已存在时忽略该参数。
    """
    if session.conversation_id:
        existing = await db.get(Conversation, session.conversation_id)
        if existing is not None:
            return existing
    selected = registry.validate_participants(agent_ids or _DEFAULT_CLASSROOM_AGENTS)
    conversation = Conversation(
        title=session.title,
        selected_agent_ids=selected,
        course_id=session.course_id,
        classroom_session_id=session.id,
        created_by=session.teacher_id,
    )
    db.add(conversation)
    await db.flush()
    for agent_id in selected:
        db.add(
            ConversationParticipant(conversation_id=conversation.id, agent_id=agent_id)
        )
    session.conversation_id = conversation.id
    await db.commit()
    await db.refresh(conversation)
    return conversation


async def get_session_detail(
    db: AsyncSession, session: ClassroomSession, user: User
) -> ClassroomSessionOut:
    if not await _is_participant(db, session.id, user.id):
        # 历史课堂：结束后参与者都已离开，允许课堂教师与本课程成员回看。
        course = await db.get(Course, session.course_id)
        can_replay = session.status != "active" and (
            (course is not None and course.teacher_id == user.id)
            or await _is_active_course_member(db, session.course_id, user.id)
        )
        if not can_replay:
            raise HTTPException(status_code=403, detail="未加入该课堂")
    await get_or_create_session_conversation(db, session)
    return await build_session_out(db, session, user)


async def _is_participant(
    db: AsyncSession, session_id: str, user_id: str
) -> bool:
    row = (
        await db.execute(
            select(ClassroomParticipant).where(
                ClassroomParticipant.classroom_session_id == session_id,
                ClassroomParticipant.user_id == user_id,
                ClassroomParticipant.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return row is not None


async def _is_teacher_controller(
    db: AsyncSession, session: ClassroomSession, user: User
) -> bool:
    row = (
        await db.execute(
            select(ClassroomParticipant).where(
                ClassroomParticipant.classroom_session_id == session.id,
                ClassroomParticipant.user_id == user.id,
                ClassroomParticipant.role == "teacher",
                ClassroomParticipant.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return row is not None or session.teacher_id == user.id


async def create_session(
    db: AsyncSession,
    teacher: User,
    course_id: str,
    presentation_id: str,
    title: str | None,
    agent_ids: list[str] | None = None,
    navigation_mode: str | None = None,
) -> ClassroomSessionOut:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课程不存在")
    if course.teacher_id != teacher.id:
        raise HTTPException(status_code=403, detail="仅课程教师可创建实时课堂")

    presentation = (
        await db.execute(
            select(Presentation).where(
                Presentation.id == presentation_id,
                Presentation.course_id == course_id,
                Presentation.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if presentation is None:
        raise HTTPException(status_code=404, detail="课件不存在")
    if not presentation.slide_count or presentation.slide_count < 1:
        raise HTTPException(status_code=400, detail="课件尚未解析，无法开始课堂")

    selected_agents: list[str] | None = None
    if agent_ids is not None:
        try:
            selected_agents = registry.validate_participants(agent_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    invite_code = generate_invite_code()
    for _ in range(5):
        existing = (
            await db.execute(
                select(ClassroomSession).where(
                    ClassroomSession.invite_code == invite_code
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            break
        invite_code = generate_invite_code()

    session = ClassroomSession(
        school_id=course.school_id,
        course_id=course_id,
        teacher_id=teacher.id,
        presentation_id=presentation.id,
        title=title or f"{presentation.title} 实时课堂",
        invite_code=invite_code,
        status="active",
        navigation_mode=navigation_mode or "synchronized",
        started_at=utcnow(),
        current_slide_index=1,
    )
    db.add(session)
    await db.flush()
    db.add(
        ClassroomParticipant(
            classroom_session_id=session.id,
            user_id=teacher.id,
            role="teacher",
            joined_at=utcnow(),
            last_seen_at=utcnow(),
        )
    )
    await db.commit()
    await db.refresh(session)
    # 课堂创建时即确定 Agent 组合，学生进入后直接使用该组合。
    await get_or_create_session_conversation(db, session, selected_agents)
    await db.refresh(session)
    return await build_session_out(db, session, teacher)


async def list_sessions(
    db: AsyncSession,
    course_id: str,
    user: User,
    include_ended: bool = False,
) -> list[ClassroomSessionOut]:
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(status_code=404, detail="课程不存在")
    if course.teacher_id != user.id and not await _is_active_course_member(
        db, course_id, user.id
    ):
        raise HTTPException(status_code=403, detail="无权查看该课程课堂")
    stmt = select(ClassroomSession).where(ClassroomSession.course_id == course_id)
    if not include_ended:
        stmt = stmt.where(ClassroomSession.status == "active")
    stmt = stmt.order_by(ClassroomSession.started_at.desc())
    rows = list((await db.execute(stmt)).scalars().all())
    return [await build_session_out(db, s, user) for s in rows]


async def update_session_agents(
    db: AsyncSession,
    session: ClassroomSession,
    user: User,
    agent_ids: list[str],
) -> ClassroomSessionOut:
    """调整课堂 Agent 组合。仅课堂教师可操作，学生只读。"""
    if not await _is_teacher_controller(db, session, user):
        raise HTTPException(status_code=403, detail="仅课堂教师可调整 Agent 组合")
    conversation = await get_or_create_session_conversation(db, session)
    try:
        await conversation_service.update_conversation(
            db,
            conversation.id,
            ConversationUpdate(selected_agent_ids=agent_ids),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.refresh(session)
    return await build_session_out(db, session, user)


async def join_session(
    db: AsyncSession,
    user: User,
    invite_code: str | None,
    session_id: str | None,
) -> ClassroomSessionOut:
    if not invite_code and not session_id:
        raise HTTPException(
            status_code=400, detail="需要邀请码或课堂会话 ID"
        )

    if invite_code:
        session = (
            await db.execute(
                select(ClassroomSession).where(
                    ClassroomSession.invite_code == invite_code.strip().upper()
                )
            )
        ).scalar_one_or_none()
        if session is None:
            raise HTTPException(status_code=404, detail="邀请码无效")
    else:
        session = await get_session(db, session_id)  # type: ignore[arg-type]
        # 凭 session_id 直接加入仅限课程成员
        if not await _is_active_course_member(db, session.course_id, user.id):
            raise HTTPException(status_code=403, detail="需邀请码才能加入该课堂")

    await get_or_create_session_conversation(db, session)

    if await _is_participant(db, session.id, user.id):
        participant = (
            await db.execute(
                select(ClassroomParticipant).where(
                    ClassroomParticipant.classroom_session_id == session.id,
                    ClassroomParticipant.user_id == user.id,
                    ClassroomParticipant.left_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if participant is not None:
            participant.last_seen_at = utcnow()
            if (
                participant.role == "student"
                and participant.current_slide_index is None
            ):
                participant.current_slide_index = session.current_slide_index
            await db.commit()
        return await build_session_out(db, session, user)

    course = await db.get(Course, session.course_id)
    role = "teacher" if course and course.teacher_id == user.id else "student"
    db.add(
        ClassroomParticipant(
            classroom_session_id=session.id,
            user_id=user.id,
            role=role,
            # 自由翻页模式从教师当前页起步；同步模式下该值仅作记录。
            current_slide_index=session.current_slide_index if role == "student" else None,
            joined_at=utcnow(),
            last_seen_at=utcnow(),
        )
    )
    await db.commit()
    await classroom_bus.emit(
        db,
        session.id,
        "participant_joined",
        {"user_id": user.id, "name": user.name, "role": role},
    )
    return await build_session_out(db, session, user)


def _validate_slide_index(presentation: Presentation, slide_index: int) -> None:
    max_index = presentation.slide_count or 0
    if slide_index < 1 or slide_index > max_index:
        raise HTTPException(
            status_code=400,
            detail=f"页码超出范围（1-{max_index}）",
        )


async def change_slide(
    db: AsyncSession, session: ClassroomSession, user: User, slide_index: int
) -> ClassroomSessionOut:
    if not await _is_teacher_controller(db, session, user):
        raise HTTPException(status_code=403, detail="仅教师可翻页")
    presentation = await db.get(Presentation, session.presentation_id)
    if presentation is None:
        raise HTTPException(status_code=404, detail="课件不存在")
    _validate_slide_index(presentation, slide_index)
    session.current_slide_index = slide_index
    await db.commit()
    await classroom_bus.emit(
        db,
        session.id,
        "slide_change",
        {
            "slide_index": slide_index,
            "changed_by": user.id,
            "navigation_mode": session.navigation_mode,
        },
    )
    return await build_session_out(db, session, user)


async def change_reading_page(
    db: AsyncSession, session: ClassroomSession, user: User, slide_index: int
) -> ClassroomSessionOut:
    """学生修改自己的阅读页。仅自由翻页模式允许，且只能改自己。"""
    if session.navigation_mode != "independent":
        raise HTTPException(
            status_code=409, detail="实时同步模式下由教师控制课堂页码"
        )
    participant = (
        await db.execute(
            select(ClassroomParticipant).where(
                ClassroomParticipant.classroom_session_id == session.id,
                ClassroomParticipant.user_id == user.id,
                ClassroomParticipant.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if participant is None:
        raise HTTPException(status_code=403, detail="未加入该课堂")
    if participant.role != "student":
        raise HTTPException(status_code=403, detail="教师请使用课堂翻页")
    presentation = await db.get(Presentation, session.presentation_id)
    if presentation is None:
        raise HTTPException(status_code=404, detail="课件不存在")
    _validate_slide_index(presentation, slide_index)
    participant.current_slide_index = slide_index
    participant.last_seen_at = utcnow()
    await db.commit()
    await classroom_bus.emit(
        db,
        session.id,
        "reading_page_changed",
        {"user_id": user.id, "slide_index": slide_index},
    )
    return await build_session_out(db, session, user)


async def change_navigation_mode(
    db: AsyncSession, session: ClassroomSession, user: User, mode: str
) -> ClassroomSessionOut:
    """教师切换 PPT 翻页方式。切回同步时，学生统一回到教师当前页。"""
    if not await _is_teacher_controller(db, session, user):
        raise HTTPException(status_code=403, detail="仅教师可切换翻页方式")
    if mode not in {"synchronized", "independent"}:
        raise HTTPException(status_code=400, detail="不支持的翻页方式")
    if session.navigation_mode == mode:
        return await build_session_out(db, session, user)
    session.navigation_mode = mode
    await db.commit()
    await classroom_bus.emit(
        db,
        session.id,
        "navigation_mode_changed",
        {
            "navigation_mode": mode,
            "current_slide_index": session.current_slide_index,
            "changed_by": user.id,
        },
    )
    return await build_session_out(db, session, user)


async def leave_session(
    db: AsyncSession, session: ClassroomSession, user: User
) -> ClassroomSessionOut:
    participant = (
        await db.execute(
            select(ClassroomParticipant).where(
                ClassroomParticipant.classroom_session_id == session.id,
                ClassroomParticipant.user_id == user.id,
                ClassroomParticipant.left_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if participant is not None:
        participant.left_at = utcnow()
        await db.commit()
        await classroom_bus.emit(
            db,
            session.id,
            "participant_left",
            {"user_id": user.id, "name": user.name},
        )
    return await build_session_out(db, session, user)


async def end_session(
    db: AsyncSession, session: ClassroomSession, user: User
) -> ClassroomSessionOut:
    if not await _is_teacher_controller(db, session, user):
        raise HTTPException(status_code=403, detail="仅教师可结束课堂")
    session.status = "ended"
    session.ended_at = utcnow()
    active = (
        await db.execute(
            select(ClassroomParticipant).where(
                ClassroomParticipant.classroom_session_id == session.id,
                ClassroomParticipant.left_at.is_(None),
            )
        )
    ).scalars().all()
    for participant in active:
        participant.left_at = utcnow()
    await db.commit()
    await classroom_bus.emit(
        db,
        session.id,
        "session_ended",
        {"ended_by": user.id},
    )
    return await build_session_out(db, session, user)
