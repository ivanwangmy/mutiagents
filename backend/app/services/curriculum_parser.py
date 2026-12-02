"""培养方案原件解析（PDF / DOCX / XLSX）。

设计原则：
1. 只从原件中提取真实存在的信息，识别不到的字段留空并标记 uncertain_fields；
2. 不根据课程名称推测类别或先修关系，先修关系只有在原件先修列可匹配时才建立；
3. 解析结果一律进入“待确认”，必须经管理员人工确认后才能发布。
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.core.config import settings

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")
NUM_TOKEN = re.compile(r"\d+(?:\.\d+)?(?:-\d+)?")
COURSE_CODE_RE = re.compile(r"\b\d{6,}\b")
DEPT_RE = re.compile(r"^[\u4e00-\u9fff]{1,14}(学院|学部|系|部|中心)\s*")
SPACES_RE = re.compile(r"[ \t\u3000]+")

CATEGORY_LABELS = {
    "public_basic": "公共基础课程",
    "discipline_basic": "学科基础课程",
    "specialty_required": "专业核心课程",
    "specialty_elective": "专业选修课程",
    "personalized": "个性课程",
    "practice": "实践课程",
    "unclassified": "未分类（待确认）",
}

CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("practice", ("集中性实践", "实践教学", "实习", "实训", "课程设计", "毕业设计", "毕业论文", "军训", "军事技能")),
    ("specialty_elective", ("专业选修", "专业任选", "专业限选", "专业拓展", "选修课程", "选修课")),
    ("specialty_required", ("专业核心", "专业必修", "专业基础", "专业课")),
    ("discipline_basic", ("学科基础", "学科大类", "学科基础课")),
    ("public_basic", ("通识教育", "公共基础", "公共必修", "公共课", "通识课")),
    ("personalized", ("个性课程", "个性化")),
]

CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("public_basic", ("公共基础", "通识", "公共必修", "公共课")),
    ("discipline_basic", ("学科基础", "学科大类")),
    ("specialty_required", ("专业核心", "专业必修", "专业基础")),
    ("specialty_elective", ("专业选修", "专业任选", "专业限选", "选修")),
    ("practice", ("实践", "实习", "实训", "实验", "课程设计", "毕业设计", "毕业论文")),
    ("personalized", ("个性", "个性化")),
]

HEADER_KEYWORDS = ("课程名称", "课程名", "课程编号", "学分", "学时", "开课学期", "建议修读学期", "先修")

SKIP_LINE_KEYWORDS = (
    "小计",
    "小 计",
    "合计",
    "subtotal",
    "total",
    "备注",
    "注：",
    "说明",
    "开课单位",
    "课程编号",
    "课程名称",
    "课程性质",
    "学时分配",
    "建议修读学期",
    "先修课程",
    "学分 crs",
    "course title",
    "course number",
    "course college",
    "including",
    "prerequisite",
)

SECTION_PATTERNS: list[tuple[str, str]] = [
    (r"（一）\s*通识教育必修", "public_basic"),
    (r"（二）\s*通识教育选修", "public_basic"),
    (r"（三）\s*学科基础", "discipline_basic"),
    (r"（四）\s*专业必修", "specialty_required"),
    (r"（五）\s*专业选修", "specialty_elective"),
    (r"（六）\s*个性课程", "personalized"),
    (r"（七）\s*集中性实践", "practice"),
]


class CurriculumParseError(ValueError):
    """原件无法解析（损坏、加密、格式不支持等）。"""


@dataclass
class ParsedCourse:
    name: str
    category: str = "unclassified"
    course_code: str | None = None
    credits: Decimal | None = None
    total_hours: int | None = None
    theory_hours: int | None = None
    lab_hours: int | None = None
    computer_hours: int | None = None
    practice_hours: int | None = None
    suggested_term: str | None = None
    description: str | None = None
    prerequisites: list[str] = field(default_factory=list)
    uncertain_fields: list[str] = field(default_factory=list)
    source_page: int | None = None
    source_evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedCurriculum:
    major_name: str | None = None
    objectives: str | None = None
    graduation_requirements: str | None = None
    total_credits: Decimal | None = None
    duration_years: int | None = None
    degree: str | None = None
    courses: list[ParsedCourse] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def normalize_name(value: str) -> str:
    """课程名匹配用规范化：去空白、统一括号、去掉标点。"""
    text = (value or "").strip().lower()
    text = text.replace("（", "(").replace("）", ")")
    text = re.sub(r"[\s\u3000·,，、;；:：.。()（）\-—_/\\]+", "", text)
    return text


def parse_category(text: str | None) -> str:
    raw = (text or "").strip()
    if not raw:
        return "unclassified"
    lowered = raw.lower()
    for category, keywords in CATEGORY_KEYWORDS:
        for keyword in keywords:
            if keyword in raw or keyword in lowered:
                return category
    return "unclassified"


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip()
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        number = Decimal(match.group())
    except InvalidOperation:
        return None
    if number <= 0 or number > 60:
        return None
    return number


def _to_int(value: Any, *, maximum: int = 10000) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    match = re.search(r"\d+", text)
    if not match:
        return None
    number = int(match.group())
    if number < 0 or number > maximum:
        return None
    return number


def _clean_name(raw: str) -> str | None:
    text = SPACES_RE.sub(" ", (raw or "").strip())
    text = COURSE_CODE_RE.sub(" ", text)
    text = DEPT_RE.sub(" ", text)
    text = re.sub(r"^[\s\d.、,，;；:：\-]+", "", text)
    text = re.sub(r"[\s\d.、,，;；:：\-]+$", "", text)
    text = SPACES_RE.sub(" ", text).strip()
    if not text or not CJK_RE.search(text):
        return None
    lowered = text.lower()
    if any(keyword.lower() in lowered for keyword in SKIP_LINE_KEYWORDS):
        return None
    if len(CJK_RE.findall(text)) < 2:
        return None
    return text[:160]


def _looks_like_header(line: str) -> bool:
    return sum(1 for keyword in HEADER_KEYWORDS if keyword in line) >= 2


def _current_section_category(line: str) -> str | None:
    for pattern, category in SECTION_PATTERNS:
        if re.search(pattern, line):
            return category
    return None


def _split_numbers(line: str) -> tuple[str, list[str]]:
    cleaned = COURSE_CODE_RE.sub(" ", line)
    match = NUM_TOKEN.search(cleaned)
    if not match:
        return cleaned, []
    prefix = cleaned[: match.start()]
    numbers = NUM_TOKEN.findall(cleaned[match.start() :])
    return prefix, numbers


def _is_valid_term(token: str | None) -> bool:
    if not token:
        return False
    match = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?", token.strip())
    if not match:
        return False
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else start
    return 1 <= start <= end <= 12


def _apply_numbers(course: ParsedCourse, numbers: list[str], *, total_hours_mode: bool) -> None:
    """按培养方案常见列序回填：学分、总学时、理论、实验、上机、实践、课外、学期。"""
    if not numbers:
        course.uncertain_fields.extend(
            ["credits", "total_hours", "suggested_term"]
        )
        return

    values = list(numbers)
    # “大学英语 1”“体育 1”等课程名自带数字，数字总数会多 1 个，补回课程名
    while len(values) > 8:
        suffix = values.pop(0)
        course.name = f"{course.name} {suffix}".strip()

    if len(values) >= 8:
        credits, total, theory, lab, computer, practice, _extra, term = values[:8]
        course.credits = _to_decimal(credits)
        course.total_hours = _to_int(total)
        course.theory_hours = _to_int(theory)
        course.lab_hours = _to_int(lab)
        course.computer_hours = _to_int(computer)
        course.practice_hours = _to_int(practice)
        course.suggested_term = term
    elif len(values) == 7:
        # 少“课外”列：学分、总学时、理论、实验、上机、实践、学期
        credits, total, theory, lab, computer, practice, term = values
        course.credits = _to_decimal(credits)
        course.total_hours = _to_int(total)
        course.theory_hours = _to_int(theory)
        course.lab_hours = _to_int(lab)
        course.computer_hours = _to_int(computer)
        course.practice_hours = _to_int(practice)
        course.suggested_term = term
        course.uncertain_fields.append("practice_hours")
    else:
        course.credits = _to_decimal(values[0])
        if len(values) >= 2:
            course.total_hours = _to_int(values[1])
        course.uncertain_fields.extend(
            ["total_hours", "theory_hours", "lab_hours", "suggested_term"]
        )

    if course.credits is None and "credits" not in course.uncertain_fields:
        course.uncertain_fields.append("credits")
    if course.total_hours is None and "total_hours" not in course.uncertain_fields:
        course.uncertain_fields.append("total_hours")
    if not course.suggested_term:
        course.uncertain_fields.append("suggested_term")
    if total_hours_mode and course.total_hours is None and course.theory_hours is not None:
        course.total_hours = course.theory_hours
    if not _is_valid_term(course.suggested_term):
        course.suggested_term = None
        course.uncertain_fields.append("suggested_term")
    course.uncertain_fields = list(dict.fromkeys(course.uncertain_fields))


def _resolve_course(token: str, name_map: dict[str, str]) -> str | None:
    key = normalize_name(token)
    if len(key) < 2:
        return None
    if key in name_map:
        return name_map[key]
    best: str | None = None
    best_len = 0
    for normalized, name in name_map.items():
        if len(normalized) < 2:
            continue
        if normalized in key or key in normalized:
            if len(normalized) > best_len:
                best = name
                best_len = len(normalized)
    return best


def _split_prereq_tokens(text: str) -> list[str]:
    parts = re.split(r"[、,，;；/]", text)
    tokens: list[str] = []
    for part in parts:
        token = part.strip()
        if not token or not CJK_RE.search(token):
            continue
        # 学期说明（如“6（暑期）”）不是先修课程，不能当作先修依据
        if re.match(r"^[（(\d]", token) or "学期" in token or "暑" in token or "寒" in token:
            continue
        tokens.append(token)
    return tokens


def _is_noise_line(line: str) -> bool:
    text = line.strip()
    if not text:
        return True
    lowered = text.lower()
    if any(keyword.lower() in lowered for keyword in SKIP_LINE_KEYWORDS):
        return True
    if len(text) <= 8 and text.endswith(("学院", "学部", "系", "部", "中心")):
        return True
    return False


def _extract_chinese_section(
    lines: list[str], start_patterns: tuple[str, ...], stop_patterns: tuple[str, ...]
) -> str | None:
    started = False
    collected: list[str] = []
    latin_run = 0
    for line in lines:
        text = line.strip()
        if not started:
            if any(re.search(pattern, text) for pattern in start_patterns):
                started = True
            continue
        if any(re.search(pattern, text) for pattern in stop_patterns):
            break
        if not text:
            continue
        if LATIN_RE.search(text) and not CJK_RE.search(text):
            latin_run += 1
            if collected and latin_run >= 2:
                break
            continue
        latin_run = 0
        if CJK_RE.search(text):
            collected.append(SPACES_RE.sub(" ", text))
        if sum(len(item) for item in collected) > 6000:
            break
    if not collected:
        return None
    return "\n".join(collected)


def _extract_total_credits(text: str) -> Decimal | None:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if "Required Courses" in line or "总学分" in line:
            window = " ".join(lines[index : index + 8])
            values: list[Decimal] = []
            for token in NUM_TOKEN.findall(window):
                try:
                    values.append(Decimal(token))
                except InvalidOperation:
                    continue
            plausible = [value for value in values if 60 <= value <= 300]
            if plausible:
                return max(plausible)
    return None


def _extract_duration(text: str) -> int | None:
    match = re.search(r"(?:计划学制|学制)\s*([一二三四五六七八九十\d]+)\s*年", text)
    if not match:
        return None
    token = match.group(1)
    mapping = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8}
    if token.isdigit():
        return int(token)
    return mapping.get(token)


def _extract_degree(text: str) -> str | None:
    match = re.search(r"授予学位\s*([^\n]{2,20})", text)
    if not match:
        return None
    value = match.group(1).strip()
    value = re.split(r"\s{2,}|Duration|所属大类|Disciplinary", value)[0].strip()
    return value or None


def _extract_major_name(text: str) -> str | None:
    match = re.search(r"专业名称\s*([^\n]{2,60})", text)
    if not match:
        return None
    value = match.group(1).strip()
    value = re.split(r"\s*(?:主干学科|Major|学科门类|所属大类)", value)[0].strip()
    return value or None


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def _parse_pdf(data: bytes, filename: str) -> ParsedCurriculum:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - 依赖缺失
        raise CurriculumParseError("服务端缺少 PDF 解析组件") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise CurriculumParseError("PDF 已加密，无法解析") from exc
        pages = [
            page.extract_text() or ""
            for page in reader.pages[: settings.curriculum_parse_max_pages]
        ]
    except CurriculumParseError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CurriculumParseError(f"PDF 文件损坏或无法解析：{exc}") from exc

    if not pages:
        raise CurriculumParseError("PDF 中没有可读取的页面")

    full_text = "\n".join(pages)
    result = ParsedCurriculum()
    result.major_name = _extract_major_name(full_text)
    result.degree = _extract_degree(full_text)
    result.duration_years = _extract_duration(full_text)
    result.total_credits = _extract_total_credits(full_text)

    all_lines = full_text.splitlines()
    result.objectives = _extract_chinese_section(
        all_lines,
        (r"（一）\s*培养目标", r"^\s*培养目标\s*$"),
        (r"（二）\s*毕业要求", r"^\s*毕业要求\s*$", r"Graduation requirements"),
    )
    result.graduation_requirements = _extract_chinese_section(
        all_lines,
        (r"（二）\s*毕业要求", r"^\s*毕业要求\s*$"),
        (
            r"^\s*三、",
            r"^\s*Ⅲ",
            r"^\s*III\s",
            r"^\s*三\s",
            r"Graduation requirements",
            r"^\s*四、",
            r"^\s*主干学科",
        ),
    )

    courses: list[ParsedCourse] = []
    seen: set[str] = set()
    category = "unclassified"
    name_buffer: list[str] = []
    prereq_buffer: list[str] = []
    last_course: ParsedCourse | None = None
    parsing_started = False
    in_table = False

    def finalize_prereqs() -> None:
        nonlocal prereq_buffer, last_course
        if last_course is not None and prereq_buffer:
            text = SPACES_RE.sub("", "".join(prereq_buffer))
            tokens = _split_prereq_tokens(text)
            if tokens:
                last_course.prerequisites.extend(tokens)
        prereq_buffer = []

    for page_index, page_text in enumerate(pages, start=1):
        for raw_line in page_text.splitlines():
            line = SPACES_RE.sub(" ", raw_line.strip())
            if not line:
                continue
            if not parsing_started:
                # 只解析“教学建议进程表”之后的课程表，前面是培养目标/毕业要求矩阵
                if re.search(r"（一）\s*通识教育必修", line):
                    parsing_started = True
                else:
                    continue

            section = _current_section_category(line)
            if section:
                finalize_prereqs()
                category = section
                in_table = True
                name_buffer = []
                last_course = None
                continue
            if _looks_like_header(line):
                finalize_prereqs()
                name_buffer = []
                last_course = None
                continue

            cjk_count = len(CJK_RE.findall(line))
            # 段落式说明文字意味着表格结束，避免把修读说明误解析成课程
            if cjk_count > 40 or ("。" in line and cjk_count > 12):
                finalize_prereqs()
                in_table = False
                name_buffer = []
                last_course = None
                continue
            if not in_table:
                continue

            if any(
                keyword in line for keyword in ("小计", "小 计", "合计", "Subtotal")
            ):
                finalize_prereqs()
                last_course = None
                name_buffer = []
                continue

            prefix, numbers = _split_numbers(line)
            meaningful_numbers = [
                token
                for token in numbers
                if _to_decimal(token) is not None
                or _to_int(token, maximum=9999) is not None
            ]
            is_course_row = len(meaningful_numbers) >= 6 and (
                CJK_RE.search(prefix)
                or CJK_RE.search(line)
                or (not prefix.strip() and bool(name_buffer))
            )
            is_practice_row = (
                not is_course_row
                and category == "practice"
                and len(meaningful_numbers) >= 2
                and (CJK_RE.search(prefix) or (not prefix.strip() and bool(name_buffer)))
            )

            if is_practice_row:
                finalize_prereqs()
                name = _clean_name(prefix)
                if name is None and name_buffer:
                    name = _clean_name("".join(name_buffer))
                name_buffer = []
                if name is None:
                    continue
                course = ParsedCourse(
                    name=name,
                    category=category,
                    credits=_to_decimal(meaningful_numbers[0]),
                    total_hours=_to_int(meaningful_numbers[1]),
                    source_page=page_index,
                    source_evidence={"source": "pdf", "line": line[:200]},
                )
                if len(meaningful_numbers) >= 3 and _is_valid_term(
                    meaningful_numbers[2]
                ):
                    course.suggested_term = meaningful_numbers[2]
                course.uncertain_fields.extend(
                    ["theory_hours", "lab_hours", "computer_hours"]
                )
                if course.credits is None:
                    course.uncertain_fields.append("credits")
                if course.total_hours is None:
                    course.uncertain_fields.append("total_hours")
                if course.suggested_term is None:
                    course.uncertain_fields.append("suggested_term")
                course.uncertain_fields = list(dict.fromkeys(course.uncertain_fields))
                key = normalize_name(course.name)
                if key in seen:
                    last_course = None
                    continue
                seen.add(key)
                courses.append(course)
                last_course = course
                continue

            if is_course_row:
                finalize_prereqs()
                name = _clean_name(prefix)
                if name is None and name_buffer:
                    name = _clean_name("".join(name_buffer))
                name_buffer = []
                if name is None:
                    continue
                course = ParsedCourse(
                    name=name,
                    category=category,
                    source_page=page_index,
                    source_evidence={"source": "pdf", "line": line[:200]},
                )
                _apply_numbers(course, meaningful_numbers, total_hours_mode=True)
                if course.category == "unclassified":
                    course.uncertain_fields.append("category")
                key = normalize_name(course.name)
                if key in seen:
                    last_course = None
                    continue
                seen.add(key)
                courses.append(course)
                last_course = course
                continue

            if not CJK_RE.search(line):
                continue
            if COURSE_CODE_RE.search(line):
                # 下一门课程的“学院 + 课程编号”行，说明上一门课的先修列已结束
                finalize_prereqs()
                last_course = None
                name_buffer = []
                continue
            if _is_noise_line(line):
                if line.strip().endswith(("学院", "学部", "系", "部", "中心")):
                    # “马克思主义 / 学院”这类被换行拆开的开课单位
                    if prereq_buffer:
                        prereq_buffer.pop()
                    finalize_prereqs()
                    last_course = None
                    name_buffer = []
                elif any(
                    keyword in line for keyword in ("备注", "说明", "修读")
                ):
                    finalize_prereqs()
                    last_course = None
                    name_buffer = []
                continue

            if last_course is not None:
                fragment = SPACES_RE.sub("", line)
                if 1 <= len(CJK_RE.findall(fragment)) <= 12:
                    prereq_buffer.append(fragment)

            cleaned = _clean_name(line)
            if cleaned is None:
                # 课程名/先修名可能被 PDF 换行拆成单字（如“要”“计 B”“理”）
                fragment = COURSE_CODE_RE.sub("", DEPT_RE.sub("", line)).strip()
                fragment = re.sub(r"^[\s\d.、,，;；:：\-]+", "", fragment)
                if fragment and len(CJK_RE.findall(fragment)) >= 1 and len(fragment) <= 20:
                    cleaned = fragment
            if cleaned is None:
                continue
            if len(CJK_RE.findall(cleaned)) > 20:
                continue
            name_buffer.append(cleaned)
            if len(name_buffer) > 6:
                name_buffer = name_buffer[-6:]
            if len(prereq_buffer) > 30:
                prereq_buffer = prereq_buffer[-30:]
        finalize_prereqs()

    _resolve_prerequisites(courses, result)

    if not courses:
        result.warnings.append("未识别到课程表格，请确认原件是否为可复制文本的 PDF")
    if result.total_credits is None:
        result.warnings.append("未识别总学分，请人工确认")
    if result.objectives is None:
        result.warnings.append("未识别培养目标，请人工填写")
    if result.graduation_requirements is None:
        result.warnings.append("未识别毕业要求，请人工填写")

    result.courses = courses
    return result


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------


def _parse_docx(data: bytes, filename: str) -> ParsedCurriculum:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise CurriculumParseError("服务端缺少 DOCX 解析组件") from exc

    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise CurriculumParseError(f"DOCX 文件损坏或无法解析：{exc}") from exc

    paragraphs = [para.text.strip() for para in document.paragraphs]
    full_text = "\n".join(paragraphs)
    result = ParsedCurriculum()
    result.major_name = _extract_major_name(full_text)
    result.degree = _extract_degree(full_text)
    result.duration_years = _extract_duration(full_text)
    result.total_credits = _extract_total_credits(full_text)

    result.objectives = _extract_paragraph_section(
        paragraphs,
        ("培养目标",),
        ("毕业要求", "三、", "III", "专业核心课程"),
    )
    result.graduation_requirements = _extract_paragraph_section(
        paragraphs,
        ("毕业要求",),
        ("三、", "III", "专业核心课程", "四、", "主干学科"),
    )

    courses: list[ParsedCourse] = []
    seen: set[str] = set()
    section_category = "unclassified"

    try:
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        body_items: list[tuple[str, Any]] = []
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                body_items.append(("p", Paragraph(child, document).text.strip()))
            elif tag == "tbl":
                body_items.append(("tbl", Table(child, document)))
    except Exception:  # noqa: BLE001 - 保底：按顺序读表格
        body_items = [("tbl", table) for table in document.tables]

    table_index = 0
    for kind, item in body_items:
        if kind == "p":
            detected = _current_section_category(str(item))
            if detected:
                section_category = detected
            continue
        table: Any = item
        table_index += 1
        rows = [
            [SPACES_RE.sub(" ", cell.text.strip()) for cell in row.cells]
            for row in table.rows
        ]
        if not rows:
            continue
        header_map = _detect_header_map(rows)
        if header_map is None:
            result.warnings.append(
                f"第 {table_index} 个表格未识别到课程表头，已跳过"
            )
            continue
        for row in rows[1:]:
            course = _course_from_cells(row, header_map, section_category)
            if course is None:
                continue
            key = normalize_name(course.name)
            if key in seen:
                continue
            seen.add(key)
            courses.append(course)

    _resolve_prerequisites(courses, result)
    if not courses:
        result.warnings.append("未从 DOCX 表格中识别到课程，请人工录入")
    if result.objectives is None:
        result.warnings.append("未识别培养目标，请人工填写")
    if result.graduation_requirements is None:
        result.warnings.append("未识别毕业要求，请人工填写")
    result.courses = courses
    return result


def _extract_paragraph_section(
    paragraphs: list[str], start_keywords: tuple[str, ...], stop_keywords: tuple[str, ...]
) -> str | None:
    started = False
    collected: list[str] = []
    for paragraph in paragraphs:
        text = (paragraph or "").strip()
        if not started:
            if text and any(keyword in text for keyword in start_keywords) and len(text) <= 40:
                started = True
            continue
        if text and any(keyword in text for keyword in stop_keywords) and len(text) <= 40:
            break
        if text:
            collected.append(text)
        if sum(len(item) for item in collected) > 6000:
            break
    return "\n".join(collected) or None


def _detect_header_map(rows: list[list[str]]) -> dict[str, int] | None:
    for row in rows[:5]:
        joined = " ".join(row)
        if not any(keyword in joined for keyword in ("课程名称", "课程名", "课程")):
            continue
        mapping: dict[str, int] = {}
        for index, cell in enumerate(row):
            text = cell.strip()
            if not text:
                continue
            if "课程名称" in text or text == "课程名" or "course title" in text.lower():
                mapping.setdefault("name", index)
            elif "课程编号" in text or "课程代码" in text:
                mapping.setdefault("code", index)
            elif "课程性质" in text or "课程类别" in text or "课程分类" in text:
                mapping.setdefault("category", index)
            elif "学分" in text:
                mapping.setdefault("credits", index)
            elif "总学时" in text:
                mapping.setdefault("total_hours", index)
            elif "理论" in text:
                mapping.setdefault("theory_hours", index)
            elif "实验" in text:
                mapping.setdefault("lab_hours", index)
            elif "上机" in text:
                mapping.setdefault("computer_hours", index)
            elif "实践" in text:
                mapping.setdefault("practice_hours", index)
            elif "学期" in text:
                mapping.setdefault("term", index)
            elif "先修" in text or "prerequisite" in text.lower():
                mapping.setdefault("prerequisite", index)
            elif "简介" in text or "描述" in text:
                mapping.setdefault("description", index)
        if "name" in mapping:
            return mapping
    return None


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return row[index].strip()


def _course_from_cells(
    row: list[str], header_map: dict[str, int], fallback_category: str
) -> ParsedCourse | None:
    name = _clean_name(_cell(row, header_map.get("name")))
    if name is None:
        return None
    joined = " ".join(row)
    if any(keyword in joined for keyword in ("小计", "合计", "Subtotal")):
        return None

    category = parse_category(_cell(row, header_map.get("category")))
    if category == "unclassified":
        category = fallback_category
    course = ParsedCourse(
        name=name,
        category=category,
        course_code=_cell(row, header_map.get("code")) or None,
        credits=_to_decimal(_cell(row, header_map.get("credits"))),
        total_hours=_to_int(_cell(row, header_map.get("total_hours"))),
        theory_hours=_to_int(_cell(row, header_map.get("theory_hours"))),
        lab_hours=_to_int(_cell(row, header_map.get("lab_hours"))),
        computer_hours=_to_int(_cell(row, header_map.get("computer_hours"))),
        practice_hours=_to_int(_cell(row, header_map.get("practice_hours"))),
        suggested_term=_cell(row, header_map.get("term")) or None,
        description=_cell(row, header_map.get("description")) or None,
        source_evidence={"source": "table", "row": joined[:300]},
    )
    prereq_text = _cell(row, header_map.get("prerequisite"))
    if prereq_text:
        course.prerequisites = _split_prereq_tokens(prereq_text)
    if course.category == "unclassified":
        course.uncertain_fields.append("category")
    if course.credits is None:
        course.uncertain_fields.append("credits")
    if course.total_hours is None:
        course.uncertain_fields.append("total_hours")
    if not _is_valid_term(course.suggested_term):
        course.suggested_term = None
        course.uncertain_fields.append("suggested_term")
    return course


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def _parse_xlsx(data: bytes, filename: str) -> ParsedCurriculum:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise CurriculumParseError("服务端缺少 XLSX 解析组件") from exc

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise CurriculumParseError(f"XLSX 文件损坏或无法解析：{exc}") from exc

    result = ParsedCurriculum()
    courses: list[ParsedCourse] = []
    seen: set[str] = set()
    all_text: list[str] = []

    for sheet in workbook.worksheets:
        rows: list[list[str]] = []
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if value is None else str(value).strip() for value in row]
            if any(cells):
                rows.append(cells)
        if not rows:
            continue
        all_text.extend(" ".join(row) for row in rows)
        header_map = _detect_header_map(rows)
        if header_map is None:
            result.warnings.append(
                f"工作表「{sheet.title}」未识别到课程表头，已跳过"
            )
            continue
        fallback_category = parse_category(sheet.title)
        for row in rows[1:]:
            course = _course_from_cells(row, header_map, fallback_category)
            if course is None:
                continue
            key = normalize_name(course.name)
            if key in seen:
                continue
            seen.add(key)
            course.source_evidence.setdefault("sheet", sheet.title)
            courses.append(course)

    text = "\n".join(all_text)
    result.major_name = _extract_major_name(text)
    result.degree = _extract_degree(text)
    result.duration_years = _extract_duration(text)
    result.total_credits = _extract_total_credits(text)
    result.objectives = _extract_paragraph_section(
        all_text, ("培养目标",), ("毕业要求", "课程", "三、")
    )
    result.graduation_requirements = _extract_paragraph_section(
        all_text, ("毕业要求",), ("课程", "三、", "四、")
    )

    _resolve_prerequisites(courses, result)
    if not courses:
        result.warnings.append("未从 XLSX 中识别到课程，请人工录入")
    result.courses = courses
    return result


# ---------------------------------------------------------------------------
# 先修关系与统一入口
# ---------------------------------------------------------------------------


def _resolve_prerequisites(
    courses: list[ParsedCourse], result: ParsedCurriculum
) -> None:
    name_map: dict[str, str] = {}
    for course in courses:
        name_map.setdefault(normalize_name(course.name), course.name)

    for course in courses:
        resolved: list[str] = []
        for token in course.prerequisites:
            matched = _resolve_course(token, name_map)
            if matched and matched != course.name and matched not in resolved:
                resolved.append(matched)
            elif not matched and len(token) >= 2:
                result.warnings.append(
                    f"课程「{course.name}」的先修「{token}」未在课程列表中找到，未建立关系"
                )
        course.prerequisites = resolved


def parse_curriculum_file(data: bytes, filename: str) -> ParsedCurriculum:
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    if suffix == "pdf":
        return _parse_pdf(data, filename)
    if suffix == "docx":
        return _parse_docx(data, filename)
    if suffix == "xlsx":
        return _parse_xlsx(data, filename)
    raise CurriculumParseError(f"不支持的文件类型：{suffix or '未知'}")
