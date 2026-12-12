"""
Track 3 Audit Remediation tests for RAG-01 and RAG-02:
- Markdown table pipe escaping and multi-page continuation header propagation
- Section heading persistence across page breaks in SemanticHierarchicalChunker
- Scanned page OCR deduplication, vision budget tracking, and partial_extraction flag
- PPTX and HTML table preservation as TableBlocks (and HTML-fallback row chunking)
"""

import os
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# Ensure backend/ is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from ingestion import ExtractedContent, NarrativeBlock
from ingestion.extractors import (
    extract_html_md,
    extract_pdf_split_router,
    extract_pptx,
    table_to_markdown,
)
from ingestion.semantic_chunker import SemanticHierarchicalChunker
from routers.documents import table_to_markdown as router_table_to_markdown


class _FakePixmap:
    def tobytes(self, fmt: str = "png") -> bytes:
        return b"\x89PNG\r\n\x1a\nfake"


class _FakeFitzPage:
    def __init__(self, text: str):
        self._text = text

    def get_text(self) -> str:
        return self._text

    def get_images(self, full: bool = True):
        return []

    def get_pixmap(self, dpi: int = 180):
        return _FakePixmap()


class _FakeFitzDoc:
    def __init__(self, pages):
        self._pages = pages

    def __len__(self) -> int:
        return len(self._pages)

    def __getitem__(self, idx: int):
        return self._pages[idx]

    def close(self) -> None:
        pass


class _FakePlumberPage:
    def __init__(self, tables):
        self._tables = tables

    def extract_tables(self):
        return self._tables


class _FakePlumberPDF:
    def __init__(self, pages):
        self.pages = pages

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_table_to_markdown_escapes_pipes_and_propagates_continuation_headers(monkeypatch):
    raw_table = [
        ["Name | Role", "Plan | Tier"],
        ["A | B", "Pro | Annual"],
    ]
    md = table_to_markdown(raw_table)
    assert "A \\| B" in md
    assert "Name \\| Role" in md

    router_md = router_table_to_markdown(raw_table)
    assert "A \\| B" in router_md
    assert "Name \\| Role" in router_md

    # Two-page PDF where page 2 continues page 1's 2-column table without a header row
    page1_text = "Financial Report " * 20
    page2_text = "Financial Report Continued " * 20
    fake_fitz_doc = _FakeFitzDoc([_FakeFitzPage(page1_text), _FakeFitzPage(page2_text)])
    fake_plumber_pdf = _FakePlumberPDF([
        _FakePlumberPage([[["Metric", "Amount"], ["Revenue", "$100"]]]),
        _FakePlumberPage([[["Profit", "$40"], ["EBITDA", "$55"]]]),
    ])

    import fitz
    import pdfplumber
    import services.llm_generation_service as llm_svc

    monkeypatch.setattr(fitz, "open", lambda path: fake_fitz_doc)
    monkeypatch.setattr(pdfplumber, "open", lambda path: fake_plumber_pdf)
    monkeypatch.setattr(llm_svc, "has_any_vision_key", lambda key=None: False)

    extracted = extract_pdf_split_router("dummy.pdf", enable_vision=False)
    assert len(extracted.table_chunks) == 2

    page2_md = extracted.table_chunks[1].raw_markdown or ""
    assert "| Metric | Amount |" in page2_md
    assert "| Profit | $40 |" in page2_md
    assert "| EBITDA | $55 |" in page2_md


def test_section_heading_persists_across_page_breaks():
    extracted = ExtractedContent(
        narrative_chunks=[
            NarrativeBlock(text="# Revenue Policy\nQ1 numbers are finalized and approved.", page_number=1),
            NarrativeBlock(text="Continued details on page two without a new heading.", page_number=2),
        ]
    )

    chunker = SemanticHierarchicalChunker(target_chunk_size=512, chunk_overlap=50)
    parents, children = chunker.chunk_extracted_content(extracted, document_id=42, document_name="policy.pdf")

    page2_parents = [p for p in parents if p.page_number == 2]
    page2_children = [c for c in children if c.page_number == 2]
    assert page2_parents, "Expected a parent chunk for page 2"
    assert page2_children, "Expected a child chunk for page 2"
    assert all(p.section_heading == "Revenue Policy" for p in page2_parents)
    assert all(c.section_heading == "Revenue Policy" for c in page2_children)
    assert all(c.section_heading != "Overview" for c in page2_children)


def test_scanned_page_ocr_not_double_indexed_and_budget_tracked(monkeypatch):
    # Two scanned pages (text length <= 100), vision budget = 1
    fake_fitz_doc = _FakeFitzDoc([_FakeFitzPage(""), _FakeFitzPage("")])
    fake_plumber_pdf = _FakePlumberPDF([_FakePlumberPage([]), _FakePlumberPage([])])

    import fitz
    import pdfplumber
    import services.llm_generation_service as llm_svc

    vision_calls = []

    def _fake_vision(prompt, image_b64_list, api_key=None):
        vision_calls.append(prompt)
        return "Scanned OCR secret phrase ALPHA123"

    monkeypatch.setattr(fitz, "open", lambda path: fake_fitz_doc)
    monkeypatch.setattr(pdfplumber, "open", lambda path: fake_plumber_pdf)
    monkeypatch.setattr(llm_svc, "has_any_vision_key", lambda key=None: True)
    monkeypatch.setattr(llm_svc, "generate_multimodal_vision", _fake_vision)

    extracted = extract_pdf_split_router("scanned.pdf", enable_vision=True, max_vision_figures=1)

    # Budget enforced: only 1 scanned page called vision
    assert len(vision_calls) == 1
    assert getattr(extracted.stats, "partial_extraction", False) is True
    assert getattr(extracted.stats, "skipped_vision_count", 0) >= 1

    # OCR text must NOT be double-indexed into duplicate parent chunks by SemanticHierarchicalChunker
    chunker = SemanticHierarchicalChunker(target_chunk_size=512, chunk_overlap=50)
    parents, _children = chunker.chunk_extracted_content(extracted, document_id=99, document_name="scanned.pdf")
    alpha_parents = [p for p in parents if "ALPHA123" in (p.content or "")]
    assert len(alpha_parents) == 1, f"Expected OCR text indexed once in parent chunks, got {len(alpha_parents)}"


def test_pptx_and_html_tables_preserved(tmp_path: Path, monkeypatch):
    html_file = tmp_path / "report.html"
    html_file.write_text(
        """
        <html>
          <body>
            <h1>Quarterly Summary</h1>
            <p>Intro narrative.</p>
            <table>
              <thead><tr><th>Quarter</th><th>Revenue</th></tr></thead>
              <tbody>
                <tr><td>Q1</td><td>$50M</td></tr>
                <tr><td>Q2</td><td>$65M</td></tr>
              </tbody>
            </table>
          </body>
        </html>
        """,
        encoding="utf-8",
    )

    html_extracted = extract_html_md(str(html_file))
    assert len(html_extracted.table_chunks) == 1
    html_md = html_extracted.table_chunks[0].raw_markdown or ""
    assert "| Quarter | Revenue |" in html_md
    assert "| --- | --- |" in html_md
    assert "| Q1 | $50M |" in html_md
    assert "| Q2 | $65M |" in html_md
    assert "[[TABLE_REF_001]]" in html_extracted.narrative_chunks[0].text

    # Test PPTX shape.has_table extraction with a lightweight mock pptx module
    class _FakeCell:
        def __init__(self, text: str):
            self.text = text

    class _FakeRow:
        def __init__(self, cells):
            self.cells = [_FakeCell(c) for c in cells]

    class _FakeTable:
        def __init__(self, rows):
            self.rows = [_FakeRow(r) for r in rows]

    class _FakeShape:
        def __init__(self, text=None, table=None):
            self.has_text_frame = text is not None
            self.text_frame = types.SimpleNamespace(text=text) if text is not None else None
            self.has_table = table is not None
            self.table = table

    class _FakeSlide:
        def __init__(self, shapes):
            self.shapes = shapes

    class _FakePresentation:
        def __init__(self, path):
            self.slides = [
                _FakeSlide([
                    _FakeShape(text="KPI Slide"),
                    _FakeShape(table=_FakeTable([["Region", "Sales"], ["NA", "120"], ["EU", "95"]])),
                ])
            ]

    fake_pptx_mod = types.ModuleType("pptx")
    fake_pptx_mod.Presentation = _FakePresentation
    monkeypatch.setitem(sys.modules, "pptx", fake_pptx_mod)

    pptx_extracted = extract_pptx("deck.pptx")
    assert len(pptx_extracted.table_chunks) == 1
    pptx_md = pptx_extracted.table_chunks[0].raw_markdown or ""
    assert "| Region | Sales |" in pptx_md
    assert "| NA | 120 |" in pptx_md
    assert "| EU | 95 |" in pptx_md
    assert "[[TABLE_REF_001]]" in pptx_extracted.narrative_chunks[0].text

    # Verify HTML table fallback in SemanticHierarchicalChunker._split_markdown_table
    html_tbl = (
        "<table><thead><tr><th>Col A</th><th>Col B</th></tr></thead>"
        "<tbody>"
        + "".join(f"<tr><td>Row {i} A</td><td>Value {i} B</td></tr>" for i in range(15))
        + "</tbody></table>"
    )
    slices = SemanticHierarchicalChunker._split_markdown_table(html_tbl, max_chunk_size=120)
    assert len(slices) > 1
    assert all("| Col A | Col B |" in s for s in slices)
