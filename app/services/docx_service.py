from docx import Document

from app.services.file_validation import serialize_core_properties, validate_source_file


def extract_docx_text(file_path: str) -> dict:
    """Extract paragraphs, table contents, and metadata from a DOCX file."""
    docx_path = validate_source_file(file_path, ".docx")
    document = Document(docx_path)

    metadata = serialize_core_properties(document.core_properties)

    paragraphs = [
        text
        for para in document.paragraphs
        if (text := para.text.strip())
    ]

    tables = []
    table_text_parts = []
    for table_index, table in enumerate(document.tables, start=1):
        rows = [
            [cell.text.strip() for cell in row.cells]
            for row in table.rows
        ]
        tables.append({
            "table_number": table_index,
            "row_count": len(rows),
            "rows": rows,
        })
        for row in rows:
            non_empty_cells = [cell for cell in row if cell]
            if non_empty_cells:
                table_text_parts.append(" | ".join(non_empty_cells))

    combined_parts = paragraphs + table_text_parts
    full_text = "\n\n".join(combined_parts)

    return {
        "filename": docx_path.name,
        "file_format": "DOCX",
        "metadata": metadata,
        "paragraph_count": len(paragraphs),
        "table_count": len(tables),
        "paragraphs": paragraphs,
        "tables": tables,
        "total_characters": len(full_text),
        "text_found": bool(full_text.strip()),
    }
