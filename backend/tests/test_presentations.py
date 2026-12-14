from __future__ import annotations

import asyncio
import io
import subprocess
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from lxml import etree
from pptx import Presentation as PptxBuilder
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import MSO_ANCHOR
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import (
    ClassroomSession,
    College,
    Course,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    Major,
    Presentation as PresentationRecord,
    School,
    StoredFile,
    User,
)
from app.security.passwords import hash_password
from app.services import presentation_renderer
from app.services.presentation_parser import PresentationParseError, parse_pptx
from app.services.presentation_renderer import RenderError
from app.services.presentation_service import resolve_storage_path

PASSWORD = "Present#2026"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _png(color: str = "2f6fed", size: tuple[int, int] = (120, 80)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, f"#{color}").save(buffer, format="PNG")
    return buffer.getvalue()


def _save(builder: PptxBuilder) -> bytes:
    buffer = io.BytesIO()
    builder.save(buffer)
    return buffer.getvalue()


def _bullet(paragraph, char: str = "•") -> None:
    properties = paragraph._p.get_or_add_pPr()
    bullet = etree.SubElement(properties, qn("a:buChar"))
    bullet.set("char", char)


def build_text_pptx() -> bytes:
    builder = PptxBuilder()
    for index, (title, points) in enumerate(
        [
            ("第一页 需求", ["需求定律", "价格上升"]),
            ("第二页 供给", ["供给曲线", "成本变化"]),
            ("第三页 均衡", ["市场均衡", "福利分析"]),
        ]
    ):
        slide = builder.slides.add_slide(builder.slide_layouts[1])
        slide.shapes.title.text = title
        body = slide.placeholders[1].text_frame
        body.clear()
        for point_index, point in enumerate(points):
            paragraph = body.paragraphs[0] if point_index == 0 else body.add_paragraph()
            paragraph.text = point
            paragraph.level = point_index
            _bullet(paragraph)
        slide.notes_slide.notes_text_frame.text = f"第 {index + 1} 页演讲备注"
    return _save(builder)


def build_rich_pptx() -> bytes:
    builder = PptxBuilder()
    slide = builder.slides.add_slide(builder.slide_layouts[6])
    title = slide.shapes.add_textbox(Inches(0.6), Inches(0.3), Inches(9), Inches(0.6))
    title.text_frame.text = "第一页 图文、图表与表格"
    slide.shapes.add_picture(io.BytesIO(_png()), Inches(0.7), Inches(1.3), Inches(2.2), Inches(1.5))
    chart_data = ChartData()
    chart_data.categories = ["一季度", "二季度"]
    chart_data.add_series("需求量", (12, 18))
    slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(3.4), Inches(1.2), Inches(4.8), Inches(2.6), chart_data,
    )
    table = slide.shapes.add_table(2, 2, Inches(0.8), Inches(3.5), Inches(3.8), Inches(1.3)).table
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "需求量"
    table.cell(1, 1).text = "18"
    slide.notes_slide.notes_text_frame.text = "图表只验证识别与渲染，不做语义理解"

    second = builder.slides.add_slide(builder.slide_layouts[1])
    second.shapes.title.text = "第二页 表格结论"
    second.placeholders[1].text_frame.text = "图表数据仅用于生成验收材料"
    return _save(builder)


def _append_native_math(slide) -> None:
    box = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(8.5), Inches(1.2))
    box.text_frame.text = "积分公式：∫₀¹ x² dx = 1/3"
    math_xml = """
    <mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
      xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main"
      xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <mc:Choice Requires="a14"><a14:m><m:oMathPara><m:oMath>
        <m:r><m:t>x^2</m:t></m:r>
      </m:oMath></m:oMathPara></a14:m></mc:Choice>
      <mc:Fallback><a:p><a:r><a:t>x^2</a:t></a:r></a:p></mc:Fallback>
    </mc:AlternateContent>
    """
    box.text_frame._txBody.append(parse_xml(math_xml))


def build_formula_pptx() -> bytes:
    builder = PptxBuilder()
    slide = builder.slides.add_slide(builder.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = RGBColor(245, 247, 251)
    title = slide.shapes.add_textbox(Inches(0.5), Inches(0.25), Inches(9), Inches(0.7))
    title.text_frame.text = "第一页 公式与复杂排版"
    title.text_frame.paragraphs[0].font.size = Pt(28)
    _append_native_math(slide)
    for index, text in enumerate(["f(x) = ax² + bx + c", "E = mc²", "∑ i = n(n+1)/2"]):
        box = slide.shapes.add_textbox(
            Inches(0.8 + index * 2.7), Inches(3.1), Inches(2.4), Inches(0.8)
        )
        box.text_frame.text = text
        box.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        box.rotation = index * 3
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor(220, 231, 245)
    slide.notes_slide.notes_text_frame.text = "公式语义不在本轮解析范围内"

    second = builder.slides.add_slide(builder.slide_layouts[1])
    second.shapes.title.text = "第二页 公式说明"
    second.placeholders[1].text_frame.text = "静态页面应可读；公式结构标记 unsupported"
    return _save(builder)


def _seed(session) -> dict[str, str]:
    school = School(name="课件测试大学", code="PRESENTATION-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="经济学")
    session.add(major)
    session.flush()
    password_hash = hash_password(PASSWORD)

    def user(email: str, role: str) -> User:
        row = User(
            school_id=school.id,
            major_id=major.id,
            email=email,
            password_hash=password_hash,
            name=email.split("@")[0],
            role=role,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    admin = user("admin@ppt.test", "platform_admin")
    teacher = user("teacher@ppt.test", "teacher")
    other = user("other@ppt.test", "teacher")
    student = user("student@ppt.test", "student")
    outsider = user("outsider@ppt.test", "student")
    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版培养方案",
        status="published",
        created_by=admin.id,
    )
    session.add(version)
    session.flush()
    curriculum_course = CurriculumCourse(
        curriculum_version_id=version.id,
        name="宏观经济学",
        category="discipline_basic",
        status="confirmed",
    )
    session.add(curriculum_course)
    session.flush()
    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=curriculum_course.id,
        teacher_id=teacher.id,
        name="宏观经济学",
        term="2026-2027-1",
        class_name="课件班",
        status="active",
    )
    session.add(course)
    session.flush()
    session.add(CourseMember(course_id=course.id, user_id=student.id))
    session.commit()
    return {
        "course_id": course.id,
        "teacher_id": teacher.id,
        "student_id": student.id,
        "outsider_id": outsider.id,
    }


@pytest.fixture()
def presentation_env(tmp_path: Path, monkeypatch) -> Iterator[dict]:
    monkeypatch.setattr(settings, "upload_root", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "presentation_render_work_root", str(tmp_path / "jobs"))
    path = tmp_path / "presentations.db"
    sync_engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(sync_engine, "connect")
    def _fk(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(sync_engine)
    with sessionmaker(bind=sync_engine, expire_on_commit=False)() as session:
        ids = _seed(session)
    sync_engine.dispose()
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def override():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = override
    client = TestClient(app)
    try:
        yield {"client": client, "session_factory": session_factory, **ids}
    finally:
        client.close()
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def _login(client: TestClient, email: str) -> None:
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text


def _upload(client: TestClient, course_id: str, content: bytes | None = None, name: str = "课件.pptx") -> dict:
    response = client.post(
        f"/api/courses/{course_id}/presentations",
        files={"file": (name, content or build_text_pptx(), PPTX_MIME)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_three_pptx_structures_and_slide_order() -> None:
    text = parse_pptx(build_text_pptx())
    assert [slide.title for slide in text.slides] == [
        "第一页 需求", "第二页 供给", "第三页 均衡"
    ]
    assert text.slides[0].notes == "第 1 页演讲备注"
    assert any(block["type"] == "list" for block in text.slides[0].blocks)
    assert all("position" in block for block in text.slides[0].blocks)

    rich = parse_pptx(build_rich_pptx())
    first = rich.slides[0]
    table = next(block for block in first.blocks if block["type"] == "table")
    assert table["rows"][1] == ["需求量", "18"]
    chart = next(block for block in first.blocks if block["type"] == "chart")
    assert chart["status"] == "unsupported"
    image = next(block for block in first.blocks if block["type"] == "image")
    assert image["status"] == "extracted" and image["size_bytes"] > 0
    assert len(first.assets) == 1

    formula = parse_pptx(build_formula_pptx())
    formula_block = next(
        block for block in formula.slides[0].blocks if block["type"] == "formula"
    )
    assert formula_block["status"] == "unsupported"
    assert "不解析公式语义" in formula_block["reason"]
    assert formula.slides[0].text_content and "∫₀¹" in formula.slides[0].text_content


def test_upload_detail_assets_and_authorized_download(presentation_env) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    uploaded = _upload(client, presentation_env["course_id"], build_rich_pptx(), "图文.pptx")
    assert uploaded["status"] == "ready" and uploaded["render_status"] == "pending"
    detail_response = client.get(f"/api/presentations/{uploaded['id']}")
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert [slide["slide_index"] for slide in detail["slides"]] == [1, 2]
    assert client.get(detail["slides"][0]["image_url"]).status_code == 409
    asset_response = client.get(
        f"/api/presentations/{uploaded['id']}/slides/1/assets/0"
    )
    assert asset_response.status_code == 200 and asset_response.content.startswith(b"\x89PNG")
    downloaded = client.get(f"/api/presentations/{uploaded['id']}/download")
    assert downloaded.status_code == 200 and downloaded.content.startswith(b"PK")

    client.post("/api/auth/logout")
    _login(client, "student@ppt.test")
    assert client.get(f"/api/presentations/{uploaded['id']}").status_code == 200
    assert client.get(f"/api/presentations/{uploaded['id']}/download").status_code == 200
    assert client.post(f"/api/presentations/{uploaded['id']}/render").status_code == 403


def test_upload_rejects_unsafe_invalid_and_oversized(presentation_env, monkeypatch) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    course_id = presentation_env["course_id"]
    wrong_type = client.post(
        f"/api/courses/{course_id}/presentations",
        files={"file": ("课件.pdf", build_text_pptx(), "application/pdf")},
    )
    assert wrong_type.status_code == 422
    corrupt = client.post(
        f"/api/courses/{course_id}/presentations",
        files={"file": ("损坏.pptx", b"not-a-zip", PPTX_MIME)},
    )
    assert corrupt.status_code == 422
    encrypted = client.post(
        f"/api/courses/{course_id}/presentations",
        files={"file": ("加密.pptx", bytes.fromhex("d0cf11e0a1b11ae1") + b"x", PPTX_MIME)},
    )
    assert encrypted.status_code == 422 and "加密" in encrypted.text

    source = io.BytesIO(build_text_pptx())
    unsafe_buffer = io.BytesIO()
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(unsafe_buffer, "w") as changed:
        for entry in original.infolist():
            changed.writestr(entry, original.read(entry.filename))
        changed.writestr("../evil.txt", "unsafe")
    unsafe = client.post(
        f"/api/courses/{course_id}/presentations",
        files={"file": ("穿越.pptx", unsafe_buffer.getvalue(), PPTX_MIME)},
    )
    assert unsafe.status_code == 422 and "路径" in unsafe.text

    monkeypatch.setattr(settings, "presentation_max_upload_bytes", 32)
    too_large = client.post(
        f"/api/courses/{course_id}/presentations",
        files={"file": ("过大.pptx", build_text_pptx(), PPTX_MIME)},
    )
    assert too_large.status_code == 413
    with pytest.raises(PresentationParseError, match="页上限"):
        parse_pptx(build_text_pptx(), max_slides=2)


def test_presentation_permission_matrix(presentation_env) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    uploaded = _upload(client, presentation_env["course_id"])
    client.post("/api/auth/logout")

    _login(client, "other@ppt.test")
    for method, path in [
        ("get", f"/api/courses/{presentation_env['course_id']}/presentations"),
        ("get", f"/api/presentations/{uploaded['id']}"),
        ("get", f"/api/presentations/{uploaded['id']}/download"),
        ("delete", f"/api/presentations/{uploaded['id']}"),
        ("post", f"/api/presentations/{uploaded['id']}/render"),
    ]:
        response = getattr(client, method)(path)
        assert response.status_code == 403, (method, path, response.text)
    client.post("/api/auth/logout")

    _login(client, "outsider@ppt.test")
    assert client.get(f"/api/presentations/{uploaded['id']}").status_code == 404
    assert client.get(f"/api/presentations/{uploaded['id']}/download").status_code == 404
    client.post("/api/auth/logout")

    _login(client, "admin@ppt.test")
    assert client.get(f"/api/presentations/{uploaded['id']}").status_code == 403
    client.post("/api/auth/logout")
    assert client.get(f"/api/presentations/{uploaded['id']}").status_code == 401


def test_replace_delete_and_original_retention(presentation_env) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    first = _upload(client, presentation_env["course_id"], name="第一版.pptx")
    replaced = client.post(
        f"/api/presentations/{first['id']}/replace",
        files={"file": ("第二版.pptx", build_text_pptx(), PPTX_MIME)},
    )
    assert replaced.status_code == 200, replaced.text
    second = replaced.json()
    assert second["version"] == 2
    assert client.get(f"/api/presentations/{first['id']}").status_code == 404
    assert len(client.get(f"/api/courses/{presentation_env['course_id']}/presentations").json()) == 1

    async def inspect():
        async with presentation_env["session_factory"]() as session:
            old = await session.get(PresentationRecord, first["id"])
            assert old.replaced_by_id == second["id"]
            old_file = await session.get(StoredFile, old.file_id)
            new = await session.get(PresentationRecord, second["id"])
            new_file = await session.get(StoredFile, new.file_id)
            return (
                resolve_storage_path(old_file.storage_key),
                resolve_storage_path(new_file.storage_key),
            )

    old_path, new_path = asyncio.run(inspect())
    assert old_path.is_file() and new_path.is_file()
    deleted = client.delete(f"/api/presentations/{second['id']}")
    assert deleted.status_code == 200 and deleted.json()["original_retained"] is True
    assert client.get(f"/api/presentations/{second['id']}").status_code == 404
    assert old_path.is_file() and new_path.is_file()


def test_live_classroom_blocks_delete(presentation_env) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    uploaded = _upload(client, presentation_env["course_id"])

    async def add_live():
        async with presentation_env["session_factory"]() as session:
            session.add(
                ClassroomSession(
                    school_id=(await session.get(Course, presentation_env["course_id"])).school_id,
                    course_id=presentation_env["course_id"],
                    teacher_id=presentation_env["teacher_id"],
                    presentation_id=uploaded["id"],
                    title="进行中的课堂",
                    invite_code="LIVEBLOCK01",
                    # 真实进行中课堂状态为 active（P1-4 修复了 delete 守卫错查 "live"）
                    status="active",
                )
            )
            await session.commit()

    asyncio.run(add_live())
    response = client.delete(f"/api/presentations/{uploaded['id']}")
    assert response.status_code == 409


def _fake_rendered_pages(slide_count: int):
    def run(work_dir: Path, _container_name: str) -> None:
        for index in range(1, slide_count + 1):
            (work_dir / "output" / f"slide-{index}.png").write_bytes(_png(size=(320, 180)))
    return run


def test_render_success_images_and_job_audit(presentation_env, monkeypatch) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    uploaded = _upload(client, presentation_env["course_id"])
    monkeypatch.setattr(
        presentation_renderer, "_run_container", _fake_rendered_pages(uploaded["slide_count"])
    )
    rendered = client.post(f"/api/presentations/{uploaded['id']}/render")
    assert rendered.status_code == 200, rendered.text
    detail = rendered.json()
    assert detail["render_status"] == "ready"
    assert detail["latest_render_job"]["status"] == "succeeded"
    assert detail["latest_render_job"]["page_count"] == 3
    assert detail["latest_render_job"]["output_bytes"] > 0
    for slide in detail["slides"]:
        assert slide["image_status"] == "ready"
        response = client.get(slide["image_url"])
        assert response.status_code == 200 and response.content.startswith(b"\x89PNG")
    assert list(settings.presentation_render_work_root_path.iterdir()) == []


def test_render_timeout_and_output_limit_clean_work_dirs(presentation_env, monkeypatch) -> None:
    client = presentation_env["client"]
    _login(client, "teacher@ppt.test")
    uploaded = _upload(client, presentation_env["course_id"])

    def timeout(_work_dir: Path, _container_name: str) -> None:
        raise RenderError("LibreOffice 渲染超时，容器已终止", code="timeout")

    monkeypatch.setattr(presentation_renderer, "_run_container", timeout)
    timed_out = client.post(f"/api/presentations/{uploaded['id']}/render").json()
    assert timed_out["render_status"] == "failed"
    assert timed_out["latest_render_job"]["status"] == "timeout"
    assert list(settings.presentation_render_work_root_path.iterdir()) == []

    monkeypatch.setattr(
        presentation_renderer, "_run_container", _fake_rendered_pages(uploaded["slide_count"])
    )
    monkeypatch.setattr(settings, "presentation_render_output_max_bytes", 1)
    exceeded = client.post(f"/api/presentations/{uploaded['id']}/render").json()
    assert exceeded["latest_render_job"]["error_code"] == "invalid_output"
    assert exceeded["latest_render_job"]["attempt"] == 2
    assert list(settings.presentation_render_work_root_path.iterdir()) == []


def test_docker_timeout_forces_container_removal(tmp_path: Path, monkeypatch) -> None:
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        if command[1] == "run":
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(presentation_renderer.subprocess, "run", run)
    with pytest.raises(RenderError, match="超时"):
        presentation_renderer._run_container(tmp_path, "render-test")
    assert calls[1][:3] == ["docker", "rm", "-f"]
    assert calls[1][3] == "render-test"
