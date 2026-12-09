"""Export the speaker notes in deck/slides.pptx as a recording script, one section per presenter.

    cd final_project
    .\\.venv\\Scripts\\python.exe deck\\build_recording_script.py

Writes deck/recording_script.docx and deck/recording_script.pdf. The text is read from the .pptx itself,
so the script always matches the deck: rebuild the deck first, then run this. Word (through COM, Windows only)
turns the generated HTML into .docx and .pdf, the same way export_pdf.ps1 uses PowerPoint.
"""
from __future__ import annotations

import html
import subprocess
import tempfile
from pathlib import Path

from pptx import Presentation

HERE = Path(__file__).resolve().parent
DECK = HERE / "slides.pptx"
WPM = 150
BLOCKS = [("Yashaswini Dinesh", 1, 9), ("Prachi Gupta", 10, 18), ("Keerthana Murlidharan", 19, 28)]


def slide_title(slide) -> str:
    """The title placeholder if there is one, otherwise the text in the largest font on the slide."""
    if slide.shapes.title is not None and slide.shapes.title.text.strip():
        return slide.shapes.title.text.strip()
    best, best_size = "", 0.0
    for sh in slide.shapes:
        if not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
        if sizes and max(sizes) > best_size:
            best, best_size = sh.text_frame.text.strip(), max(sizes)
    return " ".join(best.split())


def slide_text(slide) -> str:
    return " ".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)


def mmss(words: int) -> str:
    sec = round(words / WPM * 60)
    return f"{sec // 60}:{sec % 60:02d}"


def build_html(slides) -> str:
    total = sum(len(s.notes_slide.notes_text_frame.text.split()) for s in slides)
    parts = [
        "<html><head><meta charset='utf-8'><style>"
        "body{font-family:Calibri,sans-serif;font-size:12pt;line-height:1.35}"
        "h1{font-size:20pt;margin-bottom:2pt} h2{font-size:16pt;margin-top:18pt;margin-bottom:2pt}"
        "h3{font-size:12.5pt;margin-top:12pt;margin-bottom:2pt} p.meta{color:#52514e;margin-top:0}"
        "</style></head><body>",
        "<h1>DataPact: recording script</h1>",
        f"<p class='meta'>Speaker notes exported unchanged from deck/slides.pptx. {len(slides)} slides, "
        f"{total:,} words, {mmss(total)} at {WPM} words a minute.</p>",
    ]
    for i, (who, a, b) in enumerate(BLOCKS):
        block = slides[a - 1:b]
        for n, s in enumerate(block, a):
            # each slide in a block carries its presenter's name (footer, divider or title slide)
            assert who in slide_text(s), (n, who)
        words = sum(len(s.notes_slide.notes_text_frame.text.split()) for s in block)
        style = " style='page-break-before:always'" if i else ""
        parts.append(f"<h2{style}>{html.escape(who)}: slides {a}-{b}</h2>")
        parts.append(f"<p class='meta'>{words} words &middot; {mmss(words)} at {WPM} wpm "
                     f"({words / WPM:.2f} minutes)</p>")
        for n, s in enumerate(block, a):
            notes = s.notes_slide.notes_text_frame.text
            parts.append(f"<h3>Slide {n}: {html.escape(slide_title(s))}</h3>")
            parts.extend(f"<p>{html.escape(para)}</p>" for para in notes.split("\n") if para.strip())
    parts.append("</body></html>")
    return "\n".join(parts)


WORD = r"""
$ErrorActionPreference = "Stop"
$word = New-Object -ComObject Word.Application
try {
    $doc = $word.Documents.Open("{src}", $false, $true)
    $doc.ActiveWindow.View.Type = 3                     # print layout, not web layout
    $doc.SaveAs2("{docx}", 16)                          # wdFormatXMLDocument
    $doc.SaveAs2("{pdf}", 17)                           # wdFormatPDF
    $doc.Close($false)
} finally {
    $word.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
"""


def main() -> None:
    slides = list(Presentation(DECK).slides)
    assert len(slides) == BLOCKS[-1][2], len(slides)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "recording_script.html"
        src.write_text(build_html(slides), encoding="utf-8")
        ps = Path(tmp) / "save.ps1"
        ps.write_text(WORD.replace("{src}", str(src)).replace("{docx}", str(HERE / "recording_script.docx"))
                      .replace("{pdf}", str(HERE / "recording_script.pdf")), encoding="utf-8")
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)], check=True)
    for who, a, b in BLOCKS:
        w = sum(len(s.notes_slide.notes_text_frame.text.split()) for s in slides[a - 1:b])
        print(f"{who}: slides {a}-{b}, {w} words, {mmss(w)}")
    print("wrote", HERE / "recording_script.docx", "and", HERE / "recording_script.pdf")


if __name__ == "__main__":
    main()
