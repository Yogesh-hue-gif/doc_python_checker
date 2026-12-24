from __future__ import annotations

import csv
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from models import DocumentSession


def _apply_replacements(text: str, errors: list) -> str:
    result = text
    for err in errors:
        if err.decision in ("confirmed", "manual") and err.final_text is not None:
            if err.original and err.original in result:
                result = result.replace(err.original, err.final_text, 1)
    return result


def _replace_docx_paragraph(paragraph, old: str, new: str) -> bool:
    if not old or old not in paragraph.text:
        return False

    runs = paragraph.runs
    if not runs:
        return False

    # Locate the text across runs and preserve formatting of unaffected runs.
    combined = "".join(run.text for run in runs)
    start = combined.find(old)
    if start < 0:
        return False

    end = start + len(old)
    positions = []
    cursor = 0

    for run in runs:
        run_start = cursor
        run_end = cursor + len(run.text)
        positions.append((run_start, run_end))
        cursor = run_end

    first = next(i for i, (a, b) in enumerate(positions) if a <= start < b)
    last = next(i for i, (a, b) in enumerate(positions) if a < end <= b)

    first_start = start - positions[first][0]
    last_end = end - positions[last][0]

    if first == last:
        runs[first].text = (
            runs[first].text[:first_start] + new + runs[first].text[last_end:]
        )
    else:
        runs[first].text = runs[first].text[:first_start] + new
        for i in range(first + 1, last):
            runs[i].text = ""
        runs[last].text = runs[last].text[last_end:]

    return True

def _export_docx(session: DocumentSession, target: Path) -> Path:
    from docx import Document
    doc = Document(session.source_path)
    paragraphs = [p for p in doc.paragraphs if p.text.strip()]
    for err in session.errors:
        if err.decision not in ("confirmed", "manual") or err.final_text is None:
            continue
        block = session.blocks[err.block_idx] if 0 <= err.block_idx < len(session.blocks) else None
        meta = block.meta if block else {}
        done = False
        if meta.get("kind") == "para":
            para_idx = sum(1 for b in session.blocks[:err.block_idx] if b.meta.get("kind") == "para")
            if para_idx < len(paragraphs):
                done = _replace_docx_paragraph(paragraphs[para_idx], err.original, err.final_text)
        elif meta.get("kind") == "table":
            table_idx = int(meta.get("t", 0)) - 1
            row_idx = int(meta.get("r", 0)) - 1
            col_idx = int(meta.get("c", 0)) - 1

            if (
                0 <= table_idx < len(doc.tables)
                and 0 <= row_idx < len(doc.tables[table_idx].rows)
                and 0 <= col_idx < len(doc.tables[table_idx].rows[row_idx].cells)
            ):
                cell = doc.tables[table_idx].rows[row_idx].cells[col_idx]
                for para in cell.paragraphs:
                    if _replace_docx_paragraph(para, err.original, err.final_text):
                        done = True
                        break
        # If the parser's block metadata cannot be mapped, do not guess a target.
    doc.save(target)
    return target

def _export_csv(session: DocumentSession, target: Path) -> Path:
    with session.source_path.open("r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(8192)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample)
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(f, dialect))
    for err in session.errors:
        if err.decision not in ("confirmed", "manual") or err.final_text is None:
            continue
        block = session.blocks[err.block_idx] if 0 <= err.block_idx < len(session.blocks) else None
        row_num = int(block.meta.get("r", 0)) if block else 0
        candidates = [row_num - 1] if row_num > 0 else range(len(rows))
        for row_idx in candidates:
            if not 0 <= row_idx < len(rows): continue
            for i, value in enumerate(rows[row_idx]):
                if err.original and err.original in value:
                    rows[row_idx][i] = value.replace(err.original, err.final_text, 1)
                    break
            else:
                continue
            break
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, dialect)
        writer.writerows(rows)
    return target

def _replace_json_values(value: Any, errors: list) -> Any:
    if isinstance(value, dict):
        return {k: _replace_json_values(v, errors) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace_json_values(v, errors) for v in value]
    if isinstance(value, str):
        return _apply_replacements(value, errors)
    return value


def save_new_copy(session: DocumentSession, target_path: Path) -> Path:
    """Create a non-destructive copy in the original native format.

    PDF is copied byte-for-byte because safe in-place text replacement is not
    supported by this text-extraction workflow. No false PDF edits are claimed.
    """
    source = session.source_path.resolve()
    target = target_path
    if target.suffix.lower() != source.suffix.lower():
        target = target.with_suffix(source.suffix)
    if target.resolve() == source:
        target = target.with_name(f"{target.stem}_corrected{target.suffix}")
    target.parent.mkdir(parents=True, exist_ok=True)
    ext = source.suffix.lower()

    if ext == ".docx":
        _export_docx(session, target)
    elif ext in {".txt", ".md"}:
        original = source.read_text(encoding="utf-8-sig", errors="replace")
        target.write_text(_apply_replacements(original, session.errors), encoding="utf-8")
    elif ext == ".csv":
        _export_csv(session, target)
    elif ext == ".json":
        data = json.loads(source.read_text(encoding="utf-8-sig"))
        import re
        for err in session.errors:
            if err.decision not in ("confirmed", "manual") or err.final_text is None:
                continue
            block = session.blocks[err.block_idx] if 0 <= err.block_idx < len(session.blocks) else None
            path_text = (block.meta.get("path", "") if block else "")
            tokens = []
            for key, index in re.findall(r"([^.\[\]]+)|\[(\d+)\]", path_text):
                tokens.append(index if index else key)
            node = data
            try:
                for token in tokens[:-1]:
                    node = node[int(token)] if token.isdigit() else node[token]
                if tokens:
                    last = tokens[-1]
                    value = node[int(last)] if last.isdigit() else node[last]
                    if isinstance(value, str) and err.original in value:
                        updated = value.replace(err.original, err.final_text, 1)
                        if last.isdigit(): node[int(last)] = updated
                        else: node[last] = updated
            except (KeyError, IndexError, TypeError, ValueError):
                continue
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(source)
        for err in session.errors:
            if err.decision not in ("confirmed", "manual") or err.final_text is None:
                continue
            block = session.blocks[err.block_idx] if 0 <= err.block_idx < len(session.blocks) else None
            meta = block.meta if block else {}
            sheet, row_num = meta.get("sheet"), int(meta.get("r", 0))
            if sheet not in wb.sheetnames or row_num < 1: continue
            ws = wb[sheet]
            for cell in ws[row_num]:
                if isinstance(cell.value, str) and err.original in cell.value:
                    cell.value = cell.value.replace(err.original, err.final_text, 1)
                    break
        wb.save(target)
    else:
        shutil.copy2(source, target)

    _write_audit_log(session, target)
    return target


def _write_audit_log(session: DocumentSession, saved_path: Path) -> None:
    log_path = saved_path.with_name(f"{saved_path.stem}_audit_log.txt")
    lines = [
        f"Source File (Untouched): {session.source_path}",
        f"Saved Copy: {saved_path}",
        f"Timestamp UTC: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Total Issues: {len(session.errors)}",
        f"Note: PDF exports are copied unchanged; text replacement is not supported by this workflow.",
        "-" * 60,
    ]
    for err in session.errors:
        final_val = err.final_text if err.final_text is not None else err.original
        lines.append(
            f"{err.error_id} | {err.location} | {err.err_type} | "
            f"Decision={err.decision} | Original='{err.original}' -> Final='{final_val}'"
        )
    log_path.write_text("\n".join(lines), encoding="utf-8")
