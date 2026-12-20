"""Minimal dependency-free PDF rendering for situation reports (Feature F).

The built-in PDF font (Helvetica, Latin-1) cannot render Bengali script.
For Bangla reports this module raises ``UnicodeEncodeError`` and the service
maps that to a documented 503 (``PDF_FONT_UNAVAILABLE``) rather than emitting
corrupted text: render the Bangla report via the JSON endpoint and typeset
it with a Bangla-capable font toolchain (e.g. reportlab + Nirmala UI) as a
manual deployment step. English reports render directly.
"""

from __future__ import annotations

import textwrap

PAGE_W, PAGE_H = 595, 842  # A4 points
MARGIN = 48
LINE_HEIGHT = 15
LINES_PER_PAGE = 44


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(lines: list[str], width: int = 92) -> list[str]:
    out: list[str] = []
    for line in lines:
        if not line:
            out.append("")
            continue
        out.extend(textwrap.wrap(line, width=width, replace_whitespace=False) or [""])
    return out


def render_text_pdf(title: str, body_lines: list[str]) -> bytes:
    """Render title + body lines to a small multi-page PDF.

    Raises ``UnicodeEncodeError`` if any text is outside Latin-1.
    """
    all_lines = _wrap([title, ""] + body_lines)
    pages = [all_lines[i : i + LINES_PER_PAGE] for i in range(0, len(all_lines), LINES_PER_PAGE)] or [[""]]

    objects: list[bytes] = []

    def add(content: bytes) -> int:
        objects.append(content)
        return len(objects)  # 1-based object number

    # Reserve: 1 catalog, 2 pages, 3 font; then per page: page obj, content obj.
    catalog_n, pages_n, font_n = 1, 2, 3
    objects.extend([b"", b"", b""])
    page_numbers: list[int] = []
    for page_lines in pages:
        text_ops = ["BT", "/F1 11 Tf", f"{LINE_HEIGHT} TL", f"{MARGIN} {PAGE_H - MARGIN} Td"]
        for i, line in enumerate(page_lines):
            if i:
                text_ops.append("T*")
            text_ops.append(f"({_escape(line)}) Tj")
        text_ops.append("ET")
        stream = ("\n".join(text_ops)).encode("latin-1")  # strict: may raise
        content = (
            b"<< /Length " + str(len(stream)).encode()
            + b" >>\nstream\n" + stream + b"\nendstream"
        )
        page_n = add(b"")  # placeholder, filled below
        content_n = add(content)
        objects[page_n - 1] = (
            f"<< /Type /Page /Parent {pages_n} 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Contents {content_n} 0 R /Resources << /Font << /F1 {font_n} 0 R >> >> >>"
        ).encode("latin-1")
        page_numbers.append(page_n)

    objects[catalog_n - 1] = f"<< /Type /Catalog /Pages {pages_n} 0 R >>".encode("latin-1")
    kids = " ".join(f"{n} 0 R" for n in page_numbers)
    objects[pages_n - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_numbers)} >>".encode("latin-1")
    objects[font_n - 1] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_n} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    return bytes(out)
