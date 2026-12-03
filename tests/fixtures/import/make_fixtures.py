"""Regenerate the tiny importer fixtures: uv run python tests/fixtures/import/make_fixtures.py"""

from pathlib import Path

import docx

HERE = Path(__file__).parent
SENTENCE = "The Lantern Inn sits at the crossroads."


def make_pdf(path: Path, text: str) -> None:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


if __name__ == "__main__":
    (HERE / "source.md").write_text(f"# The Lantern Inn\n\n{SENTENCE}\n")
    d = docx.Document()
    d.add_heading("The Lantern Inn", 1)
    d.add_paragraph(SENTENCE)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Innkeeper"
    t.rows[0].cells[1].text = "Mags"
    d.save(HERE / "source.docx")
    make_pdf(HERE / "source.pdf", SENTENCE)
