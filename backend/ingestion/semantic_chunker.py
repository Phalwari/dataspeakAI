"""
DataSpeakAI — Semantic & Hierarchical Document Chunker (Phase 7: Task 7.2.2)

Splits document text into a two-level hierarchical representation:
- Level 0 (Parent Chunks): Cohesive logical sections, subsections, and complete tables preserving broad context.
- Level 1 (Child Chunks): Granular chunks (~300-500 tokens) with high semantic precision for vector retrieval.
"""

import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple


_CONTEXTUAL_HEADER_RE = re.compile(r"^\[Document:\s*[^\n]+\]\r?\n")


def format_contextual_header(
    doc_name: str,
    section_heading: Optional[str] = None,
    page_number: Optional[int] = None,
) -> str:
    """Build a deterministic contextual breadcrumb header for FAISS/BM25 indexing."""
    clean_doc = (doc_name or "document").strip()
    clean_section = (section_heading or "Overview").strip() or "Overview"
    if page_number is not None:
        return f"[Document: {clean_doc} | Section: {clean_section} | Page: {page_number}]"
    return f"[Document: {clean_doc} | Section: {clean_section}]"


_REF_ID_RE = re.compile(r"(TABLE|FIGURE)_REF_(\d+)")
_REF_PLACEHOLDER_RE = re.compile(r"\[\[\s*(TABLE|FIGURE)_REF_(\d+)\s*\]\]")


def ref_placeholder_label(ref_id: Optional[str], page_number: Optional[int] = None) -> str:
    """Readable label for an extractor reference id: ``TABLE_REF_014`` -> ``Table 14, p.3``."""
    match = _REF_ID_RE.fullmatch((ref_id or "").strip())
    if not match:
        return ref_id or ""
    kind = "Table" if match.group(1) == "TABLE" else "Figure"
    label = f"{kind} {int(match.group(2))}"
    return f"{label}, p.{page_number}" if page_number is not None else label


def replace_ref_placeholders(text: str, pages: Optional[Dict[str, Optional[int]]] = None) -> str:
    """Replace ``[[TABLE_REF_nnn]]`` / ``[[FIGURE_REF_nnn]]`` anchors with ``(see Table N, p.X)``.

    ``pages`` maps a reference id to its page number (from the extracted table and
    visual blocks); the page is omitted when unknown.
    """
    if not text:
        return text or ""
    pages = pages or {}

    def _sub(match: "re.Match[str]") -> str:
        ref_id = f"{match.group(1)}_REF_{match.group(2)}"
        return f"(see {ref_placeholder_label(ref_id, pages.get(ref_id))})"

    return _REF_PLACEHOLDER_RE.sub(_sub, text)


def strip_ref_placeholders(text: str) -> str:
    """Remove any leftover ``[[TABLE_REF_nnn]]`` / ``[[FIGURE_REF_nnn]]`` anchors from display text.

    Used for KB search results and chat citation snippets of chunks indexed
    before placeholders were replaced at chunking time (no re-index needed).
    """
    if not text:
        return text or ""
    cleaned = _REF_PLACEHOLDER_RE.sub("", text)
    if cleaned == text:
        return text
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def strip_contextual_header(text: str) -> str:
    """Remove a leading contextual breadcrumb header when hydrating clean display snippets."""
    if not text:
        return ""
    return _CONTEXTUAL_HEADER_RE.sub("", text, count=1)


@dataclass
class SemanticChunkSpec:
    content: str
    hierarchy_level: int  # 0 = parent (section/table), 1 = child (granular leaf)
    content_type: str     # "text" | "table" | "image"
    section_heading: Optional[str] = None
    page_number: Optional[int] = None
    reference_id: Optional[str] = None
    parent_local_index: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    indexed_content: Optional[str] = None


class SemanticHierarchicalChunker:
    """
    Boundary-aware hierarchical document chunker preserving markdown sections,
    tables, and narrative flows intact.
    """

    def __init__(self, target_chunk_size: int = 512, chunk_overlap: int = 50):
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        self.chunk_size = target_chunk_size
        self.chunk_overlap = chunk_overlap
        self.child_splitter = RecursiveCharacterTextSplitter(
            chunk_size=target_chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", ". ", "; ", " ", ""]
        )

    def _split_into_sections(self, text: str) -> List[Tuple[Optional[str], str]]:
        """
        Splits text by markdown section headings (#, ##, ###, ====, ----).
        Returns list of (section_heading, section_body).
        """
        lines = text.splitlines()
        sections: List[Tuple[Optional[str], List[str]]] = []
        current_heading: Optional[str] = None
        current_lines: List[str] = []

        header_regex = re.compile(r'^(#{1,4}\s+.+|[A-Z0-9\s]{4,}:|Section\s+\d+:?.*)$', re.IGNORECASE)

        for line in lines:
            stripped = line.strip()
            if header_regex.match(stripped) and len(stripped) < 120:
                if current_lines:
                    sections.append((current_heading, current_lines))
                    current_lines = []
                current_heading = stripped.lstrip("#").strip()
            else:
                current_lines.append(line)

        if current_lines:
            sections.append((current_heading, current_lines))

        result: List[Tuple[Optional[str], str]] = []
        for heading, s_lines in sections:
            body = "\n".join(s_lines).strip()
            if body:
                result.append((heading, body))

        if not result and text.strip():
            result.append((None, text.strip()))

        return result

    @staticmethod
    def _split_markdown_table(table_text: str, max_chunk_size: int) -> List[str]:
        """Split a markdown pipe table (or HTML table fallback) into row-batched slices preserving header + separator."""
        stripped = (table_text or "").strip()
        if not stripped:
            return []

        if "<table" in stripped.lower():
            try:
                from bs4 import BeautifulSoup
                from ingestion.extractors import table_to_markdown

                soup = BeautifulSoup(stripped, "html.parser")
                raw_rows: List[List[str]] = []
                for tr in soup.find_all("tr"):
                    cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                    if cells:
                        raw_rows.append(cells)
                if raw_rows:
                    stripped = table_to_markdown(raw_rows).strip()
            except Exception:
                pass

        if len(stripped) <= max_chunk_size:
            return [stripped] if stripped else []

        lines = [line.strip() for line in stripped.splitlines() if line.strip()]
        if len(lines) < 3 or not (lines[0].startswith("|") and lines[1].startswith("|") and "---" in lines[1]):
            return [stripped]

        header_block = f"{lines[0]}\n{lines[1]}"
        data_rows = lines[2:]
        slices: List[str] = []
        current_rows: List[str] = []
        current_len = len(header_block)

        for row in data_rows:
            row_cost = len(row) + 1
            if current_rows and current_len + row_cost > max_chunk_size:
                slices.append(header_block + "\n" + "\n".join(current_rows))
                current_rows = [row]
                current_len = len(header_block) + row_cost
            else:
                current_rows.append(row)
                current_len += row_cost

        if current_rows:
            slices.append(header_block + "\n" + "\n".join(current_rows))

        return slices or [stripped]

    def chunk_extracted_content(
        self,
        extracted_content: Any,
        document_id: int,
        document_name: str
    ) -> Tuple[List[SemanticChunkSpec], List[SemanticChunkSpec]]:
        """
        Processes ExtractedContent into (parent_chunks, child_chunks).
        Parent chunks carry hierarchy_level = 0.
        Child chunks carry hierarchy_level = 1 and parent_local_index referencing parent list.
        """
        parents: List[SemanticChunkSpec] = []
        children: List[SemanticChunkSpec] = []

        # Page numbers of extracted tables/figures, used to turn their text anchors
        # ([[TABLE_REF_014]]) into readable references before splitting.
        ref_pages: Dict[str, Optional[int]] = {}
        for ref_block in list(getattr(extracted_content, "table_chunks", []) or []) + list(
            getattr(extracted_content, "visual_chunks", []) or []
        ):
            ref = getattr(ref_block, "reference_id", None)
            if ref:
                ref_pages[ref] = getattr(ref_block, "page_number", None)

        # 1. Process Narrative Blocks
        narrative_blocks = getattr(extracted_content, "narrative_chunks", [])
        current_heading: Optional[str] = None
        for block in narrative_blocks:
            block_text = replace_ref_placeholders(getattr(block, "text", ""), ref_pages)
            page_num = getattr(block, "page_number", None)
            base_heading = getattr(block, "section_heading", None)
            if base_heading:
                current_heading = base_heading

            sections = self._split_into_sections(block_text)
            for heading, sec_body in sections:
                if heading:
                    current_heading = heading
                effective_heading = heading or base_heading or current_heading or "Overview"
                p_idx = len(parents)

                # Parent chunk: Full section
                parent_chunk = SemanticChunkSpec(
                    content=sec_body,
                    hierarchy_level=0,
                    content_type="text",
                    section_heading=effective_heading,
                    page_number=page_num,
                    metadata={
                        "document_id": document_id,
                        "source": document_name,
                        "page_number": page_num,
                        "content_type": "text",
                        "section_heading": effective_heading,
                        "hierarchy_level": 0
                    }
                )
                parents.append(parent_chunk)

                # Child chunks: Sub-divided for vector precision
                sub_texts = self.child_splitter.split_text(sec_body)
                if not sub_texts:
                    sub_texts = [sec_body]

                for sub in sub_texts:
                    header = format_contextual_header(document_name, effective_heading, page_num)
                    child_chunk = SemanticChunkSpec(
                        content=sub,
                        hierarchy_level=1,
                        content_type="text",
                        section_heading=effective_heading,
                        page_number=page_num,
                        parent_local_index=p_idx,
                        metadata={
                            "document_id": document_id,
                            "source": document_name,
                            "page_number": page_num,
                            "content_type": "text",
                            "section_heading": effective_heading,
                            "hierarchy_level": 1
                        },
                        indexed_content=f"{header}\n{sub}",
                    )
                    children.append(child_chunk)

        # 2. Process Tables (Preserve table structure as Level 0 parent)
        table_blocks = getattr(extracted_content, "table_chunks", [])
        for tbl in table_blocks:
            tbl_html = getattr(tbl, "html_content", "") or ""
            tbl_md = getattr(tbl, "raw_markdown", None) or getattr(tbl, "markdown", None) or ""
            parent_tbl_content = tbl_html or tbl_md
            child_tbl_source = tbl_md or tbl_html
            p_num = getattr(tbl, "page_number", None)
            ref_id = getattr(tbl, "reference_id", None)
            tbl_heading = ref_placeholder_label(ref_id) if ref_id else "Extracted Table"

            p_idx = len(parents)
            parent_table = SemanticChunkSpec(
                content=parent_tbl_content,
                hierarchy_level=0,
                content_type="table",
                section_heading=tbl_heading,
                page_number=p_num,
                reference_id=ref_id,
                metadata={
                    "document_id": document_id,
                    "source": document_name,
                    "page_number": p_num,
                    "content_type": "table",
                    "reference_id": ref_id,
                    "hierarchy_level": 0
                }
            )
            parents.append(parent_table)

            # Tables can also be indexed as header-preserved child slices
            tbl_slices = self._split_markdown_table(child_tbl_source, self.chunk_size)
            tbl_header = format_contextual_header(document_name, tbl_heading, p_num)
            for tbl_slice in tbl_slices:
                child_table = SemanticChunkSpec(
                    content=tbl_slice,
                    hierarchy_level=1,
                    content_type="table",
                    section_heading=tbl_heading,
                    page_number=p_num,
                    reference_id=ref_id,
                    parent_local_index=p_idx,
                    metadata={
                        "document_id": document_id,
                        "source": document_name,
                        "page_number": p_num,
                        "content_type": "table",
                        "reference_id": ref_id,
                        "hierarchy_level": 1
                    },
                    indexed_content=f"{tbl_header}\n{tbl_slice}",
                )
                children.append(child_table)

        # 3. Process Visual Blocks (OCR & diagrams)
        narrative_texts_by_page = {
            getattr(b, "page_number", None): getattr(b, "text", "") or ""
            for b in narrative_blocks
        }
        visual_blocks = getattr(extracted_content, "visual_chunks", [])
        for vis in visual_blocks:
            desc = getattr(vis, "description", "")
            p_num = getattr(vis, "page_number", None)
            ref_id = getattr(vis, "reference_id", None)
            if (
                getattr(vis, "visual_type", "") == "scanned_page"
                and desc
                and desc.strip() in (narrative_texts_by_page.get(p_num) or "")
            ):
                continue

            p_idx = len(parents)
            parent_vis = SemanticChunkSpec(
                content=desc,
                hierarchy_level=0,
                content_type="image",
                page_number=p_num,
                reference_id=ref_id,
                metadata={
                    "document_id": document_id,
                    "source": document_name,
                    "page_number": p_num,
                    "content_type": "image",
                    "reference_id": ref_id,
                    "hierarchy_level": 0
                }
            )
            parents.append(parent_vis)

            vis_heading = ref_placeholder_label(ref_id) if ref_id else "Visual Figure"
            vis_header = format_contextual_header(document_name, vis_heading, p_num)
            child_vis = SemanticChunkSpec(
                content=desc,
                hierarchy_level=1,
                content_type="image",
                page_number=p_num,
                reference_id=ref_id,
                parent_local_index=p_idx,
                metadata={
                    "document_id": document_id,
                    "source": document_name,
                    "page_number": p_num,
                    "content_type": "image",
                    "reference_id": ref_id,
                    "hierarchy_level": 1
                },
                indexed_content=f"{vis_header}\n{desc}",
            )
            children.append(child_vis)

        return parents, children

    def chunk_raw_text(
        self,
        raw_text: str,
        document_id: int = 1,
        document_name: str = "document.txt",
        source_name: Optional[str] = None,
        page_number: Optional[int] = 1,
        **kwargs
    ) -> Tuple[List[SemanticChunkSpec], List[SemanticChunkSpec]]:
        """
        Convenience method to chunk raw text or markdown strings into parent and child chunks.
        Recognizes markdown sections (#, ##) and markdown tables.
        """
        doc_name = source_name or document_name
        parents: List[SemanticChunkSpec] = []
        children: List[SemanticChunkSpec] = []

        sections = self._split_into_sections(raw_text)
        for heading, sec_body in sections:
            effective_heading = heading or "Overview"
            
            # Check if sec_body contains markdown table
            lines = sec_body.splitlines()
            table_lines = [l for l in lines if l.strip().startswith("|")]
            non_table_lines = [l for l in lines if not l.strip().startswith("|")]

            if table_lines and len(table_lines) >= 2:
                # Add table parent & child
                table_content = "\n".join(table_lines)
                p_idx = len(parents)
                parent_tbl = SemanticChunkSpec(
                    content=table_content,
                    hierarchy_level=0,
                    content_type="table",
                    section_heading=f"{effective_heading} Table",
                    page_number=page_number,
                    metadata={
                        "document_id": document_id,
                        "source": doc_name,
                        "page_number": page_number,
                        "content_type": "table",
                        "section_heading": f"{effective_heading} Table",
                        "hierarchy_level": 0
                    }
                )
                parents.append(parent_tbl)
                tbl_header = format_contextual_header(doc_name, f"{effective_heading} Table", page_number)
                for tbl_slice in self._split_markdown_table(table_content, self.chunk_size):
                    child_tbl = SemanticChunkSpec(
                        content=tbl_slice,
                        hierarchy_level=1,
                        content_type="table",
                        section_heading=f"{effective_heading} Table",
                        page_number=page_number,
                        parent_local_index=p_idx,
                        metadata={
                            "document_id": document_id,
                            "source": doc_name,
                            "page_number": page_number,
                            "content_type": "table",
                            "section_heading": f"{effective_heading} Table",
                            "hierarchy_level": 1
                        },
                        indexed_content=f"{tbl_header}\n{tbl_slice}",
                    )
                    children.append(child_tbl)

            narrative_body = "\n".join(non_table_lines).strip()
            if narrative_body:
                p_idx = len(parents)
                parent_chunk = SemanticChunkSpec(
                    content=narrative_body,
                    hierarchy_level=0,
                    content_type="text",
                    section_heading=effective_heading,
                    page_number=page_number,
                    metadata={
                        "document_id": document_id,
                        "source": doc_name,
                        "page_number": page_number,
                        "content_type": "text",
                        "section_heading": effective_heading,
                        "hierarchy_level": 0
                    }
                )
                parents.append(parent_chunk)

                sub_texts = self.child_splitter.split_text(narrative_body)
                if not sub_texts:
                    sub_texts = [narrative_body]

                for sub in sub_texts:
                    header = format_contextual_header(doc_name, effective_heading, page_number)
                    child_chunk = SemanticChunkSpec(
                        content=sub,
                        hierarchy_level=1,
                        content_type="text",
                        section_heading=effective_heading,
                        page_number=page_number,
                        parent_local_index=p_idx,
                        metadata={
                            "document_id": document_id,
                            "source": doc_name,
                            "page_number": page_number,
                            "content_type": "text",
                            "section_heading": effective_heading,
                            "hierarchy_level": 1
                        },
                        indexed_content=f"{header}\n{sub}",
                    )
                    children.append(child_chunk)

        return parents, children

    # Alias for flexibility
    chunk_document = chunk_raw_text

