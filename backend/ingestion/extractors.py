import os
import re
import base64
import logging
from typing import List, Dict, Any, Tuple, Optional
from ingestion import ExtractedContent, NarrativeBlock, TableBlock, VisualBlock, DocumentStats

logger = logging.getLogger(__name__)

def _clean_cell_text(cell: Any) -> str:
    return str(cell if cell is not None else "").strip().replace("\n", " ")


def _clean_row_cells(row: List[Any]) -> List[str]:
    return [_clean_cell_text(cell) for cell in row]


def _is_likely_continuation_row(row: List[Any], prev_headers: List[str]) -> bool:
    cleaned = _clean_row_cells(row)
    if not cleaned or len(cleaned) != len(prev_headers):
        return False
    if [c.lower() for c in cleaned] == [h.lower() for h in prev_headers]:
        return False
    if any(re.search(r"[\d$€£%]", c) for c in cleaned if c):
        return True
    if any(not c or len(c) > 35 for c in cleaned):
        return True
    return False


def table_to_markdown(table: List[List[Any]]) -> str:
    if not table or not table[0]:
        return ""
    clean_table = []
    for row in table:
        clean_table.append([_clean_cell_text(cell).replace("|", "\\|") for cell in row])
        
    headers = clean_table[0]
    if not any(headers):
        headers = [f"Column {i+1}" for i in range(len(headers))]
        
    markdown = f"| {' | '.join(headers)} |\n"
    markdown += f"| {' | '.join(['---'] * len(headers))} |\n"
    
    for row in clean_table[1:]:
        markdown += f"| {' | '.join(row)} |\n"
    return markdown

def table_to_html(table: List[List[Any]]) -> str:
    if not table or not table[0]:
        return ""
    clean_table = []
    for row in table:
        clean_table.append([str(cell or "").strip().replace("\n", " ") for cell in row])
        
    headers = clean_table[0]
    if not any(headers):
        headers = [f"Column {i+1}" for i in range(len(headers))]
        
    html = "<table border='1' class='extracted-table'>\n  <thead>\n    <tr>\n"
    for h in headers:
        html += f"      <th>{h}</th>\n"
    html += "    </tr>\n  </thead>\n  <tbody>\n"
    
    for row in clean_table[1:]:
        html += "    <tr>\n"
        for cell in row:
            html += f"      <td>{cell}</td>\n"
        html += "    </tr>\n"
    html += "  </tbody>\n</table>"
    return html

def validate_file_magic(first_chunk: bytes, filename: str) -> Tuple[bool, str]:
    """
    Validates file magic signatures against extension.
    Rejects dangerous executables and mismatched formats (NR-2.2-B-T02).
    """
    ext = os.path.splitext(filename)[1].lower()
    
    # Reject dangerous executable headers
    if first_chunk.startswith(b"MZ"):  # DOS/Windows PE EXE/DLL
        return False, "Executable binaries (.exe/.dll) are not permitted"
    if first_chunk.startswith(b"\x7fELF"):  # Linux ELF binary
        return False, "Executable binaries (ELF) are not permitted"
    if first_chunk.startswith(b"\xca\xfe\xba\xbe"):  # Java class / Mach-O
        return False, "Binary executable format is not permitted"
    if first_chunk.startswith(b"#!"):  # Shell script
        return False, "Shell scripts are not permitted as documents"
        
    if ext == ".pdf":
        if not first_chunk.startswith(b"%PDF-"):
            return False, "File does not match valid PDF magic signature (%PDF-)"
    elif ext in [".docx", ".xlsx", ".pptx"]:
        if not first_chunk.startswith(b"PK\x03\x04"):
            return False, f"File with extension {ext} is not a valid zip container"
            
    return True, "Valid"

MAX_PAGE_BUDGET = 100
PDF_DEADLINE_SECONDS = 60.0
MAX_ROW_BUDGET = 50000
MIN_VISION_IMAGE_WIDTH = 200
MIN_VISION_IMAGE_HEIGHT = 120
DEFAULT_MAX_VISION_FIGURES_PER_DOC = 8

def extract_pdf_split_router(
    file_path: str,
    gemini_api_key: Optional[str] = None,
    enable_vision: bool = True,
    max_vision_figures: Optional[int] = None,
) -> ExtractedContent:
    import fitz  # PyMuPDF
    import pdfplumber
    import time
    from services.llm_generation_service import has_any_vision_key, generate_multimodal_vision
    from services.upload_security import inspect_pdf_active_content

    if os.path.isfile(file_path):
        inspect_pdf_active_content(file_path)

    content = ExtractedContent()
    content.stats.partial_extraction = False
    content.stats.skipped_vision_count = 0
    content.stats.skipped_pages = 0
    doc_pdf = fitz.open(file_path)
    total_pages = len(doc_pdf)
    content.stats.total_pages = total_pages

    table_ref_counter = 1
    figure_ref_counter = 1
    vision_calls_used = 0
    prev_page_last_table_headers: Optional[List[str]] = None
    prev_table_page: Optional[int] = None
    if max_vision_figures is None:
        raw_max = os.getenv("MAX_VISION_FIGURES_PER_DOC", str(DEFAULT_MAX_VISION_FIGURES_PER_DOC))
        try:
            max_fig_budget = max(0, int(raw_max))
        except ValueError:
            max_fig_budget = DEFAULT_MAX_VISION_FIGURES_PER_DOC
    else:
        max_fig_budget = max(0, max_vision_figures)
    seen_xrefs = set()
    start_time = time.time()

    pages_to_process = min(total_pages, MAX_PAGE_BUDGET)
    if total_pages > MAX_PAGE_BUDGET:
        content.stats.partial_extraction = True
        content.stats.skipped_pages = total_pages - pages_to_process
        print(f"[FastPath] PDF exceeds maximum budget of {MAX_PAGE_BUDGET} pages. Processing capped at {pages_to_process} pages.")

    with pdfplumber.open(file_path) as pdf:
        for page_idx in range(pages_to_process):
            if time.time() - start_time > PDF_DEADLINE_SECONDS:
                content.stats.partial_extraction = True
                content.stats.skipped_pages = pages_to_process - page_idx
                print(f"[FastPath] Extraction deadline exceeded ({PDF_DEADLINE_SECONDS}s). Halting extraction at page {page_idx + 1}.")
                break
            page_num = page_idx + 1
            fitz_page = doc_pdf[page_idx]
            plumber_page = pdf.pages[page_idx]

            # Pre-flight check: extract text length
            raw_text: str = str(fitz_page.get_text() or "")
            clean_text_len = len(raw_text.strip())

            # Fast-path if text length > 100
            if clean_text_len > 100:
                # Fast CPU Path
                # Extract tables using pdfplumber
                try:
                    tables = plumber_page.extract_tables()
                    if tables:
                        current_page_last_headers: Optional[List[str]] = None
                        for tbl_idx, tbl in enumerate(tables):
                            if not tbl or not tbl[0]:
                                continue
                            if (
                                tbl_idx == 0
                                and prev_page_last_table_headers
                                and prev_table_page == page_num - 1
                                and _is_likely_continuation_row(tbl[0], prev_page_last_table_headers)
                            ):
                                effective_tbl = [prev_page_last_table_headers] + tbl
                            else:
                                effective_tbl = tbl

                            hdr_row = _clean_row_cells(effective_tbl[0])
                            if any(hdr_row):
                                current_page_last_headers = hdr_row

                            md_tbl = table_to_markdown(effective_tbl)
                            html_tbl = table_to_html(effective_tbl)
                            if html_tbl:
                                ref_id = f"TABLE_REF_{table_ref_counter:03d}"
                                table_ref_counter += 1

                                tbl_block = TableBlock(
                                    html_content=html_tbl,
                                    reference_id=ref_id,
                                    page_number=page_num,
                                    table_index=content.stats.table_count + 1,
                                    raw_markdown=md_tbl
                                )
                                content.table_chunks.append(tbl_block)
                                content.placeholders[ref_id] = html_tbl
                                content.stats.table_count += 1

                                # Anchor placeholder into text
                                raw_text += f"\n\n[[{ref_id}]]\n\n"
                        if current_page_last_headers:
                            prev_page_last_table_headers = current_page_last_headers
                            prev_table_page = page_num
                except Exception as tbl_err:
                    print(f"[FastPath] Table extraction error on p.{page_num}: {tbl_err}")

                # Check for standalone figures / embedded charts
                try:
                    image_list = fitz_page.get_images(full=True)
                    if image_list:
                        content.stats.image_count += len(image_list)
                        for img_info in image_list:
                            xref = img_info[0]
                            if xref in seen_xrefs:
                                continue
                            seen_xrefs.add(xref)

                            if not enable_vision or vision_calls_used >= max_fig_budget:
                                if vision_calls_used >= max_fig_budget:
                                    content.stats.partial_extraction = True
                                    content.stats.skipped_vision_count += 1
                                continue

                            base_img = doc_pdf.extract_image(xref)
                            if not base_img:
                                continue
                            width = int(base_img.get("width") or 0)
                            height = int(base_img.get("height") or 0)
                            if width < MIN_VISION_IMAGE_WIDTH or height < MIN_VISION_IMAGE_HEIGHT:
                                continue

                            if not has_any_vision_key(gemini_api_key):
                                content.stats.partial_extraction = True
                                content.stats.skipped_vision_count += 1
                                continue

                            img_bytes = base_img.get("image")
                            if not img_bytes:
                                continue
                            ext = (base_img.get("ext") or "").lower()
                            if ext != "png":
                                pix = fitz.Pixmap(img_bytes)
                                if pix.alpha or (pix.n - pix.alpha > 3):
                                    pix = fitz.Pixmap(fitz.csRGB, pix)
                                img_bytes = pix.tobytes("png")

                            img_b64 = base64.b64encode(img_bytes).decode("utf-8")
                            chart_prompt = (
                                "Analyze this embedded chart, diagram, or figure from a business/technical PDF. "
                                "Extract all visible titles, axis labels, legends, series values, percentages, "
                                "thresholds, and key takeaways concisely in plain text or Markdown."
                            )
                            try:
                                vision_calls_used += 1
                                desc = generate_multimodal_vision(
                                    chart_prompt,
                                    image_b64_list=[img_b64],
                                    api_key=gemini_api_key,
                                )
                                if desc and not desc.startswith("Sorry, all AI providers"):
                                    clean_desc = desc.strip()
                                    ref_id = f"FIGURE_REF_{figure_ref_counter:03d}"
                                    figure_ref_counter += 1
                                    content.visual_chunks.append(
                                        VisualBlock(
                                            description=clean_desc,
                                            reference_id=ref_id,
                                            page_number=page_num,
                                            visual_type="chart",
                                        )
                                    )
                                    content.placeholders[ref_id] = clean_desc
                                    raw_text += f"\n\n[[{ref_id}]]\n\n"
                            except Exception as vis_err:
                                logger.warning(f"[FastPath] Vision figure extraction failed on p.{page_num}: {vis_err}")
                except Exception as img_err:
                    logger.warning(f"[FastPath] Image inspection failed on p.{page_num}: {img_err}")

                content.narrative_chunks.append(NarrativeBlock(
                    text=raw_text,
                    page_number=page_num
                ))
            else:
                # Visual Escalation Path (Scanned or visually dense page)
                content.stats.visual_pages += 1
                page_text: str = raw_text

                if not enable_vision or vision_calls_used >= max_fig_budget or not has_any_vision_key(gemini_api_key):
                    content.stats.partial_extraction = True
                    content.stats.skipped_vision_count += 1
                else:
                    try:
                        pix = fitz_page.get_pixmap(dpi=180)
                        img_bytes = pix.tobytes("png")
                        img_b64 = base64.b64encode(img_bytes).decode("utf-8")

                        ocr_prompt = (
                            "Perform high-precision OCR on this document page. Reconstruct all narrative text, "
                            "section headings, and tabular data into clean Markdown formatting. "
                            "Describe any key visual figures or charts present."
                        )
                        vision_calls_used += 1
                        raw_ocr = generate_multimodal_vision(
                            ocr_prompt,
                            image_b64_list=[img_b64],
                            api_key=gemini_api_key,
                        )
                        if raw_ocr and not raw_ocr.startswith("Sorry, all AI providers"):
                            clean_ocr = raw_ocr.strip()
                            ref_id = f"FIGURE_REF_{figure_ref_counter:03d}"
                            figure_ref_counter += 1
                            content.visual_chunks.append(
                                VisualBlock(
                                    description=clean_ocr,
                                    reference_id=ref_id,
                                    page_number=page_num,
                                    visual_type="scanned_page",
                                )
                            )
                            content.placeholders[ref_id] = clean_ocr
                            # Keep OCR text in narrative_chunks for downstream text extractors; semantic_chunker dedupes scanned_page visual_chunks
                            page_text = (
                                f"[Scanned Page {page_num} OCR & Visual Parsing]\n"
                                f"{clean_ocr}\n\n"
                                f"[[{ref_id}]]\n\n"
                            )
                    except Exception as vis_err:
                        content.stats.partial_extraction = True
                        content.stats.skipped_vision_count += 1
                        logger.warning(f"[VisualPath] Vision OCR failed on page {page_num}: {vis_err}")

                content.narrative_chunks.append(NarrativeBlock(
                    text=page_text,
                    page_number=page_num
                ))

            content.stats.pages_processed += 1

    doc_pdf.close()
    return content

def _extract_docx_stdlib(file_path: str) -> ExtractedContent:
    """Stdlib OOXML fallback when python-docx is not installed."""
    import zipfile
    import xml.etree.ElementTree as ET

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    content = ExtractedContent()
    full_text: List[str] = []
    current_heading: Optional[str] = None
    table_ref_counter = 1

    with zipfile.ZipFile(file_path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find("w:body", ns)
    if body is None:
        return content

    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            texts = [t.text for t in child.findall(".//w:t", ns) if t.text]
            para_text = "".join(texts).strip()
            if not para_text:
                continue
            p_style = child.find("./w:pPr/w:pStyle", ns)
            style_val = p_style.attrib.get(f"{{{ns['w']}}}val", "") if p_style is not None else ""
            if style_val.lower().startswith("heading"):
                current_heading = para_text
                full_text.append(f"\n# {para_text}\n")
            else:
                full_text.append(para_text)
        elif tag == "tbl":
            raw_table: List[List[str]] = []
            for tr in child.findall("./w:tr", ns):
                row_cells: List[str] = []
                for tc in tr.findall("./w:tc", ns):
                    cell_texts = [t.text for t in tc.findall(".//w:t", ns) if t.text]
                    row_cells.append("".join(cell_texts).strip())
                if row_cells:
                    raw_table.append(row_cells)
            html_tbl = table_to_html(raw_table)
            md_tbl = table_to_markdown(raw_table)
            if html_tbl:
                ref_id = f"TABLE_REF_{table_ref_counter:03d}"
                table_ref_counter += 1
                content.table_chunks.append(TableBlock(
                    html_content=html_tbl,
                    reference_id=ref_id,
                    page_number=1,
                    table_index=table_ref_counter - 1,
                    raw_markdown=md_tbl,
                ))
                content.placeholders[ref_id] = html_tbl
                content.stats.table_count += 1
                full_text.append(f"\n[[{ref_id}]]\n")

    content.narrative_chunks.append(NarrativeBlock(
        text="\n".join(full_text),
        page_number=1,
        section_heading=current_heading,
    ))
    content.stats.total_pages = 1
    content.stats.pages_processed = 1
    return content


def extract_docx(file_path: str) -> ExtractedContent:
    try:
        import docx
    except ImportError:
        return _extract_docx_stdlib(file_path)

    content = ExtractedContent()
    doc = docx.Document(file_path)
    
    full_text = []
    current_heading = None
    table_ref_counter = 1
    
    for para in doc.paragraphs:
        if para.style and getattr(para.style, "name", None) and para.style.name.startswith('Heading'):
            current_heading = para.text
            full_text.append(f"\n# {para.text}\n")
        elif para.text.strip():
            full_text.append(para.text)
            
    for tbl_idx, table in enumerate(doc.tables):
        raw_table = []
        for row in table.rows:
            raw_table.append([cell.text.strip() for cell in row.cells])
            
        html_tbl = table_to_html(raw_table)
        md_tbl = table_to_markdown(raw_table)
        
        if html_tbl:
            ref_id = f"TABLE_REF_{table_ref_counter:03d}"
            table_ref_counter += 1
            
            content.table_chunks.append(TableBlock(
                html_content=html_tbl,
                reference_id=ref_id,
                page_number=1,
                table_index=tbl_idx + 1,
                raw_markdown=md_tbl
            ))
            content.placeholders[ref_id] = html_tbl
            content.stats.table_count += 1
            full_text.append(f"\n[[{ref_id}]]\n")
            
    text_str = "\n".join(full_text)
    content.narrative_chunks.append(NarrativeBlock(
        text=text_str,
        page_number=1,
        section_heading=current_heading
    ))
    content.stats.total_pages = 1
    content.stats.pages_processed = 1
    return content

def extract_excel_csv(file_path: str, file_ext: Optional[str] = None) -> ExtractedContent:
    import pandas as pd
    content = ExtractedContent()
    
    table_ref_counter = 1
    full_text = []
    
    check_ext = (file_ext or os.path.splitext(file_path)[1]).lower()
    if check_ext == '.csv':
        df_dict = {"Sheet1": pd.read_csv(file_path, nrows=MAX_ROW_BUDGET)}
    else:
        df_dict = pd.read_excel(file_path, sheet_name=None, nrows=MAX_ROW_BUDGET)
        
    for sheet_name, df in df_dict.items():
        if len(df) > MAX_ROW_BUDGET:
            df = df.iloc[:MAX_ROW_BUDGET]
        # Clean NaNs
        df = df.fillna("")
        raw_table = [list(df.columns)] + df.values.tolist()
        
        html_tbl = table_to_html(raw_table)
        md_tbl = table_to_markdown(raw_table)
        
        ref_id = f"TABLE_REF_{table_ref_counter:03d}"
        table_ref_counter += 1
        
        content.table_chunks.append(TableBlock(
            html_content=html_tbl,
            reference_id=ref_id,
            page_number=1,
            table_index=content.stats.table_count + 1,
            raw_markdown=md_tbl
        ))
        content.placeholders[ref_id] = html_tbl
        content.stats.table_count += 1
        
        full_text.append(f"## Sheet: {sheet_name}\n[[{ref_id}]]\n")
        
    content.narrative_chunks.append(NarrativeBlock(
        text="\n".join(full_text),
        page_number=1
    ))
    content.stats.total_pages = 1
    content.stats.pages_processed = 1
    return content

def extract_pptx(file_path: str) -> ExtractedContent:
    import pptx
    content = ExtractedContent()
    prs = pptx.Presentation(file_path)
    
    total_slides = len(prs.slides)
    content.stats.total_pages = total_slides
    table_ref_counter = 1
    
    for idx, slide in enumerate(prs.slides):
        slide_num = idx + 1
        slide_text = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                tf = getattr(shape, "text_frame", None)
                if tf is not None and hasattr(tf, "text"):
                    slide_text.append(str(tf.text))
            if getattr(shape, "has_table", False):
                tbl = getattr(shape, "table", None)
                if tbl is not None and getattr(tbl, "rows", None):
                    raw_table = [
                        [_clean_cell_text(cell.text) for cell in row.cells]
                        for row in tbl.rows
                    ]
                    html_tbl = table_to_html(raw_table)
                    md_tbl = table_to_markdown(raw_table)
                    if html_tbl:
                        ref_id = f"TABLE_REF_{table_ref_counter:03d}"
                        table_ref_counter += 1
                        content.table_chunks.append(
                            TableBlock(
                                html_content=html_tbl,
                                reference_id=ref_id,
                                page_number=slide_num,
                                table_index=content.stats.table_count + 1,
                                raw_markdown=md_tbl,
                            )
                        )
                        content.placeholders[ref_id] = html_tbl
                        content.stats.table_count += 1
                        slide_text.append(f"[[{ref_id}]]")
                
        text_str = f"--- Slide {slide_num} ---\n" + "\n".join(slide_text)
        content.narrative_chunks.append(NarrativeBlock(
            text=text_str,
            page_number=slide_num
        ))
        content.stats.pages_processed += 1
        
    return content

def extract_html_md(file_path: str) -> ExtractedContent:
    content = ExtractedContent()
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        raw_content = f.read()
        
    if file_path.lower().endswith('.html') or file_path.lower().endswith('.htm'):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(raw_content, 'html.parser')
        table_ref_counter = 1
        for tbl_tag in soup.find_all('table'):
            if tbl_tag.parent is None:
                continue
            raw_table: List[List[str]] = []
            for tr in tbl_tag.find_all('tr'):
                cells = [_clean_cell_text(c.get_text(" ", strip=True)) for c in tr.find_all(['th', 'td'])]
                if cells:
                    raw_table.append(cells)
            html_tbl = table_to_html(raw_table)
            md_tbl = table_to_markdown(raw_table)
            if html_tbl:
                ref_id = f"TABLE_REF_{table_ref_counter:03d}"
                table_ref_counter += 1
                content.table_chunks.append(
                    TableBlock(
                        html_content=html_tbl,
                        reference_id=ref_id,
                        page_number=1,
                        table_index=content.stats.table_count + 1,
                        raw_markdown=md_tbl,
                    )
                )
                content.placeholders[ref_id] = html_tbl
                content.stats.table_count += 1
                tbl_tag.replace_with(soup.new_string(f"\n[[{ref_id}]]\n"))
        text_str = soup.get_text(separator="\n")
    else:
        text_str = raw_content
        
    content.narrative_chunks.append(NarrativeBlock(
        text=text_str,
        page_number=1
    ))
    content.stats.total_pages = 1
    content.stats.pages_processed = 1
    return content
