"""课程设计讨论上下文（第 10 轮）。

教师工作空间的「课程设计讨论」与普通课堂对话不同：
- 参与者是 1–3 个 Agent，围绕课程目标、课时安排、难点与活动设计展开；
- 服务端在每次任务启动时装配真实课程数据（课程、培养方案条目、课件、测评、学情摘要），
  以系统上下文的形式注入，避免前端拼装或模型臆造；
- 块内显式声明对话对象是课程负责人，让 Mia 进入教师协作视角（见 mia.md 第十节）。
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import registry
from app.models import Assessment, AssessmentResult, Conversation, Course, CurriculumCourse, Presentation
from app.security.timeutil import utcnow
from app.services.teacher_workspace import build_course_learning_summary

MAX_PRESENTATIONS = 8
MAX_ASSESSMENTS = 5


async def build_course_design_context(
    db: AsyncSession, conversation: Conversation
) -> dict | None:
    if not conversation.course_id:
        return None
    course = await db.get(Course, conversation.course_id)
    if course is None or course.deleted_at is not None:
        return None

    curriculum = await db.get(CurriculumCourse, course.curriculum_course_id)
    presentations = list(
        (
            await db.execute(
                select(Presentation)
                .where(
                    Presentation.course_id == course.id,
                    Presentation.deleted_at.is_(None),
                )
                .order_by(Presentation.created_at.desc())
                .limit(MAX_PRESENTATIONS)
            )
        )
        .scalars()
        .all()
    )
    assessment_rows = list(
        (
            await db.execute(
                select(Assessment, func.count(AssessmentResult.id))
                .outerjoin(
                    AssessmentResult,
                    AssessmentResult.assessment_id == Assessment.id,
                )
                .where(Assessment.course_id == course.id)
                .group_by(Assessment.id)
                .order_by(Assessment.created_at.desc())
                .limit(MAX_ASSESSMENTS)
            )
        ).all()
    )
    learning = await build_course_learning_summary(
        db, course, teacher_id=conversation.created_by or course.teacher_id, days=30
    )

    participants = []
    for agent_id in conversation.selected_agent_ids:
        try:
            profile = registry.get(agent_id)
        except KeyError:
            participants.append({"id": agent_id, "name": agent_id, "role_label": ""})
            continue
        participants.append(
            {
                "id": agent_id,
                "name": profile.name,
                "role_label": profile.role_label,
            }
        )

    return {
        "course": {
            "id": course.id,
            "name": course.name,
            "term": course.term,
            "class_name": course.class_name,
            "status": course.status,
            "description": course.description,
        },
        "curriculum": (
            {
                "name": curriculum.name,
                "category": curriculum.category,
                "credits": (
                    float(curriculum.credits)
                    if curriculum.credits is not None
                    else None
                ),
                "total_hours": curriculum.total_hours,
                "suggested_term": curriculum.suggested_term,
            }
            if curriculum is not None
            else None
        ),
        "presentations": [
            {
                "title": row.title,
                "slide_count": int(row.slide_count or 0),
                "status": row.status,
            }
            for row in presentations
        ],
        "assessments": [
            {
                "title": row.title,
                "type": row.type,
                "status": row.status,
                "submitted_count": int(submitted),
                "member_count": learning["member_count"],
            }
            for row, submitted in assessment_rows
        ],
        "learning": learning,
        "participants": participants,
        "snapshot_at": utcnow().isoformat(),
    }


def render_design_context_block(ctx: dict) -> str:
    course = ctx["course"]
    lines = ["【课程设计上下文】"]
    lines.append(
        "对话对象：本课程负责人（教师）。若你是 Mia，请切换到教师协作视角："
        "以教师视角核对来源与页码，给出可追溯的素材清单，标记难点时说明依据；"
        "不得虚构学生表现数据，教学建议只给框架与可核对素材。"
        "这仍是助教工作，不因此获得任何固定专业身份。"
    )
    lines.append(
        "课程：{name}（{term} · {class_name}），状态 {status}；课程 ID：{course_id}（调用学情工具时作为 course_id）".format(
            name=course["name"],
            term=course["term"],
            class_name=course.get("class_name") or "未设置班级",
            status=course["status"],
            course_id=course["id"],
        )
    )
    if course.get("description"):
        lines.append(f"课程简介：{course['description'][:200]}")
    curriculum = ctx.get("curriculum")
    if curriculum:
        credits = (
            f"{curriculum['credits']:g} 学分"
            if curriculum.get("credits") is not None
            else "学分未确认"
        )
        hours = (
            f"{curriculum['total_hours']} 学时"
            if curriculum.get("total_hours") is not None
            else "学时未确认"
        )
        lines.append(
            "培养方案条目：{name}｜{category}｜{credits}｜{hours}｜建议学期 {term}".format(
                name=curriculum["name"],
                category=curriculum["category"],
                credits=credits,
                hours=hours,
                term=curriculum.get("suggested_term") or "未标注",
            )
        )
    else:
        lines.append("培养方案条目：（未找到，相关判断需说明依据缺失）")

    lines.append(f"课程成员：{ctx['learning']['member_count']} 人")
    lines.append("")
    lines.append("已上传课件：")
    if ctx["presentations"]:
        for item in ctx["presentations"]:
            lines.append(
                f"- 《{item['title']}》 {item['slide_count']} 页（状态 {item['status']}）"
            )
    else:
        lines.append("（尚未上传课件）")
    lines.append("")
    lines.append("测评与成绩录入：")
    if ctx["assessments"]:
        for item in ctx["assessments"]:
            lines.append(
                "- {title}（{type}，状态 {status}）：已录入 {submitted}/{member} 人".format(
                    title=item["title"],
                    type=item["type"],
                    status=item["status"],
                    submitted=item["submitted_count"],
                    member=item["member_count"],
                )
            )
    else:
        lines.append("（尚未创建测评）")
    lines.append("")

    learning = ctx["learning"]
    if learning["data_insufficient"]:
        lines.append("学情摘要（近 30 天）：暂无足够学习数据，不得推算趋势或补齐统计。")
    else:
        ratio = learning.get("avg_assessment_ratio")
        ratio_text = f"{round(ratio * 100)}%" if ratio is not None else "暂无客观得分"
        lines.append(
            "学情摘要（近 30 天）：学习事件 {events} 条，活跃学生 {students} 人，"
            "测评平均得分率 {ratio}。".format(
                events=learning["total_events"],
                students=learning["active_student_count"],
                ratio=ratio_text,
            )
        )
    lines.append("数据边界：上述数字均由后端确定性统计；提问次数不代表掌握程度，模型推断未使用。")
    if ctx["participants"]:
        names = "、".join(
            f"{item['name']}（{item['role_label']}）" if item["role_label"] else item["name"]
            for item in ctx["participants"]
        )
        lines.append(f"本轮设计讨论参与者：{names}。")
    lines.append(f"上下文快照时间：{ctx['snapshot_at']}")
    return "\n".join(lines)
