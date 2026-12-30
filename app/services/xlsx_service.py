import openpyxl

from app.services.file_validation import serialize_core_properties, validate_source_file


def extract_xlsx_text(file_path: str) -> dict:
    """Extract worksheet names, rows, and cell values from an XLSX file."""
    xlsx_path = validate_source_file(file_path, ".xlsx")

    # read_only + data_only avoids loading/evaluating formulas or macros
    workbook = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        metadata = serialize_core_properties(workbook.properties)

        sheets = []
        empty_sheets = []
        sheet_text_parts = []

        for sheet_name in workbook.sheetnames:
            worksheet = workbook[sheet_name]
            rows = []

            for row in worksheet.iter_rows(values_only=True):
                normalized_row = [
                    "" if cell is None else str(cell).strip()
                    for cell in row
                ]
                if any(normalized_row):
                    rows.append(normalized_row)
                    sheet_text_parts.append(" | ".join(c for c in normalized_row if c))

            if not rows:
                empty_sheets.append(sheet_name)

            sheets.append({
                "sheet_name": sheet_name,
                "row_count": len(rows),
                "rows": rows,
            })

        full_text = "\n".join(sheet_text_parts)
        total_sheets = len(sheets)
        sheets_with_data = total_sheets - len(empty_sheets)

        return {
            "filename": xlsx_path.name,
            "file_format": "XLSX",
            "metadata": metadata,
            "total_sheets": total_sheets,
            "sheets_with_data": sheets_with_data,
            "empty_sheets": empty_sheets,
            "sheets": sheets,
            "total_characters": len(full_text),
            "text_found": bool(full_text.strip()),
        }
    finally:
        workbook.close()
