from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ClassroomSessionCreate(BaseModel):
    presentation_id: str
    title: str | None = None
    # 课堂 Agent 组合：由教师创建课堂时指定；不传时使用后端默认组合。
    agent_ids: list[str] | None = None
    # PPT 翻页方式：默认实时同步（教师控制共享页码）。
    navigation_mode: Literal["synchronized", "independent"] | None = None


class NavigationModeIn(BaseModel):
    mode: Literal["synchronized", "independent"]


class ReadingPageIn(BaseModel):
    slide_index: int = Field(ge=1)


class ClassroomAgentsUpdate(BaseModel):
    agent_ids: list[str]


class ClassroomJoinIn(BaseModel):
    invite_code: str | None = None
    session_id: str | None = None


class SlideChangeIn(BaseModel):
    slide_index: int = Field(ge=1)


class ClassroomParticipantOut(BaseModel):
    user_id: str
    name: str
    role: str
    joined_at: datetime | None = None
    last_seen_at: datetime | None = None
    left_at: datetime | None = None


class ClassroomSessionOut(BaseModel):
    id: str
    course_id: str
    presentation_id: str
    title: str
    invite_code: str
    status: str
    navigation_mode: str = "synchronized"
    current_slide_index: int
    # 当前登录用户自己的阅读页（学生 / 自由翻页模式）；教师或未设置时为空。
    my_slide_index: int | None = None
    slide_count: int
    presentation_title: str
    started_at: datetime | None = None
    ended_at: datetime | None = None
    deleted_at: datetime | None = None
    participants: list[ClassroomParticipantOut]
    conversation_id: str | None = None
    # 课堂绑定的 Agent 组合（取自课堂对话的参与者，学生只读）。
    agent_ids: list[str] = []
