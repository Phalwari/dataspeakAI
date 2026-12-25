from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form, BackgroundTasks, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
from typing import Tuple, List, Optional, Dict, Any
from datetime import datetime
import json
import logging
import re
import hashlib
import models, schemas
from database import get_db, SessionLocal
from dependencies import get_current_user, require_source_manager, require_query_executor, require_rag_reader
import os
import io

logger = logging.getLogger(__name__)

# Move heavy imports inside functions to prevent OOM on startup
has_ai_libs = True 

router = APIRouter(prefix="/api/documents", tags=["documents"])

os.makedirs("uploads", exist_ok=True)
os.makedirs("vector_store", exist_ok=True)

# We use a global variable fallback for test doubles/monkeypatching
embeddings_model = None

def _load_hf_embeddings(model_name="all-MiniLM-L6-v2"):
    from services.embedding_provider import get_embedding_provider
    return get_embedding_provider(model_name=model_name)


def _document_embeddings(model_name: str):
    if embeddings_model is not None and getattr(embeddings_model, "model_name", model_name) == model_name:
        return embeddings_model
    return _load_hf_embeddings(model_name)

def _is_flat_vector_index_dir(dir_path: str) -> bool:
    """Returns True for flat FAISS dirs (containing index.faiss) or empty stub dirs, False for non-FAISS dirs (e.g. bm25-only or inactive generation dirs)."""
    if not os.path.isdir(dir_path):
        return False
    if os.path.isfile(os.path.join(dir_path, "index.faiss")):
        return True
    try:
        return len(os.listdir(dir_path)) == 0
    except OSError:
        return False


def resolve_tenant_vector_index_path(tenant_id: int, model_name: str = "all-MiniLM-L6-v2") -> Tuple[str, bool]:
    """
    Resolves the active FAISS vector store path for a tenant.
    Returns (path, exists).
    Checks active generation pointer first (NR-2.2-B-T07), then versioned directory, then legacy un-slugged path.
    """
    from search.generation_manager import IndexGenerationManager
    gen_mgr = IndexGenerationManager(tenant_id, model_name)
    active_path, active_exists = gen_mgr.get_active_generation_path()
    if active_exists:
        return active_path, True

    clean_model = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', model_name or "all-MiniLM-L6-v2").strip("._")
    model_slug = clean_model or "all-MiniLM-L6-v2"
    versioned_path = f"vector_store/tenant_{tenant_id}_{model_slug}"
    legacy_path = f"vector_store/tenant_{tenant_id}"

    if _is_flat_vector_index_dir(versioned_path):
        return versioned_path, True
    if _is_flat_vector_index_dir(legacy_path):
        return legacy_path, True
    return versioned_path, False


def table_to_markdown(table):
    from ingestion.extractors import table_to_markdown as _extractors_table_to_markdown
    return _extractors_table_to_markdown(table)

import uuid
from ingestion.extractors import (
    extract_pdf_split_router, extract_docx, extract_excel_csv, 
    extract_pptx, extract_html_md
)
from search.bm25_index import BM25IndexManager
from search.hybrid import reciprocal_rank_fusion, cross_encoder_rerank

MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB Limit (NR-2.2-B-T02)

def _document_lock(tenant_id: int, document_id: int):
    from contextlib import ExitStack
    from search.generation_manager import ProcessTenantLock, get_tenant_generation_lock
    stack = ExitStack()
    try:
        stack.enter_context(get_tenant_generation_lock(tenant_id, f"document_{document_id}"))
        stack.enter_context(ProcessTenantLock(os.path.join("vector_store", f"tenant_{tenant_id}", f".document_{document_id}.lock")))
        return stack
    except BaseException:
        stack.close()
        raise


def process_document(document_id: int, file_path: str, tenant_id: int, chunk_size: int = 512, chunk_overlap: int = 50, strategy: str = "fixed", db: Optional[Session] = None):
    # Serialize duplicate/retry jobs for the same document across worker processes.
    with _document_lock(tenant_id, document_id):
        return _process_document(document_id, file_path, tenant_id, chunk_size, chunk_overlap, strategy, db)


def _process_document(document_id: int, file_path: str, tenant_id: int, chunk_size: int = 512, chunk_overlap: int = 50, strategy: str = "fixed", db: Optional[Session] = None):
    close_db = False
    if db is None:
        from database import SessionLocal
        db = SessionLocal()
        close_db = True

    doc = db.query(models.Document).filter(models.Document.id == document_id, models.Document.tenant_id == tenant_id, models.Document.is_deleted == False).first()
    if not doc:
        if close_db:
            db.close()
        return

    try:
        from services.storage import storage_service

        resolved_path = file_path
        if not resolved_path or not os.path.exists(resolved_path):
            resolved_path = storage_service.materialize_file(
                tenant_id,
                doc.id,
                doc.content_sha256 or "",
                filename=doc.name,
                storage_key=file_path or doc.storage_key,
            )
        if not resolved_path or not os.path.exists(resolved_path):
            doc.status = "Failed"
            doc.progress_step = "failed"
            doc.error_message = "Original document file not found in storage."
            doc.last_heartbeat_at = datetime.utcnow()
            db.commit()
            return
        file_path = resolved_path

        # Assign job ID and initial step (NR-2.2-B-T03)
        if not doc.ingestion_job_id:
            doc.ingestion_job_id = str(uuid.uuid4())
        doc.progress_step = "parsing"
        doc.status = "Processing"
        doc.progress = 0.1
        doc.last_heartbeat_at = datetime.utcnow()
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(tenant_id)
        except Exception:
            pass

        gemini_api_key = os.getenv("GEMINI_API_KEY")
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".bin" or not ext:
            if doc and doc.name:
                ext = os.path.splitext(doc.name)[1].lower()
            elif doc and doc.file_type:
                ext = f".{doc.file_type.lower()}"
        
        # 1. Extract content based on file extension
        if ext == '.pdf':
            extracted = extract_pdf_split_router(file_path, gemini_api_key)
        elif ext == '.docx':
            extracted = extract_docx(file_path)
        elif ext in ['.xlsx', '.xls', '.csv']:
            extracted = extract_excel_csv(file_path, file_ext=ext)
        elif ext in ['.pptx', '.ppt']:
            extracted = extract_pptx(file_path)
        elif ext in ['.html', '.htm', '.md']:
            extracted = extract_html_md(file_path)
        else:
            # Fallback text extractor
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read()
            from ingestion import ExtractedContent, NarrativeBlock
            extracted = ExtractedContent()
            extracted.narrative_chunks.append(NarrativeBlock(text=text, page_number=1))
            extracted.stats.total_pages = 1
            extracted.stats.pages_processed = 1

        # Update stats on document
        doc.total_pages = extracted.stats.total_pages
        doc.pages_processed = extracted.stats.pages_processed
        doc.visual_pages = extracted.stats.visual_pages
        doc.table_count = extracted.stats.table_count
        doc.image_count = extracted.stats.image_count
        doc.progress_step = "chunking"
        doc.progress = 0.3
        doc.last_heartbeat_at = datetime.utcnow()
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(tenant_id)
        except Exception:
            pass

        # 2. Hierarchical Chunking (Task 7.2.2)
        from ingestion.semantic_chunker import SemanticHierarchicalChunker
        chunker = SemanticHierarchicalChunker(
            target_chunk_size=chunk_size,
            chunk_overlap=chunk_overlap
        )
        _strategy_separators = {
            "paragraph": ["\n\n", "\n", ". ", "; ", " ", ""],
            "line": ["\n", ". ", "; ", " ", ""],
            "sentence": [". ", "! ", "? ", "; ", " ", ""],
            "fixed": [" ", ""],
        }
        normalized_strategy = (strategy or "fixed").strip().lower()
        if normalized_strategy in _strategy_separators:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
            chunker.child_splitter = RecursiveCharacterTextSplitter(
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                separators=_strategy_separators[normalized_strategy],
            )
        parent_specs, child_specs = chunker.chunk_extracted_content(
            extracted_content=extracted,
            document_id=document_id,
            document_name=doc.name
        )

        # Purge pre-existing chunks for this document to avoid duplication on retry (F03)
        db.query(models.DocumentChunk).filter(models.DocumentChunk.document_id == document_id).delete()
        db.flush()

        # 3. Persist Level 0 Parent Chunks to SQL table
        parent_db_objs = []
        for i, p in enumerate(parent_specs):
            db_p = models.DocumentChunk(
                document_id=document_id,
                content=p.content,
                overlap_chars=0,
                chunk_index=i,
                page_number=p.page_number,
                content_type=p.content_type,
                section_heading=p.section_heading,
                reference_id=p.reference_id,
                parent_chunk_id=None,
                hierarchy_level=0
            )
            db.add(db_p)
            parent_db_objs.append(db_p)
        db.flush()

        # 4. Persist Level 1 Child Chunks to SQL table (linked to parent_chunk_id)
        child_db_objs = []
        for j, c in enumerate(child_specs):
            parent_id = None
            if c.parent_local_index is not None and c.parent_local_index < len(parent_db_objs):
                parent_id = parent_db_objs[c.parent_local_index].id

            db_c = models.DocumentChunk(
                document_id=document_id,
                content=c.content,
                overlap_chars=chunk_overlap,
                chunk_index=len(parent_specs) + j,
                page_number=c.page_number,
                content_type=c.content_type,
                section_heading=c.section_heading,
                reference_id=c.reference_id,
                parent_chunk_id=parent_id,
                hierarchy_level=1
            )
            db.add(db_c)
            child_db_objs.append(db_c)
        db.flush()

        doc.progress_step = "indexing"
        doc.progress = 0.6
        doc.last_heartbeat_at = datetime.utcnow()
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(tenant_id)
        except Exception:
            pass

        # 5. Index Chunks into Immutable Generation (Task NR-2.2-B-T07 / CE-2.1-A-T01)
        from ingestion.semantic_chunker import format_contextual_header
        target_specs = child_specs if child_specs else parent_specs
        target_db_objs = child_db_objs if child_specs else parent_db_objs

        all_chunks = [s.indexed_content or s.content for s in target_specs]
        all_metadatas = []
        for s, db_chunk in zip(target_specs, target_db_objs):
            meta = dict(s.metadata)
            meta["chunk_id"] = db_chunk.id
            meta["parent_chunk_id"] = db_chunk.parent_chunk_id
            meta["document_id"] = document_id
            meta["source"] = doc.name
            meta["version"] = doc.version
            meta["raw_content"] = s.content
            all_metadatas.append(meta)

        model_name = getattr(doc, "embedding_model", "all-MiniLM-L6-v2") or "all-MiniLM-L6-v2"
        # Support test doubles if monkeypatched on module, else load clean instance
        active_embeddings = _document_embeddings(model_name)

        # Build BM25 input for tenant (strictly active, non-deleted chunks - NR-2.2-B-T05 / Defect I-12)
        all_tenant_chunks = db.query(models.DocumentChunk).options(
            joinedload(models.DocumentChunk.document)
        ).join(models.Document).filter(
            models.Document.tenant_id == tenant_id,
            models.Document.status == "Completed",
            models.Document.is_deleted == False
        ).all()
        
        bm25_input = []
        for c in all_tenant_chunks:
            src_name = c.document.name if (hasattr(c, "document") and c.document) else doc.name
            header = format_contextual_header(src_name, c.section_heading, c.page_number)
            bm25_input.append({
                "id": c.id,
                "content": c.content,
                "indexed_content": f"{header}\n{c.content}",
                "metadata": {
                    "document_id": c.document_id,
                    "chunk_index": c.chunk_index,
                    "page_number": c.page_number,
                    "content_type": c.content_type,
                    "reference_id": c.reference_id,
                    "source": src_name,
                    "raw_content": c.content,
                }
            })
        # Include current document's newly flushed chunks into BM25
        for db_c in target_db_objs:
            header = format_contextual_header(doc.name, db_c.section_heading, db_c.page_number)
            bm25_input.append({
                "id": db_c.id,
                "content": db_c.content,
                "indexed_content": f"{header}\n{db_c.content}",
                "metadata": {
                    "document_id": document_id,
                    "chunk_index": db_c.chunk_index,
                    "page_number": db_c.page_number,
                    "content_type": db_c.content_type,
                    "reference_id": db_c.reference_id,
                    "source": doc.name,
                    "raw_content": db_c.content,
                }
            })

        from search.generation_manager import IndexGenerationManager
        gen_mgr = IndexGenerationManager(tenant_id=tenant_id, model_name=model_name)
        gen_mgr.build_and_publish_generation(
            embeddings_model=active_embeddings,
            new_chunks=all_chunks,
            new_metadatas=all_metadatas,
            all_bm25_chunks=bm25_input,
            live_document_ids=lambda: {row.id for row in db.query(models.Document.id).filter(
                models.Document.tenant_id == tenant_id, models.Document.is_deleted == False).all()},
        )

        db.refresh(doc)
        if doc.is_deleted:
            return
        doc.status = "Completed"
        doc.error_message = None
        doc.progress_step = "ready"
        doc.embeddings_count = len(all_chunks)
        doc.pages_processed = extracted.stats.pages_processed
        doc.progress = 1.0
        doc.last_heartbeat_at = datetime.utcnow()
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(tenant_id)
        except Exception:
            pass

    except Exception as e:
        db.rollback()
        db.refresh(doc)
        if doc.is_deleted:
            raise
        doc.status = "Failed"
        doc.progress_step = "failed"
        doc.error_message = str(e)
        doc.progress = 0.0
        doc.last_heartbeat_at = datetime.utcnow()
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(tenant_id)
        except Exception:
            pass
        raise

    finally:
        # The durable source must survive transient failures and worker retries.
        if close_db:
            db.close()

def reembed_stored_chunks(document_id: int, tenant_id: int, db: Session = None):
    with _document_lock(tenant_id, document_id):
        return _reembed_stored_chunks(document_id, tenant_id, db)


def _reembed_stored_chunks(document_id: int, tenant_id: int, db: Session = None):
    close_db = False
    if db is None:
        from database import SessionLocal
        db = SessionLocal()
        close_db = True

    try:
        doc = db.query(models.Document).filter(models.Document.id == document_id, models.Document.tenant_id == tenant_id, models.Document.is_deleted == False).first()
        if not doc:
            return

        doc.status = "Processing"
        doc.progress = 0.1
        db.commit()

        from services.embedding_provider import get_active_embedding_model_name
        model_name = get_active_embedding_model_name()
        doc.embedding_model = model_name
        active_embeddings = _document_embeddings(model_name)

        db_chunks = db.query(models.DocumentChunk).filter(
            models.DocumentChunk.document_id == document_id
        ).order_by(models.DocumentChunk.chunk_index).all()
        children = [chunk for chunk in db_chunks if chunk.parent_chunk_id is not None]
        db_chunks = children or db_chunks

        all_chunks = []
        all_metadatas = []
        if db_chunks:
            from ingestion.semantic_chunker import format_contextual_header
            for c in db_chunks:
                header = format_contextual_header(doc.name, c.section_heading, c.page_number)
                all_chunks.append(f"{header}\n{c.content}")
                all_metadatas.append({
                    "chunk_id": c.id,
                    "document_id": document_id,
                    "parent_chunk_id": c.parent_chunk_id,
                    "hierarchy_level": c.hierarchy_level,
                    "source": doc.name,
                    "version": doc.version,
                    "page_number": c.page_number,
                    "content_type": c.content_type,
                    "section_heading": c.section_heading,
                    "reference_id": c.reference_id,
                    "raw_content": c.content,
                })

        doc.progress = 0.5
        db.commit()

        # Build BM25 input for tenant (strictly active, non-deleted chunks)
        all_tenant_chunks = db.query(models.DocumentChunk).options(
            joinedload(models.DocumentChunk.document)
        ).join(models.Document).filter(
            models.Document.tenant_id == tenant_id,
            models.Document.status == "Completed",
            models.Document.is_deleted == False
        ).all()

        from ingestion.semantic_chunker import format_contextual_header
        bm25_input = []
        for c in all_tenant_chunks:
            src_name = c.document.name if (hasattr(c, "document") and c.document) else doc.name
            header = format_contextual_header(src_name, c.section_heading, c.page_number)
            bm25_input.append({
                "id": c.id,
                "content": c.content,
                "indexed_content": f"{header}\n{c.content}",
                "metadata": {
                    "document_id": c.document_id,
                    "chunk_index": c.chunk_index,
                    "page_number": c.page_number,
                    "content_type": c.content_type,
                    "reference_id": c.reference_id,
                    "source": src_name,
                    "raw_content": c.content,
                }
            })

        from search.generation_manager import IndexGenerationManager
        gen_mgr = IndexGenerationManager(tenant_id=tenant_id, model_name=model_name)
        gen_mgr.build_and_publish_generation(
            embeddings_model=active_embeddings,
            new_chunks=all_chunks,
            new_metadatas=all_metadatas,
            all_bm25_chunks=bm25_input,
            live_document_ids=lambda: {row.id for row in db.query(models.Document.id).filter(
                models.Document.tenant_id == tenant_id, models.Document.is_deleted == False).all()},
        )

        db.refresh(doc)
        if doc.is_deleted:
            return
        doc.status = "Completed"
        doc.progress_step = "ready"
        doc.last_heartbeat_at = datetime.utcnow()
        doc.embeddings_count = len(db_chunks)
        doc.progress = 1.0
        doc.error_message = None
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(tenant_id)
        except Exception:
            pass

    except Exception as e:
        db.rollback()
        db.refresh(doc)
        if doc.is_deleted:
            raise
        doc.status = "Failed"
        doc.error_message = str(e)
        doc.progress = 0.0
        db.commit()
        raise
    finally:
        if close_db:
            db.close()

@router.get("", response_model=list[schemas.DocumentResponse])
def get_documents(
    current_user: models.User = Depends(get_current_user), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    return db.query(models.Document).filter(
        models.Document.tenant_id == current_user.tenant_id,
        models.Document.is_deleted == False
    ).all()

@router.get("/{document_id}/status", response_model=schemas.DocumentStatusResponse)
def get_document_status(
    document_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    doc = db.query(models.Document).filter(
        models.Document.id == document_id,
        models.Document.tenant_id == current_user.tenant_id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
        
    return schemas.DocumentStatusResponse(
        document_id=doc.id,
        id=doc.id,
        name=doc.name,
        status=doc.status,
        progress=doc.progress or 0.0,
        progress_step=doc.progress_step or "queued",
        ingestion_job_id=doc.ingestion_job_id,
        error_message=doc.error_message,
        pages_processed=doc.pages_processed or 0,
        total_pages=doc.total_pages or 0,
        last_heartbeat_at=doc.last_heartbeat_at
    )

def _ingestion_params_key(tenant_id: int, doc_id: int) -> str:
    return f"documents/{tenant_id}/{doc_id}.ingestion_params.json"


def _save_ingestion_params(
    tenant_id: int,
    doc_id: int,
    chunk_size: int,
    chunk_overlap: int,
    chunking_strategy: str,
) -> None:
    try:
        from services.storage import storage_service
        payload = json.dumps({
            "chunk_size": int(chunk_size),
            "chunk_overlap": int(chunk_overlap),
            "chunking_strategy": str(chunking_strategy or "fixed"),
        }).encode("utf-8")
        storage_service.put_bytes(
            _ingestion_params_key(tenant_id, doc_id),
            payload,
            content_type="application/json",
        )
    except Exception as exc:
        logger.warning("Failed to persist ingestion params for doc %s: %s", doc_id, exc)


def _load_ingestion_params(doc: models.Document) -> Tuple[int, int, str]:
    chunk_size = getattr(doc, "chunk_size", None)
    chunk_overlap = getattr(doc, "chunk_overlap", None)
    chunking_strategy = getattr(doc, "chunking_strategy", None)
    if chunk_size is not None and chunk_overlap is not None and chunking_strategy is not None:
        return int(chunk_size), int(chunk_overlap), str(chunking_strategy)

    try:
        from services.storage import storage_service
        raw = storage_service.get_bytes(_ingestion_params_key(doc.tenant_id, doc.id))
        if raw:
            data = json.loads(raw.decode("utf-8"))
            return (
                int(chunk_size if chunk_size is not None else data.get("chunk_size", 512)),
                int(chunk_overlap if chunk_overlap is not None else data.get("chunk_overlap", 50)),
                str(chunking_strategy if chunking_strategy is not None else data.get("chunking_strategy", "fixed")),
            )
    except Exception as exc:
        logger.warning("Failed to load ingestion params for doc %s: %s", doc.id, exc)

    return (
        int(chunk_size if chunk_size is not None else 512),
        int(chunk_overlap if chunk_overlap is not None else 50),
        str(chunking_strategy if chunking_strategy is not None else "fixed"),
    )


@router.post("/upload", response_model=schemas.DocumentResponse)
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    chunk_size: int = Form(512),
    chunk_overlap: int = Form(50),
    chunking_strategy: str = Form("fixed"),
    publish_to_widgets: bool = Form(False),
    current_user: models.User = Depends(require_source_manager), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    from ingestion.extractors import validate_file_magic
    from services.api_rate_limiter import api_rate_limiter
    from services.client_ip import extract_client_ip
    from services.storage import storage_service
    from services.upload_security import (
        UploadSecurityError,
        inspect_pdf_active_content,
        sanitize_upload_filename,
    )

    api_rate_limiter.check_or_raise(
        "file_upload_user",
        f"user:{current_user.id}",
        limit=int(os.getenv("UPLOAD_LIMIT_USER_PER_5M", "15")),
        window_seconds=300,
    )
    api_rate_limiter.check_or_raise(
        "file_upload_ip",
        extract_client_ip(request),
        limit=int(os.getenv("UPLOAD_LIMIT_IP_PER_5M", "30")),
        window_seconds=300,
    )

    # Streaming file read with 25MB size limit check and magic signature inspection (NR-2.2-B-T02)
    file_size = 0
    safe_filename = sanitize_upload_filename(file.filename, "uploaded_document")
    unique_filename = f"{uuid.uuid4()}_{safe_filename}"
    file_path = f"uploads/{unique_filename}"
    sha256 = hashlib.sha256()
    first_chunk = True

    try:
        with open(file_path, "wb") as f:
            while chunk := await file.read(8192):
                if first_chunk:
                    is_valid, reason = validate_file_magic(chunk, safe_filename)
                    if not is_valid:
                        f.close()
                        if os.path.exists(file_path):
                            os.remove(file_path)
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"File validation failed: {reason}"
                        )
                    first_chunk = False

                file_size += len(chunk)
                if file_size > MAX_FILE_SIZE:
                    f.close()
                    if os.path.exists(file_path):
                        os.remove(file_path)
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="File exceeds maximum allowed size of 25MB"
                    )
                sha256.update(chunk)
                f.write(chunk)
    except HTTPException:
        raise
    except Exception as read_err:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=400, detail=f"Failed to read upload stream: {read_err}")

    if safe_filename.lower().endswith(".pdf"):
        try:
            inspect_pdf_active_content(file_path)
        except UploadSecurityError as sec_err:
            if os.path.exists(file_path):
                os.remove(file_path)
            raise HTTPException(status_code=sec_err.status_code, detail=str(sec_err))

    content_hash = sha256.hexdigest()
    ext = os.path.splitext(safe_filename)[1].upper().replace('.', '') or "TXT"
    job_id = str(uuid.uuid4())

    from services.embedding_provider import get_active_embedding_model_name
    active_model_name = get_active_embedding_model_name()

    existing_same = (
        db.query(models.Document)
        .filter(
            models.Document.tenant_id == current_user.tenant_id,
            models.Document.is_deleted == False,
            or_(
                models.Document.name == safe_filename,
                models.Document.content_sha256 == content_hash,
            ),
        )
        .order_by(models.Document.version.desc())
        .first()
    )
    next_version = (int(existing_same.version) + 1) if existing_same and existing_same.version else 1

    doc = models.Document(
        tenant_id=current_user.tenant_id,
        name=safe_filename,
        file_type=ext,
        size=file_size,
        status="Processing",
        progress_step="queued",
        ingestion_job_id=job_id,
        content_sha256=content_hash,
        embedding_model=active_model_name,
        version=next_version,
        embeddings_count=0,
        progress=0.05,
        last_heartbeat_at=datetime.utcnow(),
        is_deleted=False
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # Store uploaded original under durable, content-addressed storage key (NR-2.2-B-T01)
    stored_path = storage_service.store_file(current_user.tenant_id, doc.id, file_path, content_hash, filename=safe_filename)
    doc.storage_key = stored_path
    if os.path.abspath(file_path) != os.path.abspath(stored_path):
        os.remove(file_path)
    db.commit()
    db.refresh(doc)

    _save_ingestion_params(current_user.tenant_id, doc.id, chunk_size, chunk_overlap, chunking_strategy)

    # RAG-04: Uploads are private by default; bind to active widget keys only when explicitly published.
    if publish_to_widgets:
        active_widget_keys = db.query(models.WidgetKey).filter(
            models.WidgetKey.tenant_id == current_user.tenant_id,
            models.WidgetKey.enabled == True
        ).all()
        for wk in active_widget_keys:
            assoc = models.WidgetKeyDocument(
                widget_key_id=wk.id,
                document_id=doc.id
            )
            db.add(assoc)
        if active_widget_keys:
            db.commit()
            try:
                from services.llm_cache_service import llm_cache
                llm_cache.bump_tenant_doc_epoch(current_user.tenant_id)
            except Exception as exc:
                logger.warning("Failed to bump tenant doc epoch on upload publish: %s", exc)
    
    if os.getenv("CELERY_BROKER_URL"):
        from ingestion.task_queue import process_document_task
        task = process_document_task.delay(doc.id, stored_path, current_user.tenant_id, chunk_size, chunk_overlap, chunking_strategy)
        doc.celery_task_id = task.id
        db.commit()
    else:
        background_tasks.add_task(process_document, doc.id, stored_path, current_user.tenant_id, chunk_size, chunk_overlap, chunking_strategy)
    
    return doc

@router.post("/{document_id}/retry", response_model=schemas.DocumentResponse)
def retry_document_ingestion(
    document_id: int,
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    doc = db.query(models.Document).filter(
        models.Document.id == document_id,
        models.Document.tenant_id == current_user.tenant_id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.is_deleted:
        raise HTTPException(status_code=400, detail="Cannot retry a deleted document")

    from services.storage import storage_service
    stored_path = storage_service.materialize_file(
        current_user.tenant_id,
        doc.id,
        doc.content_sha256 or "",
        filename=doc.name,
        storage_key=doc.storage_key,
    )
    if not stored_path or not os.path.exists(stored_path):
        raise HTTPException(status_code=400, detail="Original document file not found in storage. Please re-upload.")

    file_to_process = doc.storage_key or stored_path

    doc.status = "Processing"
    doc.progress_step = "queued"
    doc.error_message = None
    doc.progress = 0.05
    doc.last_heartbeat_at = datetime.utcnow()
    doc.ingestion_job_id = str(uuid.uuid4())
    db.commit()
    db.refresh(doc)

    saved_chunk_size, saved_chunk_overlap, saved_strategy = _load_ingestion_params(doc)

    if os.getenv("CELERY_BROKER_URL"):
        from ingestion.task_queue import process_document_task
        task = process_document_task.delay(
            doc.id,
            file_to_process,
            current_user.tenant_id,
            saved_chunk_size,
            saved_chunk_overlap,
            saved_strategy,
        )
        doc.celery_task_id = task.id
        db.commit()
    else:
        background_tasks.add_task(
            process_document,
            doc.id,
            file_to_process,
            current_user.tenant_id,
            saved_chunk_size,
            saved_chunk_overlap,
            saved_strategy,
        )
    return doc

@router.delete("/{document_id}")
def delete_document(
    document_id: int,
    current_user: models.User = Depends(require_source_manager), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    doc = db.query(models.Document).filter(
        models.Document.id == document_id, 
        models.Document.tenant_id == current_user.tenant_id
    ).first()
    
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
        
    # Immediate tombstoning (NR-2.2-B-T08 / Defect I-12)
    doc.is_deleted = True
    doc.status = "Deleted"
    doc.progress_step = "deleted"
    db.commit()

    with _document_lock(current_user.tenant_id, document_id):
        # Purge chunk rows and widget key associations from database (F07)
        db.query(models.DocumentChunk).filter(models.DocumentChunk.document_id == document_id).delete()
        db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.document_id == document_id).delete()
        db.commit()

        try:
            from services.embedding_provider import get_active_embedding_model_name
            model_name = get_active_embedding_model_name()
            emb = _document_embeddings(model_name)
            index_path, exists = resolve_tenant_vector_index_path(current_user.tenant_id, model_name)
            if exists and os.path.exists(index_path):
                from search.generation_manager import IndexGenerationManager
                # Publish a new generation; never rewrite files pinned by active readers.
                IndexGenerationManager(current_user.tenant_id, model_name).build_and_publish_generation(
                    embeddings_model=emb, new_chunks=[], new_metadatas=[], all_bm25_chunks=[],
                    live_document_ids=lambda: {row.id for row in db.query(models.Document.id).filter(
                        models.Document.tenant_id == current_user.tenant_id,
                        models.Document.is_deleted == False).all()},
                )
        except Exception as e:
            logger.warning("Failed to delete embeddings for document %s: %s", document_id, e)
        try:
            from search.index_cache import get_tenant_index_cache
            get_tenant_index_cache().invalidate_tenant(current_user.tenant_id)
        except Exception as e:
            logger.warning("Failed to invalidate index cache for tenant %s: %s", current_user.tenant_id, e)
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(current_user.tenant_id)
        except Exception as e:
            logger.warning("Failed to bump tenant doc epoch for tenant %s: %s", current_user.tenant_id, e)

    return {"message": "Document deleted"}

@router.post("/{document_id}/reindex", response_model=schemas.DocumentResponse)
def reindex_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    doc = db.query(models.Document).filter(
        models.Document.id == document_id,
        models.Document.tenant_id == current_user.tenant_id
    ).first()

    if not doc or doc.is_deleted:
        raise HTTPException(status_code=404, detail="Document not found")

    doc.status = "Processing"
    doc.progress = 0.05
    doc.error_message = None
    db.commit()
    db.refresh(doc)

    if os.getenv("CELERY_BROKER_URL"):
        from ingestion.task_queue import reindex_document_task
        task = reindex_document_task.delay(doc.id, current_user.tenant_id)
        doc.celery_task_id = task.id
        db.commit()
    else:
        background_tasks.add_task(reembed_stored_chunks, doc.id, current_user.tenant_id)

    return doc

@router.get("/{document_id}/chunks")
def get_document_chunks(
    document_id: int,
    current_user: models.User = Depends(get_current_user), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    doc = db.query(models.Document).filter(
        models.Document.id == document_id, 
        models.Document.tenant_id == current_user.tenant_id
    ).first()
    
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
        
    db_chunks = db.query(models.DocumentChunk).filter(
        models.DocumentChunk.document_id == document_id
    ).order_by(models.DocumentChunk.chunk_index).all()
    
    from ingestion.semantic_chunker import strip_ref_placeholders
    chunks = []
    for c in db_chunks:
        item = schemas.DocumentChunkResponse.model_validate(c)
        item.content = strip_ref_placeholders(item.content)
        chunks.append(item)
    return {"chunks": chunks}


_TITLE_STOPWORDS = {
    "the", "and", "for", "with", "what", "which", "who", "how", "are", "was", "were",
    "our", "your", "from", "this", "that", "does", "did", "about", "into", "per", "pdf",
    "docx", "txt", "md", "csv", "xlsx",
}


def _title_terms(text: str) -> set:
    return {t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if len(t) >= 3 and t not in _TITLE_STOPWORDS}


def _tie_break_by_title_overlap(query_text: str, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Order results with equal fused scores by query-term overlap with the document title/heading.

    Only ties are reordered (scores are compared at 9 decimals); a higher score
    always stays ahead. E.g. an "SLA" question puts the SLA Policy before another
    document that reached the same RRF score.
    """
    q_terms = _title_terms(query_text)
    if not q_terms or len(results) < 2:
        return results

    def _overlap(r: Dict[str, Any]) -> int:
        meta = r.get("metadata") or {}
        source = os.path.splitext(str(meta.get("source") or ""))[0]
        return len(q_terms & (_title_terms(source) | _title_terms(str(meta.get("section_heading") or ""))))

    return sorted(results, key=lambda r: (-round(float(r.get("score") or 0.0), 9), -_overlap(r)))

@router.post("/search", response_model=schemas.SearchSynthesisResponse)
def search_documents(
    query: schemas.SearchQuery,
    current_user: models.User = Depends(require_rag_reader), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    # Strict Tenant Scoping: Verify any requested document_ids strictly belong to current tenant
    if query.document_ids:
        valid_doc_count = db.query(models.Document.id).filter(
            models.Document.id.in_(query.document_ids),
            models.Document.tenant_id == current_user.tenant_id
        ).count()
        if valid_doc_count != len(set(query.document_ids)):
            raise HTTPException(status_code=404, detail="Document not found")
        
    try:
        from services.embedding_provider import LEGACY_LOCAL_MODEL, get_active_embedding_model_name
        active_model_name = get_active_embedding_model_name()
        index_path, exists = resolve_tenant_vector_index_path(current_user.tenant_id, active_model_name)
        if not exists and active_model_name != LEGACY_LOCAL_MODEL:
            legacy_path, legacy_exists = resolve_tenant_vector_index_path(current_user.tenant_id, LEGACY_LOCAL_MODEL)
            if legacy_exists:
                index_path, exists = legacy_path, True
                active_model_name = LEGACY_LOCAL_MODEL
        active_embeddings = _document_embeddings(active_model_name)
        if not exists:
             return {
                 "query": query.query,
                 "answer": "No indexed documents found for your tenant. Please upload documents first.",
                 "results": []
             }

        from search.generation_manager import IndexGenerationManager
        from search.index_cache import get_tenant_index_cache
        active_gen_id = IndexGenerationManager(current_user.tenant_id, active_model_name).get_active_generation_id()
        cached_entry, _ = get_tenant_index_cache().get_or_load(
            current_user.tenant_id,
            active_model_name,
            active_gen_id,
            index_path,
            active_embeddings,
        )
        vectorstore = cached_entry.vectorstore
        
        # 1. Dense FAISS Search with Dimension Safety Guard (Task 7.2.4)
        import numpy as np
        embedding = active_embeddings.embed_query(query.query)
        query_arr = np.array([embedding], dtype=np.float32)

        dense_results = []
        expected_dim = getattr(vectorstore.index, "d", 384)
        if query_arr.shape[1] != expected_dim:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Vector dimension mismatch: query embedding has dimension {query_arr.shape[1]} but index expects {expected_dim}. Please re-index documents with the matching model."
            )
        # Pre-fetch active completed, non-deleted document rows + resolve source ACLs (F09 / SI-5.1-B-T02)
        from services.knowledge_sync.acl import (
            chunk_authorized,
            effective_chunk_principals,
            resolve_caller_principals,
        )

        caller_principals = resolve_caller_principals(
            db, tenant_id=current_user.tenant_id, user=current_user
        )
        active_docs = db.query(models.Document).filter(
            models.Document.tenant_id == current_user.tenant_id,
            models.Document.status == "Completed",
            models.Document.is_deleted == False
        ).all()
        active_docs_by_id = {d.id: d for d in active_docs}
        active_doc_ids = set(active_docs_by_id.keys())

        authorized_chunk_ids = set()
        authorized_doc_ids = set()
        if active_doc_ids:
            chunk_rows = (
                db.query(
                    models.DocumentChunk.id,
                    models.DocumentChunk.document_id,
                    models.DocumentChunk.acl_principals_json,
                )
                .filter(models.DocumentChunk.document_id.in_(active_doc_ids))
                .all()
            )
            for cid, did, c_acl in chunk_rows:
                doc_obj = active_docs_by_id.get(did)
                if doc_obj is None:
                    continue
                class _ChunkRef:
                    acl_principals_json = c_acl
                if chunk_authorized(effective_chunk_principals(_ChunkRef, doc_obj), caller_principals):
                    authorized_chunk_ids.add(int(cid))
                    authorized_doc_ids.add(int(did))

        has_filters = bool(
            query.document_ids
            or query.content_types
            or (query.page_range and len(query.page_range) == 2)
        )
        base_fetch_k = max(50, (query.top_k or 5) * 10)
        index_total = int(getattr(vectorstore.index, "ntotal", 0) or 0)
        if not authorized_chunk_ids:
            scores = np.array([[]], dtype=np.float32)
            indices = np.array([[]], dtype=np.int64)
        else:
            allowed_faiss_ids = []
            idx_map = getattr(vectorstore, "index_to_docstore_id", None) or {}
            for faiss_idx, docstore_id in idx_map.items():
                try:
                    entry = vectorstore.docstore.search(docstore_id)
                except Exception:
                    continue
                meta_e = getattr(entry, "metadata", {}) or {}
                cid_e = meta_e.get("chunk_id")
                did_e = meta_e.get("document_id")
                if query.document_ids and did_e not in query.document_ids:
                    continue
                if cid_e is not None:
                    try:
                        if int(cid_e) in authorized_chunk_ids:
                            allowed_faiss_ids.append(int(faiss_idx))
                    except (TypeError, ValueError):
                        continue
                elif did_e is not None and did_e in authorized_doc_ids:
                    allowed_faiss_ids.append(int(faiss_idx))
            if not allowed_faiss_ids:
                scores = np.array([[]], dtype=np.float32)
                indices = np.array([[]], dtype=np.int64)
            else:
                import faiss as _faiss

                dense_fetch_k = min(
                    max(base_fetch_k, len(allowed_faiss_ids)) if has_filters else base_fetch_k,
                    len(allowed_faiss_ids),
                )
                selector = _faiss.IDSelectorBatch(np.array(allowed_faiss_ids, dtype=np.int64))
                search_params = _faiss.SearchParameters(sel=selector)
                try:
                    scores, indices = vectorstore.index.search(query_arr, dense_fetch_k, params=search_params)
                except TypeError:
                    scores, indices = vectorstore.index.search(query_arr, min(index_total or dense_fetch_k, 2000))
        for score, i in zip(scores[0], indices[0]):
            if i == -1: continue
            try:
                _id = vectorstore.index_to_docstore_id[int(i)]
                doc = vectorstore.docstore.search(_id)
                meta = doc.metadata or {}
                
                # Check for active, non-deleted parent document (NR-2.2-B-T08 / F09)
                doc_id = meta.get("document_id")
                if doc_id is None or doc_id not in active_doc_ids:
                    continue
                cid_meta = meta.get("chunk_id")
                if cid_meta is not None:
                    try:
                        if int(cid_meta) not in authorized_chunk_ids:
                            continue
                    except (TypeError, ValueError):
                        continue
                elif doc_id not in authorized_doc_ids:
                    continue

                # Apply metadata filters
                if query.document_ids and meta.get("document_id") not in query.document_ids:
                    continue
                if query.content_types and meta.get("content_type") not in query.content_types:
                    continue
                if query.page_range and len(query.page_range) == 2:
                    p_num = meta.get("page_number")
                    if p_num and not (query.page_range[0] <= p_num <= query.page_range[1]):
                        continue
                        
                from ingestion.semantic_chunker import strip_contextual_header, strip_ref_placeholders
                clean_content = strip_ref_placeholders(meta.get("raw_content") or strip_contextual_header(doc.page_content))
                dense_results.append({
                    "content": clean_content,
                    "metadata": meta,
                    "score": float(score)
                })
            except KeyError:
                continue

        # 2. Sparse BM25 Search (reuse cached BM25IndexManager when available)
        from ingestion.semantic_chunker import strip_ref_placeholders
        sparse_results = []
        if query.search_mode != "semantic" and authorized_chunk_ids:
            bm25_manager = cached_entry.bm25_manager
            if bm25_manager is None:
                from search.bm25_index import has_lexical_index_artifacts

                active_bm25_dir = index_path if has_lexical_index_artifacts(index_path) else None
                bm25_manager = BM25IndexManager(tenant_id=current_user.tenant_id, index_dir=active_bm25_dir)
            bm25_total = len(getattr(bm25_manager, "doc_ids", []) or [])
            if has_filters:
                bm25_fetch_k = min(max(bm25_total, base_fetch_k), 2000) if bm25_total > 0 else max(base_fetch_k, 200)
            else:
                bm25_fetch_k = min(bm25_total, base_fetch_k) if bm25_total > 0 else base_fetch_k
            bm25_hits = bm25_manager.search(
                query.query, top_k=bm25_fetch_k, allowed_chunk_ids=authorized_chunk_ids
            )
            
            if bm25_hits:
                bm25_chunk_ids = [hit["chunk_id"] for hit in bm25_hits]
                chunk_map = {
                    c.id: c for c in db.query(models.DocumentChunk).filter(
                        models.DocumentChunk.id.in_(bm25_chunk_ids),
                        models.DocumentChunk.document_id.in_(active_doc_ids)
                    ).all()
                }
                for hit in bm25_hits:
                    chunk_obj = chunk_map.get(hit["chunk_id"])
                    if not chunk_obj:
                        continue

                    meta = hit["metadata"]
                    if query.document_ids and meta.get("document_id") not in query.document_ids:
                        continue
                    if query.content_types and meta.get("content_type") not in query.content_types:
                        continue
                    if query.page_range and len(query.page_range) == 2:
                        p_num = meta.get("page_number")
                        if p_num and not (query.page_range[0] <= p_num <= query.page_range[1]):
                            continue
                    sparse_results.append({
                        "content": strip_ref_placeholders(chunk_obj.content),
                        "metadata": meta,
                        "score": hit["score"]
                    })

        # 3. Reciprocal Rank Fusion (RRF)
        top_k = query.top_k or 5
        fusion_top_k = top_k * 4 if query.re_rank else top_k
        top_results = reciprocal_rank_fusion(dense_results, sparse_results, k=60, top_k=fusion_top_k)

        if query.re_rank and top_results:
            import inspect
            from search.hybrid import get_rag_rerank_min_score
            min_score = get_rag_rerank_min_score()
            try:
                sig = inspect.signature(cross_encoder_rerank)
                if "min_score" in sig.parameters or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                ):
                    top_results = cross_encoder_rerank(
                        query.query, top_results, top_k=top_k, min_score=min_score
                    )
                else:
                    top_results = cross_encoder_rerank(query.query, top_results, top_k=top_k)
            except Exception as rerank_err:
                raw_floor = (os.getenv("RAG_RERANK_FALLBACK_MIN_RRF", "0.020") or "0.020").strip()
                try:
                    min_fallback_rrf = float(raw_floor)
                except ValueError:
                    min_fallback_rrf = 0.020
                if query.search_mode in ("semantic", "keyword"):
                    min_fallback_rrf = min(min_fallback_rrf, 1.0 / (60 + 5))
                print(f"[RAG] search_documents CrossEncoder fallback ({rerank_err}); applying RRF floor {min_fallback_rrf}")
                top_results = [
                    r for r in top_results if float(r.get("score", 0.0)) >= min_fallback_rrf
                ][:top_k]

        top_results = _tie_break_by_title_overlap(query.query, top_results)

        if not top_results:
            return {
                "query": query.query,
                "answer": "No relevant document chunks found in your knowledge base matching your filter criteria.",
                "results": []
            }

        answer = None
        if query.synthesize:
            gemini_api_key = os.getenv("GEMINI_API_KEY")
            if gemini_api_key:
                try:
                    import requests
                    context_parts = []
                    for idx, r in enumerate(top_results, 1):
                        filename = r.get("metadata", {}).get("source", f"Document_{idx}")
                        content = r.get("content", "").strip()
                        context_parts.append(f"[Document Chunk #{idx} - Source: {filename}]\n{content}")
                    context_text = "\n\n".join(context_parts)

                    prompt = (
                        "You are an expert AI assistant for a RAG Knowledge Base.\n"
                        "Based strictly on the document context provided below, synthesize a concise, clear, and comprehensive natural language answer to the user's question.\n"
                        "IMPORTANT CITATION RULE: Always include inline citations in the format [Source: filename] whenever referencing facts, figures, or details from a document chunk.\n\n"
                        f"User Question: {query.query}\n\n"
                        f"Document Context:\n{context_text}"
                    )

                    from services.llm_generation_service import llm_gateway
                    raw = llm_gateway.generate_sync(
                        prompt=prompt,
                        tenant_id=current_user.tenant_id,
                        purpose="document_search"
                    )
                    if raw and not raw.startswith("Sorry, all AI providers"):
                        answer = raw.strip()
                except Exception as err:
                    print(f"Gemini synthesis error: {err}")

            if not answer:
                summary_items = [f"- {r.get('content', '')[:180]}... [Source: {r.get('metadata', {}).get('source', 'doc')}]" for r in top_results[:3]]
                answer = f"Synthesized summary from {len(top_results)} matching document chunk(s):\n" + "\n".join(summary_items)

        return {
            "query": query.query,
            "answer": answer,
            "results": top_results
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")

