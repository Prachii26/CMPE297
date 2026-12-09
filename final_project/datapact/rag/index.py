"""Parse the data-dictionary PDF (running text and tables) and retrieve passages.

Parsing uses pdfplumber. Each page gives two kinds of chunk:
  text       a paragraph of running prose, outside any table
  table_row  one row of a table, kept with its header so "Maximum = 90" stays attached to "age"

This is the retrieval half of the project's RAG: a PDF with prose and
tables, both parsed into retrievable chunks. There are no images, and the
project does not claim to be multimodal.

Retrieval is TF-IDF with cosine similarity, plus a boost for chunks that name
the column exactly. It is offline, deterministic and fast, which matters more
here than semantic recall: the dictionary is a few pages long and the queries
are column names.

`grounded(quote, page)` is the groundedness check used by the evaluator: a
cited quote counts only if it appears word-for-word in that page's parsed text
or in one of its parsed table rows. Before comparing, whitespace is collapsed,
curly quotes and dashes are made straight, and the case of the quote's first
letter is ignored (quoting from mid-sentence lower-cases it). The match must
start and end on a token boundary, so a quote cut off inside a number
("...the largest value is 435" from "...is 4356") does not count. v1 of this
check had neither the boundary rule nor the normalisation; the adversarial set
in eval/grounding_adversarial.json is what showed both gaps.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PDF = ROOT / "docs" / "data_dictionary" / "adult_data_dictionary.pdf"
SECTION = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


TYPOGRAPHIC = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def canon(text: str) -> str:
    """Whitespace collapsed and typographic quotes and dashes made plain, for quote matching."""
    return norm(text).translate(TYPOGRAPHIC)


def occurs_whole(quote: str, source: str) -> bool:
    """True if `quote` occurs in `source` starting and ending on token boundaries.

    The first letter's case is ignored; everything else must match exactly."""
    if not quote:
        return False
    first = quote[0]
    head = f"[{re.escape(first.lower())}{re.escape(first.upper())}]" if first.isalpha() else re.escape(first)
    for m in re.finditer(head + re.escape(quote[1:]), source):
        before = source[m.start() - 1] if m.start() > 0 else " "
        after = source[m.end()] if m.end() < len(source) else " "
        if (quote[0].isalnum() and before.isalnum()) or (quote[-1].isalnum() and after.isalnum()):
            continue
        return True
    return False


@dataclass
class Chunk:
    id: str
    page: int
    kind: str          # "text" or "table_row"
    section: str
    text: str
    column: str = ""   # the dictionary column a table row or column section is about


class Dictionary:
    def __init__(self, pdf: Path | str = DEFAULT_PDF):
        import pdfplumber
        from datapact import schema
        self.pdf = Path(pdf)
        self.chunks: list[Chunk] = []
        self.page_text: dict[int, str] = {}
        self.page_rows: dict[int, list[str]] = {}
        names = set(schema.ORDER)
        with pdfplumber.open(self.pdf) as doc:
            for pno, page in enumerate(doc.pages, start=1):
                tables = page.find_tables()
                boxes = [t.bbox for t in tables]
                rows_here = []
                for ti, t in enumerate(tables):
                    data = [[norm(c or "") for c in r] for r in t.extract()]
                    if not data:
                        continue
                    header, body = data[0], data[1:]
                    for ri, r in enumerate(body):
                        rendered = " | ".join(r)
                        rows_here.append(rendered)
                        labelled = "; ".join(f"{h} = {v}" for h, v in zip(header, r))
                        col = r[0] if r and r[0] in names else ""
                        self.chunks.append(Chunk(f"p{pno}-t{ti}-r{ri}", pno, "table_row", f"table on page {pno}",
                                                 f"{rendered}  ({labelled})", col))
                self.page_rows[pno] = rows_here

                def outside(obj, boxes=boxes):
                    x0, top = obj.get("x0", 0), obj.get("top", 0)
                    return not any(b[0] - 1 <= x0 <= b[2] + 1 and b[1] - 1 <= top <= b[3] + 1 for b in boxes)

                lines = page.filter(outside).extract_text_lines()
                self.page_text[pno] = norm(" ".join(ln["text"] for ln in lines))
                self._paragraphs(pno, lines, names)

        self._vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self._mat = self._vec.fit_transform([c.text for c in self.chunks])

    def _paragraphs(self, pno, lines, names):
        para, section, last_bottom, col = [], "", None, ""
        heads = {"text": None}

        def flush():
            if para:
                text = norm(" ".join(para))
                self.chunks.append(Chunk(f"p{pno}-x{len([c for c in self.chunks if c.page == pno])}", pno, "text",
                                         section, text, col))
                para.clear()

        for ln in lines:
            t = ln["text"].strip()
            gap = None if last_bottom is None else ln["top"] - last_bottom
            m = SECTION.match(t)
            is_heading = bool(m) and len(t) < 60 and not t.endswith(".")
            if is_heading:
                flush()
                section = t
                tail = t[len(m.group(1)):].strip()
                col = tail if tail in names else ""
            elif gap is not None and gap > 6:
                flush()
                para.append(t)
            else:
                para.append(t)
            last_bottom = ln["bottom"]
        flush()
        del heads

    # ----------------------------------------------------------- retrieval
    def search(self, query: str, k: int = 4, column: str | None = None) -> list[tuple[Chunk, float]]:
        q = self._vec.transform([query])
        sims = (self._mat @ q.T).toarray().ravel()
        if column:
            boost = np.array([0.5 if c.column == column else (0.15 if column in c.text else 0.0) for c in self.chunks])
            sims = sims + boost
        order = np.argsort(-sims)[:k]
        return [(self.chunks[i], float(sims[i])) for i in order]

    def get(self, chunk_id: str) -> Chunk | None:
        return next((c for c in self.chunks if c.id == chunk_id), None)

    def grounded(self, quote: str, page: int) -> bool:
        q = canon(quote)
        if len(q) < 8:
            return False
        if occurs_whole(q, canon(self.page_text.get(page, ""))):
            return True
        return any(occurs_whole(q, canon(r)) for r in self.page_rows.get(page, []))

    def to_records(self) -> list[dict]:
        return [asdict(c) for c in self.chunks]


@lru_cache(maxsize=4)
def load(pdf: str | None = None) -> Dictionary:
    path = Path(pdf) if pdf else DEFAULT_PDF
    if not path.exists() and path == DEFAULT_PDF:
        from datapact.rag.make_dictionary import build
        build(path)
    return Dictionary(path)
