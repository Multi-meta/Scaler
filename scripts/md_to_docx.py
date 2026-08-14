"""Convert evaluation_report.md to a well-formatted .docx file."""
import pathlib
import re
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

MD = pathlib.Path("reports/evaluation_report.md")
OUT = pathlib.Path("reports/evaluation_report.docx")

doc = Document()

# ── Page margins ──────────────────────────────────────────────────────────────
for section in doc.sections:
    section.top_margin    = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin   = Inches(1.1)
    section.right_margin  = Inches(1.1)

# ── Style helpers ─────────────────────────────────────────────────────────────
BLUE_DARK  = RGBColor(0x1e, 0x3a, 0x8a)
BLUE_MID   = RGBColor(0x1e, 0x40, 0xaf)
BLUE_LIGHT = RGBColor(0x25, 0x63, 0xeb)
SLATE      = RGBColor(0x33, 0x41, 0x55)

def set_heading(para, text, level):
    para.clear()
    run = para.add_run(text)
    run.bold = True
    if level == 1:
        run.font.size = Pt(20)
        run.font.color.rgb = BLUE_DARK
        para.paragraph_format.space_before = Pt(6)
        para.paragraph_format.space_after  = Pt(8)
    elif level == 2:
        run.font.size = Pt(15)
        run.font.color.rgb = BLUE_MID
        para.paragraph_format.space_before = Pt(14)
        para.paragraph_format.space_after  = Pt(4)
    elif level == 3:
        run.font.size = Pt(12)
        run.font.color.rgb = BLUE_LIGHT
        para.paragraph_format.space_before = Pt(10)
        para.paragraph_format.space_after  = Pt(3)


def add_inline_formatting(para, text):
    """Add runs respecting **bold**, `code`, and plain text."""
    # Split on **bold** and `code`
    tokens = re.split(r'(\*\*[^*]+\*\*|`[^`]+`)', text)
    for tok in tokens:
        if tok.startswith("**") and tok.endswith("**"):
            run = para.add_run(tok[2:-2])
            run.bold = True
            run.font.color.rgb = SLATE
        elif tok.startswith("`") and tok.endswith("`"):
            run = para.add_run(tok[1:-1])
            run.font.name = "Courier New"
            run.font.size = Pt(9.5)
            run.font.color.rgb = RGBColor(0xdc, 0x26, 0x26)
        else:
            # strip markdown links [text](url) → text
            tok = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', tok)
            run = para.add_run(tok)
            run.font.color.rgb = SLATE
    para.paragraph_format.space_after = Pt(4)


def shade_row(row, hex_color="1e3a8a"):
    for cell in row.cells:
        tc = cell._tc
        tcPr = tc.get_or_add_tcPr()
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), hex_color)
        tcPr.append(shd)


# ── Parse and write ───────────────────────────────────────────────────────────
lines = MD.read_text(encoding="utf-8").splitlines()

i = 0
while i < len(lines):
    line = lines[i]

    # Headings
    if line.startswith("### "):
        p = doc.add_paragraph()
        set_heading(p, line[4:].strip(), 3)
        i += 1
        continue
    if line.startswith("## "):
        p = doc.add_paragraph()
        set_heading(p, line[3:].strip(), 2)
        i += 1
        continue
    if line.startswith("# "):
        p = doc.add_paragraph()
        set_heading(p, line[2:].strip(), 1)
        i += 1
        continue

    # Horizontal rule
    if re.match(r'^-{3,}$', line.strip()):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after  = Pt(6)
        pPr = p._p.get_or_add_pPr()
        pBdr = OxmlElement('w:pBdr')
        bottom = OxmlElement('w:bottom')
        bottom.set(qn('w:val'), 'single')
        bottom.set(qn('w:sz'), '6')
        bottom.set(qn('w:space'), '1')
        bottom.set(qn('w:color'), '3b82f6')
        pBdr.append(bottom)
        pPr.append(pBdr)
        i += 1
        continue

    # Fenced code block
    if line.startswith("```"):
        code_lines = []
        i += 1
        while i < len(lines) and not lines[i].startswith("```"):
            code_lines.append(lines[i])
            i += 1
        i += 1  # skip closing ```
        p = doc.add_paragraph()
        run = p.add_run("\n".join(code_lines))
        run.font.name = "Courier New"
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0x1e, 0x40, 0xaf)
        p.paragraph_format.left_indent = Inches(0.3)
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after  = Pt(8)
        # Light blue background via shading on the paragraph
        pPr = p._p.get_or_add_pPr()
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), 'f0f9ff')
        pPr.append(shd)
        continue

    # Table
    if line.startswith("|"):
        # Collect all table rows
        table_lines = []
        while i < len(lines) and lines[i].startswith("|"):
            table_lines.append(lines[i])
            i += 1
        # Remove separator row (|----|)
        table_lines = [r for r in table_lines if not re.match(r'^\|[-| :]+\|$', r)]
        if not table_lines:
            continue
        # Parse cells
        rows = []
        for tl in table_lines:
            cells = [c.strip() for c in tl.strip().strip("|").split("|")]
            rows.append(cells)
        if not rows:
            continue
        ncols = max(len(r) for r in rows)
        tbl = doc.add_table(rows=len(rows), cols=ncols)
        tbl.style = "Table Grid"
        for ri, row_data in enumerate(rows):
            row = tbl.rows[ri]
            for ci, cell_text in enumerate(row_data):
                if ci >= ncols:
                    break
                cell = row.cells[ci]
                cell.text = ""
                p = cell.paragraphs[0]
                cell_text_clean = re.sub(r'\*\*([^*]+)\*\*', r'\1', cell_text)
                cell_text_clean = re.sub(r'`([^`]+)`', r'\1', cell_text_clean)
                cell_text_clean = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', cell_text_clean)
                run = p.add_run(cell_text_clean)
                run.font.size = Pt(9)
                if ri == 0:
                    run.bold = True
                    run.font.color.rgb = RGBColor(0xff, 0xff, 0xff)
            if ri == 0:
                shade_row(row, "1e3a8a")
            elif ri % 2 == 0:
                shade_row(row, "f1f5f9")
        doc.add_paragraph()
        continue

    # Bullet list
    if line.startswith("- ") or line.startswith("* "):
        p = doc.add_paragraph(style="List Bullet")
        add_inline_formatting(p, line[2:].strip())
        i += 1
        continue

    # Numbered list
    if re.match(r'^\d+\. ', line):
        p = doc.add_paragraph(style="List Number")
        add_inline_formatting(p, re.sub(r'^\d+\. ', '', line))
        i += 1
        continue

    # Blockquote
    if line.startswith("> "):
        p = doc.add_paragraph()
        add_inline_formatting(p, line[2:].strip())
        p.paragraph_format.left_indent = Inches(0.4)
        p.runs[0].italic = True if p.runs else False
        i += 1
        continue

    # Empty line
    if line.strip() == "":
        i += 1
        continue

    # Normal paragraph
    p = doc.add_paragraph()
    add_inline_formatting(p, line.strip())
    i += 1

doc.save(OUT)
print(f"Saved: {OUT.resolve()}")
