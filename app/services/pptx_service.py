from pptx import Presentation

from app.services.file_validation import serialize_core_properties, validate_source_file


def extract_pptx_text(file_path: str) -> dict:
    """Extract slide numbers, text, table contents, and metadata from a PPTX file."""
    pptx_path = validate_source_file(file_path, ".pptx")
    presentation = Presentation(pptx_path)

    metadata = serialize_core_properties(presentation.core_properties)

    slides = []
    empty_slides = []
    all_text_parts = []

    for slide_number, slide in enumerate(presentation.slides, start=1):
        slide_texts = []
        slide_tables = []

        for shape in slide.shapes:
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    slide_texts.append(text)

            if shape.has_table:
                rows = [
                    [cell.text.strip() for cell in row.cells]
                    for row in shape.table.rows
                ]
                slide_tables.append({
                    "row_count": len(rows),
                    "rows": rows,
                })
                for row in rows:
                    non_empty_cells = [cell for cell in row if cell]
                    if non_empty_cells:
                        slide_texts.append(" | ".join(non_empty_cells))

        combined_slide_text = "\n".join(slide_texts)
        if not combined_slide_text.strip():
            empty_slides.append(slide_number)
        else:
            all_text_parts.append(combined_slide_text)

        slides.append({
            "slide_number": slide_number,
            "text": combined_slide_text,
            "tables": slide_tables,
            "character_count": len(combined_slide_text),
        })

    full_text = "\n\n".join(all_text_parts)
    total_slides = len(slides)
    slides_with_text = total_slides - len(empty_slides)
    quality_percentage = (
        round((slides_with_text / total_slides) * 100, 2)
        if total_slides > 0 else 0
    )

    return {
        "filename": pptx_path.name,
        "file_format": "PPTX",
        "metadata": metadata,
        "total_slides": total_slides,
        "slides_with_text": slides_with_text,
        "empty_slides": empty_slides,
        "total_characters": len(full_text),
        "text_found": bool(full_text.strip()),
        "extraction_quality_percentage": quality_percentage,
        "slides": slides,
    }
