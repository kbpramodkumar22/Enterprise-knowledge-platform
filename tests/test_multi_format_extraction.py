from io import BytesIO

from docx import Document
import openpyxl
from pptx import Presentation
from pptx.util import Inches
import pytest

from app.services.docx_service import extract_docx_text
from app.services.extraction_service import extract_document_content
from app.services.pptx_service import extract_pptx_text
from app.services.xlsx_service import extract_xlsx_text


def build_docx_bytes(
    paragraphs: list[str],
    tables: list[list[list[str]]] | None = None,
    title: str | None = None,
) -> bytes:
    doc = Document()
    if title:
        doc.core_properties.title = title
    for text in paragraphs:
        doc.add_paragraph(text)
    for table_rows in tables or []:
        table = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                table.cell(r_idx, c_idx).text = val
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_xlsx_bytes(
    sheets: dict[str, list[list[object]]],
    title: str | None = None,
) -> bytes:
    wb = openpyxl.Workbook()
    if title:
        wb.properties.title = title
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name)
        if first:
            ws.title = name
            first = False
        for row in rows:
            ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_pptx_bytes(
    slides_spec: list[dict],
    title: str | None = None,
) -> bytes:
    prs = Presentation()
    if title:
        prs.core_properties.title = title
    blank_layout = prs.slide_layouts[6]
    for spec in slides_spec:
        slide = prs.slides.add_slide(blank_layout)
        if spec.get("text"):
            tx_box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
            tx_box.text_frame.text = spec["text"]
        if spec.get("table"):
            rows = spec["table"]
            table_shape = slide.shapes.add_table(
                len(rows), len(rows[0]), Inches(1), Inches(2.5), Inches(6), Inches(1.5)
            )
            for r_idx, row in enumerate(rows):
                for c_idx, val in enumerate(row):
                    table_shape.table.cell(r_idx, c_idx).text = val
    buf = BytesIO()
    prs.save(buf)
    return buf.getvalue()


# --- DOCX service tests ---

def test_extract_docx_text_paragraphs_tables_and_metadata(tmp_path):
    docx_path = tmp_path / "policy.docx"
    docx_path.write_bytes(
        build_docx_bytes(
            paragraphs=["Introduction paragraph", "", "Second paragraph"],
            tables=[[["Role", "Owner"], ["Admin", "Alice"]]],
            title="Security Policy",
        )
    )

    result = extract_docx_text(str(docx_path))

    assert result["filename"] == "policy.docx"
    assert result["file_format"] == "DOCX"
    assert result["metadata"]["title"] == "Security Policy"
    assert result["paragraph_count"] == 2
    assert result["paragraphs"] == ["Introduction paragraph", "Second paragraph"]
    assert result["table_count"] == 1
    assert result["tables"][0]["rows"] == [["Role", "Owner"], ["Admin", "Alice"]]
    assert result["text_found"] is True
    assert result["total_characters"] > 0


def test_extract_docx_text_empty_document(tmp_path):
    docx_path = tmp_path / "empty.docx"
    docx_path.write_bytes(build_docx_bytes(paragraphs=[]))

    result = extract_docx_text(str(docx_path))

    assert result["paragraph_count"] == 0
    assert result["table_count"] == 0
    assert result["text_found"] is False
    assert result["total_characters"] == 0


def test_extract_docx_text_missing_and_wrong_extension(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_docx_text(str(tmp_path / "missing.docx"))

    pdf_path = tmp_path / "wrong.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    with pytest.raises(ValueError, match="Only .DOCX files are supported."):
        extract_docx_text(str(pdf_path))


# --- XLSX service tests ---

def test_extract_xlsx_text_sheets_rows_and_metadata(tmp_path):
    xlsx_path = tmp_path / "metrics.xlsx"
    xlsx_path.write_bytes(
        build_xlsx_bytes(
            sheets={
                "Summary": [["KPI", "Value"], ["Uptime", 99.9]],
                "EmptySheet": [],
            },
            title="Q4 Metrics",
        )
    )

    result = extract_xlsx_text(str(xlsx_path))

    assert result["filename"] == "metrics.xlsx"
    assert result["file_format"] == "XLSX"
    assert result["metadata"]["title"] == "Q4 Metrics"
    assert result["total_sheets"] == 2
    assert result["sheets_with_data"] == 1
    assert result["empty_sheets"] == ["EmptySheet"]
    assert result["sheets"][0]["sheet_name"] == "Summary"
    assert result["sheets"][0]["rows"] == [["KPI", "Value"], ["Uptime", "99.9"]]
    assert result["text_found"] is True


def test_extract_xlsx_text_empty_workbook(tmp_path):
    xlsx_path = tmp_path / "empty.xlsx"
    xlsx_path.write_bytes(build_xlsx_bytes(sheets={"Sheet1": []}))

    result = extract_xlsx_text(str(xlsx_path))

    assert result["total_sheets"] == 1
    assert result["sheets_with_data"] == 0
    assert result["empty_sheets"] == ["Sheet1"]
    assert result["text_found"] is False


def test_extract_xlsx_text_missing_and_wrong_extension(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_xlsx_text(str(tmp_path / "missing.xlsx"))

    txt_path = tmp_path / "wrong.txt"
    txt_path.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError, match="Only .XLSX files are supported."):
        extract_xlsx_text(str(txt_path))


# --- PPTX service tests ---

def test_extract_pptx_text_slides_tables_and_metadata(tmp_path):
    pptx_path = tmp_path / "deck.pptx"
    pptx_path.write_bytes(
        build_pptx_bytes(
            slides_spec=[
                {"text": "Architecture Overview", "table": [["Layer", "Tech"], ["API", "FastAPI"]]},
                {"text": ""},
            ],
            title="Platform Deck",
        )
    )

    result = extract_pptx_text(str(pptx_path))

    assert result["filename"] == "deck.pptx"
    assert result["file_format"] == "PPTX"
    assert result["metadata"]["title"] == "Platform Deck"
    assert result["total_slides"] == 2
    assert result["slides_with_text"] == 1
    assert result["empty_slides"] == [2]
    assert result["extraction_quality_percentage"] == 50.0
    assert result["text_found"] is True
    assert result["slides"][0]["slide_number"] == 1
    assert "Architecture Overview" in result["slides"][0]["text"]
    assert result["slides"][0]["tables"][0]["rows"] == [["Layer", "Tech"], ["API", "FastAPI"]]


def test_extract_pptx_text_empty_presentation(tmp_path):
    pptx_path = tmp_path / "empty.pptx"
    pptx_path.write_bytes(build_pptx_bytes(slides_spec=[]))

    result = extract_pptx_text(str(pptx_path))

    assert result["total_slides"] == 0
    assert result["slides_with_text"] == 0
    assert result["text_found"] is False
    assert result["extraction_quality_percentage"] == 0


def test_extract_pptx_text_missing_and_wrong_extension(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_pptx_text(str(tmp_path / "missing.pptx"))

    docx_path = tmp_path / "wrong.docx"
    docx_path.write_bytes(b"fake")
    with pytest.raises(ValueError, match="Only .PPTX files are supported."):
        extract_pptx_text(str(docx_path))


# --- Dispatcher & API integration tests ---

def test_extract_document_content_rejects_unsupported(tmp_path):
    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported file format"):
        extract_document_content(txt_path)


@pytest.mark.parametrize(
    ("filename", "content_type", "payload_builder", "expected_format"),
    [
        (
            "spec.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            lambda: build_docx_bytes(["Docx API test"]),
            "DOCX",
        ),
        (
            "data.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            lambda: build_xlsx_bytes({"Data": [["Col1"], ["Val1"]]}),
            "XLSX",
        ),
        (
            "slides.pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            lambda: build_pptx_bytes([{"text": "Slide API test"}]),
            "PPTX",
        ),
    ],
)
def test_api_upload_and_extract_multi_format(
    client, filename, content_type, payload_builder, expected_format
):
    upload_response = client.post(
        "/documents/upload",
        files={"file": (filename, payload_builder(), content_type)},
    )
    assert upload_response.status_code == 200
    stored_filename = upload_response.json()["stored_filename"]

    extract_response = client.get(f"/documents/{stored_filename}/extract")

    assert extract_response.status_code == 200
    body = extract_response.json()
    assert set(body.keys()) == {"document_metadata", "extraction"}
    assert body["document_metadata"]["file_format"] == expected_format
    assert body["document_metadata"]["page_count"] is None
    assert body["document_metadata"]["document_status"] == "pending_review"
    assert body["extraction"]["file_format"] == expected_format
    assert body["extraction"]["text_found"] is True


@pytest.mark.parametrize(
    ("filename", "expected_prefix"),
    [
        ("bad.docx", "DOCX extraction failed:"),
        ("bad.xlsx", "XLSX extraction failed:"),
        ("bad.pptx", "PPTX extraction failed:"),
    ],
)
def test_api_extract_corrupt_office_files_return_422(
    client, isolated_upload_dir, filename, expected_prefix
):
    (isolated_upload_dir / filename).write_bytes(b"corrupt-binary-content")

    response = client.get(f"/documents/{filename}/extract")

    assert response.status_code == 422
    assert expected_prefix in response.json()["detail"]
