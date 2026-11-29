"""P7：知识与文件工具（授权访问、解析、检索、导出）的独立测试。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.core.config import settings
from app.tools.builtin.document_export import document_export, safe_filename
from app.tools.builtin.document_reader import document_reader
from app.tools.builtin.file_search import file_search
from app.tools.builtin.knowledge_retrieval import knowledge_retrieval, search
from app.tools.builtin.pdf_reader import pdf_reader
from app.tools.builtin.spreadsheet_reader import spreadsheet_reader
from app.tools.builtin.text_file_reader import text_file_reader
from app.tools.files.policy import FileAccessError, resolve_path
from app.tools.registry import tool_registry

_ECONOMICS_MD = """# 边际成本与机会成本

## 边际成本

边际成本是指每多生产一单位产品所增加的成本。在短期生产函数中，
由于固定要素不变，边际成本通常随产量增加而上升。

## 机会成本

机会成本是做出一种选择时放弃的最佳替代方案的价值。
它不等于会计成本，因为不涉及现金支出。

## 决策含义

企业按边际成本等于边际收益的原则确定产量；若价格低于平均可变成本，
短期应停止生产。
"""

_AI_MD = """# 大语言模型与智能体

## 大语言模型

大语言模型通过海量文本预训练获得语言能力，参数规模扩大带来能力提升，
但推理成本也随之增加。

## 智能体

智能体在语言模型基础上增加工具调用与规划能力，可以完成多步骤任务。
工具调用结果必须真实返回，不能由模型自行编造。
"""


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    files = tmp_path / "user_files"
    files.mkdir()
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    (knowledge / "economics.md").write_text(_ECONOMICS_MD, encoding="utf-8")
    (knowledge / "ai.md").write_text(_AI_MD, encoding="utf-8")
    monkeypatch.setattr(settings, "file_access_roots", str(files))
    monkeypatch.setattr(settings, "knowledge_base_dir", str(knowledge))
    monkeypatch.setattr(settings, "file_export_subdir", "exports")
    return files, knowledge


def _build_pdf(text: str, title: str = "Test PDF") -> bytes:
    """构造一个最小但合法的 PDF（含 xref），用于真实验证文本提取路径。"""
    stream = f"BT /F1 12 Tf 40 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Title ({title}) /Author (Tester) >>".encode("latin-1"),
    ]
    header = b"%PDF-1.4\n"
    body = b""
    offsets: list[int] = []
    for index, payload in enumerate(objects, start=1):
        offsets.append(len(header) + len(body))
        body += f"{index} 0 obj\n".encode() + payload + b"\nendobj\n"
    xref_offset = len(header) + len(body)
    xref = b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    for offset in offsets:
        xref += f"{offset:010d} 00000 n \n".encode()
    trailer = (
        b"trailer\n<< /Size " + str(len(objects) + 1).encode()
        + b" /Root 1 0 R /Info 6 0 R >>\nstartxref\n"
        + str(xref_offset).encode()
        + b"\n%%EOF\n"
    )
    return header + body + xref + trailer


# ---------------------------------------------------------------- 授权边界


def test_file_policy_denies_outside_paths_and_traversal(
    workspace: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files, _ = workspace
    secret = tmp_path / "secret.txt"
    secret.write_text("服务器秘密", encoding="utf-8")
    (files / "notes.txt").write_text("允许的内容", encoding="utf-8")

    with pytest.raises(FileAccessError, match="授权目录"):
        resolve_path(str(secret))
    with pytest.raises(FileAccessError):
        resolve_path("../secret.txt")
    with pytest.raises(FileAccessError):
        resolve_path("notes.txt/../../secret.txt")
    with pytest.raises(FileAccessError):
        resolve_path("不存在的文件.txt")

    path, root = resolve_path("notes.txt")
    assert path.name == "notes.txt"
    assert root == files.resolve()

    monkeypatch.setattr(settings, "file_access_roots", "")
    with pytest.raises(FileAccessError, match="未配置"):
        resolve_path("notes.txt")
    with pytest.raises(FileAccessError, match="未配置"):
        asyncio.run(file_search({"query": "内容"}))


def test_file_policy_blocks_symlink_escape(
    workspace: tuple[Path, Path], tmp_path: Path
) -> None:
    files, _ = workspace
    outside = tmp_path / "outside.txt"
    outside.write_text("外部文件", encoding="utf-8")
    link = files / "link.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不支持创建符号链接")
    with pytest.raises(FileAccessError):
        resolve_path("link.txt")


# ---------------------------------------------------------------- 文本 / PDF / DOCX / 表格


def test_text_file_reader_reads_markdown_with_headings(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    (files / "notes.md").write_text(
        "# 课程笔记\n\n"
        + "边际成本随产量上升。\n\n" * 20
        + "## 例子\n\n多生产一件的成本。\n",
        encoding="utf-8",
    )
    result = asyncio.run(text_file_reader({"path": "notes.md"}))
    assert result["title"] == "课程笔记"
    assert result["format"] == "markdown"
    assert result["encoding"] == "utf-8"
    assert result["headings"] == [
        {"level": 1, "text": "课程笔记"},
        {"level": 2, "text": "例子"},
    ]
    assert "边际成本随产量上升" in result["content"]
    assert result["truncated"] is False
    assert result["line_count"] >= 5

    truncated = asyncio.run(text_file_reader({"path": "notes.md", "max_chars": 200}))
    assert truncated["truncated"] is True
    assert len(truncated["content"]) == 200

    (files / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(FileAccessError, match="不支持的文件类型"):
        asyncio.run(text_file_reader({"path": "data.csv"}))
    with pytest.raises(ValueError):
        asyncio.run(text_file_reader({"path": "notes.md", "max_chars": 10}))


def test_pdf_reader_extracts_real_text_and_metadata(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    (files / "report.pdf").write_bytes(_build_pdf("Revenue Analysis 2025"))
    result = asyncio.run(pdf_reader({"path": "report.pdf"}))
    assert result["page_count"] == 1
    assert result["pages_extracted"] == 1
    assert result["has_text"] is True
    assert "Revenue Analysis 2025" in result["content"]
    assert result["metadata"]["title"] == "Test PDF"
    assert result["metadata"]["author"] == "Tester"
    assert result["truncated"] is False


def test_pdf_reader_reports_scanned_pdf_without_faking_text(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    (files / "scan.pdf").write_bytes(_build_pdf(""))
    result = asyncio.run(pdf_reader({"path": "scan.pdf"}))
    assert result["has_text"] is False
    assert result["content"] == ""
    assert result["text_chars"] == 0
    assert "扫描件" in result["note"]


def test_pdf_reader_rejects_broken_and_non_pdf(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    (files / "broken.pdf").write_bytes(b"not a pdf at all")
    with pytest.raises(FileAccessError, match="无法解析 PDF"):
        asyncio.run(pdf_reader({"path": "broken.pdf"}))
    (files / "note.txt").write_text("普通文本", encoding="utf-8")
    with pytest.raises(FileAccessError, match="不支持的文件类型"):
        asyncio.run(pdf_reader({"path": "note.txt"}))


def test_document_reader_extracts_paragraphs_headings_and_tables(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    document = DocxDocument()
    document.add_heading("营收分析", level=1)
    document.add_paragraph("2024 年营业收入同比增长 12%。")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "年份"
    table.cell(0, 1).text = "营收"
    table.cell(1, 0).text = "2024"
    table.cell(1, 1).text = "112"
    document.save(files / "report.docx")

    result = asyncio.run(document_reader({"path": "report.docx"}))
    assert result["title"] == "营收分析"
    assert result["headings"][0] == {"level": 1, "text": "营收分析"}
    assert "同比增长 12%" in result["content"]
    assert result["table_count"] == 1
    assert result["tables"][0]["rows"][1] == ["2024", "112"]
    assert result["paragraph_count"] == 2
    assert result["truncated"] is False

    without_tables = asyncio.run(
        document_reader({"path": "report.docx", "include_tables": False})
    )
    assert without_tables["tables"] == []
    assert without_tables["table_count"] == 1


def test_document_reader_rejects_invalid_docx(workspace: tuple[Path, Path]) -> None:
    files, _ = workspace
    (files / "fake.docx").write_bytes(b"PK-not-really-a-docx")
    with pytest.raises(FileAccessError, match="无法解析 DOCX"):
        asyncio.run(document_reader({"path": "fake.docx"}))


def test_spreadsheet_reader_reads_xlsx_with_types_and_stats(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "营收"
    sheet.append(["年份", "营收", "备注"])
    sheet.append([2023, 100, "基准年"])
    sheet.append([2024, 112, None])
    workbook.create_sheet("空表").append(["字段", "数值"])
    workbook.save(files / "revenue.xlsx")

    result = asyncio.run(spreadsheet_reader({"path": "revenue.xlsx"}))
    assert result["format"] == "xlsx"
    assert result["sheet"] == "营收"
    assert result["sheet_names"] == ["营收", "空表"]
    assert result["headers"] == ["年份", "营收", "备注"]
    assert result["total_rows"] == 2
    assert result["rows"][1] == {"年份": 2024, "营收": 112, "备注": None}
    columns = {item["name"]: item for item in result["columns"]}
    assert columns["年份"]["type"] == "integer"
    assert columns["营收"]["stats"]["mean"] == 106
    assert columns["备注"]["missing"] == 1
    assert result["truncated"] is False

    second = asyncio.run(
        spreadsheet_reader({"path": "revenue.xlsx", "sheet": "空表"})
    )
    assert second["sheet"] == "空表"
    assert second["total_rows"] == 0
    assert second["rows"] == []
    with pytest.raises(FileAccessError, match="工作表"):
        asyncio.run(spreadsheet_reader({"path": "revenue.xlsx", "sheet": "不存在"}))
    with pytest.raises(ValueError):
        asyncio.run(spreadsheet_reader({"path": "revenue.xlsx", "max_rows": 0}))


def test_spreadsheet_reader_reads_gbk_csv_with_delimiter(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    (files / "sales.csv").write_bytes(
        "季度;营收;增长\nQ1;100;0.1\nQ2;120;0.2\n".encode("gb18030")
    )
    result = asyncio.run(spreadsheet_reader({"path": "sales.csv"}))
    assert result["format"] == "csv"
    assert result["delimiter"] == ";"
    assert result["encoding"] == "gb18030"
    assert result["headers"] == ["季度", "营收", "增长"]
    assert result["rows"][1]["营收"] == 120
    columns = {item["name"]: item for item in result["columns"]}
    assert columns["增长"]["type"] == "number"
    assert columns["增长"]["stats"]["max"] == 0.2


# ---------------------------------------------------------------- 文件搜索


def test_file_search_matches_content_filename_and_extensions(
    workspace: tuple[Path, Path], tmp_path: Path
) -> None:
    files, _ = workspace
    (files / "policy.md").write_text("人工智能教育政策要点。\n第二行。", encoding="utf-8")
    (files / "other.txt").write_text("无关内容", encoding="utf-8")
    nested = files / "data"
    nested.mkdir()
    (nested / "quarter.csv").write_text("季度,营收\nQ1,100\n", encoding="utf-8")

    content = asyncio.run(file_search({"query": "教育"}))
    assert content["count"] == 1
    hit = content["results"][0]
    assert hit["path"] == "policy.md"
    assert hit["match_type"] == "content"
    assert hit["line"] == 1
    assert content["searched_files"] >= 3

    by_name = asyncio.run(file_search({"query": "quarter", "mode": "filename"}))
    assert by_name["results"][0]["path"] == "data/quarter.csv"
    assert by_name["results"][0]["match_type"] == "filename"

    filtered = asyncio.run(
        file_search({"query": "营收", "extensions": ["txt"]})
    )
    assert filtered["count"] == 0
    assert filtered["no_results"] is True
    csv_only = asyncio.run(
        file_search({"query": "营收", "extensions": ["csv"]})
    )
    assert csv_only["count"] == 1

    scoped = asyncio.run(file_search({"query": "营收", "path": "data"}))
    assert scoped["results"][0]["path"] == "data/quarter.csv"

    with pytest.raises(FileAccessError):
        asyncio.run(file_search({"query": "x", "path": str(tmp_path)}))
    with pytest.raises(ValueError):
        asyncio.run(file_search({"query": " "}))
    with pytest.raises(ValueError):
        asyncio.run(file_search({"query": "x", "mode": "regex"}))


# ---------------------------------------------------------------- 文档导出


def test_document_export_writes_inside_authorized_export_dir(
    workspace: tuple[Path, Path]
) -> None:
    files, _ = workspace
    result = asyncio.run(
        document_export(
            {
                "filename": "../营收分析报告",
                "content": "## 结论\n\n营收同比增长 12%。",
                "title": "2024 营收分析",
            }
        )
    )
    export_dir = (files / "exports").resolve()
    target = Path(result["absolute_path"])
    assert target.parent == export_dir
    assert target.name == "营收分析报告.md"
    assert result["path"] == "exports/营收分析报告.md"
    body = target.read_text(encoding="utf-8")
    assert body.startswith("# 2024 营收分析")
    assert "营收同比增长 12%" in body
    assert result["bytes"] > 0

    # 导出结果可以被文本读取工具在授权范围内重新读取
    reread = asyncio.run(text_file_reader({"path": result["path"]}))
    assert reread["title"] == "2024 营收分析"

    txt = asyncio.run(
        document_export(
            {"filename": "summary.txt", "content": "纯文本结论", "format": "txt"}
        )
    )
    assert txt["filename"] == "summary.txt"
    with pytest.raises(ValueError):
        asyncio.run(document_export({"filename": "x", "content": "  "}))
    with pytest.raises(ValueError):
        asyncio.run(
            document_export({"filename": "x", "content": "y", "format": "pdf"})
        )


def test_document_export_sanitizes_dangerous_filenames() -> None:
    assert safe_filename("report", "md") == "report.md"
    assert safe_filename("a/b\\c.md", "md") == "c.md"
    assert safe_filename("con.md", "md") == "_con.md"
    assert safe_filename("bad<name>.txt", "txt") == "bad_name_.txt"
    with pytest.raises(ValueError):
        safe_filename("   ", "md")
    with pytest.raises(ValueError):
        safe_filename("..", "md")


# ---------------------------------------------------------------- 知识库检索


def test_knowledge_retrieval_returns_sources_and_snippets(
    workspace: tuple[Path, Path]
) -> None:
    result = asyncio.run(
        knowledge_retrieval({"question": "什么是边际成本", "mode": "hybrid"})
    )
    assert result["count"] >= 1
    assert result["no_results"] is False
    top = result["results"][0]
    assert top["source"] == "economics.md"
    assert top["title"] == "边际成本与机会成本"
    assert "边际成本" in top["snippet"]
    assert top["score"] > 0
    # 中文按二元组切词，"边际成本" 会命中 边际/成本 等词元
    assert {"边际", "成本"} <= set(top["matched_terms"])
    assert result["retrieval"]["corpus_files"] == 2
    assert result["retrieval"]["corpus_chunks"] >= 2
    assert "混合" in result["retrieval"]["method"]


def test_knowledge_retrieval_modes_are_real_and_scoped(
    workspace: tuple[Path, Path]
) -> None:
    keyword = asyncio.run(
        knowledge_retrieval({"question": "智能体 工具调用", "mode": "keyword"})
    )
    assert keyword["results"][0]["source"] == "ai.md"
    assert keyword["results"][0]["semantic_score"] >= 0

    semantic = asyncio.run(
        knowledge_retrieval({"question": "语言模型 推理成本", "mode": "semantic"})
    )
    assert semantic["results"]
    assert semantic["retrieval"]["vector_model"] == "tfidf_char_ngram"
    assert semantic["results"][0]["source"] == "ai.md"
    assert semantic["results"][0]["keyword_score"] >= 0

    limited = asyncio.run(
        knowledge_retrieval({"question": "边际成本", "top_k": 1})
    )
    assert len(limited["results"]) == 1
    with pytest.raises(ValueError):
        asyncio.run(knowledge_retrieval({"question": "  "}))
    with pytest.raises(ValueError):
        asyncio.run(knowledge_retrieval({"question": "边际成本", "mode": "neural"}))
    with pytest.raises(ValueError):
        asyncio.run(knowledge_retrieval({"question": "边际成本", "top_k": 99}))


def test_knowledge_retrieval_does_not_fabricate_when_missing(
    workspace: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = search("量子纠缠超导", mode="hybrid")
    assert result["no_results"] is True
    assert result["results"] == []
    assert "不得" in result["note"]

    empty = tmp_path / "empty_knowledge"
    empty.mkdir()
    monkeypatch.setattr(settings, "knowledge_base_dir", str(empty))
    with pytest.raises(FileAccessError, match="没有可检索的文档"):
        search("边际成本")


def test_knowledge_tools_are_registered_as_restricted_file_tools() -> None:
    for name in (
        "knowledge_retrieval",
        "text_file_reader",
        "pdf_reader",
        "document_reader",
        "spreadsheet_reader",
        "file_search",
        "document_export",
    ):
        tool = tool_registry.get(name)
        tool.validate()
        assert tool.category == "file"
        assert tool.security_level == "restricted"
        assert tool.timeout_seconds > 0
