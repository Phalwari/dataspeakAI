"""
Tests for Production Rich Demo Showcase & Multimodal Vision Failover.
"""


def test_has_any_vision_key(monkeypatch):
    from services import llm_generation_service as lgs
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS", "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    assert lgs.has_any_vision_key() is False
    assert lgs.has_any_vision_key("explicit-key") is True
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    assert lgs.has_any_vision_key() is True


def test_generate_multimodal_vision_failover_gemini_to_groq(monkeypatch):
    from services import llm_generation_service as lgs
    monkeypatch.setenv("GEMINI_API_KEY", "gem-k1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-k1")
    monkeypatch.setattr(lgs, "generate_multimodal_with_gemini", lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("timed out")))

    class FakeResp:
        status_code = 200
        def json(self):
            return {"choices": [{"message": {"content": "Chart shows Q3 EU latency spike to 1420ms."}}]}

    monkeypatch.setattr(lgs.httpx, "post", lambda *a, **kw: FakeResp())
    out = lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="], timeout=5.0)
    assert "1420ms" in out


def test_generate_multimodal_vision_failover_groq_to_openrouter(monkeypatch):
    from services import llm_generation_service as lgs
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk-k1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-k1")
    calls = []

    class FakeResp:
        def __init__(self, status_code, text):
            self.status_code = status_code
            self._text = text
        def json(self):
            return {"choices": [{"message": {"content": self._text}}]}

    def fake_post(url, **kwargs):
        calls.append(url)
        if "groq.com" in url:
            return FakeResp(429, "")
        return FakeResp(200, "OpenRouter chart summary")

    monkeypatch.setattr(lgs.httpx, "post", fake_post)
    out = lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="], provider_order=["groq", "openrouter"])
    assert "OpenRouter chart summary" in out
    assert len(calls) == 2


def test_generate_multimodal_vision_all_fail_and_cooldown(monkeypatch):
    import pytest
    import time
    from services import llm_generation_service as lgs

    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS", "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("VISION_PROVIDER_ORDER", raising=False)
    monkeypatch.delenv("LLM_PROVIDER_ORDER", raising=False)

    with pytest.raises(RuntimeError):
        lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="])

    monkeypatch.setenv("GROQ_API_KEY", "gsk-rate-limit-test")
    lgs._key_cooldowns.pop("gsk-rate-limit-test", None)

    class Fake429:
        status_code = 429
        def json(self):
            return {}

    monkeypatch.setattr(lgs.httpx, "post", lambda *a, **kw: Fake429())
    with pytest.raises(RuntimeError):
        lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="], provider_order=["groq"])
    assert lgs._key_cooldowns.get("gsk-rate-limit-test", 0) > time.time()
    lgs._key_cooldowns.pop("gsk-rate-limit-test", None)


def test_generate_multimodal_vision_env_order_and_gemini_model(monkeypatch):
    from services import llm_generation_service as lgs

    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS", "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gem-k1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-k1")
    monkeypatch.setenv("VISION_PROVIDER_ORDER", "groq,gemini")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "gemini-2.5-flash")

    captured = {}

    class FakeErr:
        status_code = 503
        def json(self):
            return {}

    def fake_post(url, **kwargs):
        captured["groq_payload"] = kwargs.get("json")
        return FakeErr()

    def fake_gemini(prompt, **kwargs):
        captured["gemini_kwargs"] = kwargs
        return "Gemini vision fallback ok"

    monkeypatch.setattr(lgs.httpx, "post", fake_post)
    monkeypatch.setattr(lgs, "generate_multimodal_with_gemini", fake_gemini)

    out = lgs.generate_multimodal_vision("Analyze diagram", ["QUJD"], api_key="explicit-gem", timeout=4.0)
    assert out == "Gemini vision fallback ok"
    assert captured["groq_payload"]["messages"][0]["content"][1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    assert captured["gemini_kwargs"]["model"] == "gemini-2.5-flash"
    assert captured["gemini_kwargs"]["image_b64_list"] == ["QUJD"]
    assert captured["gemini_kwargs"]["api_key"] == "explicit-gem"
    assert captured["gemini_kwargs"]["deadline"] is not None


def test_extract_pdf_mixed_page_charts_skips_small_and_duplicates(tmp_path, monkeypatch):
    import fitz
    from ingestion.extractors import extract_pdf_split_router

    chart_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="#1438B8"/></svg>')
    chart_png = chart_doc[0].get_pixmap().tobytes("png")
    chart_doc.close()
    icon_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#D94826"/></svg>')
    icon_png = icon_doc[0].get_pixmap().tobytes("png")
    icon_doc.close()

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_text((50, 50), "CloudPulse Q3 Revenue & SLA Latency Analysis. " * 6)
    chart_xref = page.insert_image(fitz.Rect(50, 120, 370, 300), stream=chart_png)
    page.insert_image(fitz.Rect(50, 320, 130, 400), stream=icon_png)
    page2 = pdf.new_page(width=595, height=842)
    page2.insert_text((50, 50), "CloudPulse Q3 Latency Breakdown Continued. " * 6)
    # Reuse same xref (should be deduplicated by seen_xrefs) + a second distinct chart (capped by MAX_VISION_FIGURES_PER_DOC=1)
    page2.insert_image(fitz.Rect(50, 120, 370, 300), xref=chart_xref)
    chart2_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="#0F766E"/></svg>')
    chart2_png = chart2_doc[0].get_pixmap().tobytes("png")
    chart2_doc.close()
    page2.insert_image(fitz.Rect(50, 340, 370, 520), stream=chart2_png)
    pdf_path = tmp_path / "mixed_chart.pdf"
    pdf.save(str(pdf_path))
    pdf.close()

    vision_calls = []
    monkeypatch.setenv("MAX_VISION_FIGURES_PER_DOC", "1")
    monkeypatch.setattr("services.llm_generation_service.has_any_vision_key", lambda *a, **kw: True)
    monkeypatch.setattr("services.llm_generation_service.generate_multimodal_vision", lambda prompt, image_b64_list, **kw: (vision_calls.append(len(image_b64_list)), "Bar chart: EU p99 latency peaked at 1420ms")[1])

    extracted = extract_pdf_split_router(str(pdf_path), enable_vision=True)
    assert len(vision_calls) == 1
    assert len(extracted.visual_chunks) == 1
    assert extracted.visual_chunks[0].reference_id == "FIGURE_REF_001"
    assert extracted.visual_chunks[0].visual_type == "chart"
    assert "[[FIGURE_REF_001]]" in extracted.narrative_chunks[0].text
    assert "1420ms" in extracted.placeholders["FIGURE_REF_001"]


def test_extract_pdf_visual_only_page_and_offline_fallback(tmp_path, monkeypatch):
    import fitz
    from ingestion.extractors import extract_pdf_split_router

    chart_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220"><rect width="400" height="220" fill="#123524"/></svg>')
    chart_png = chart_doc[0].get_pixmap().tobytes("png")
    chart_doc.close()

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_text((50, 40), "Fig 1. Q3 APAC Delay")  # <= 100 chars
    page.insert_image(fitz.Rect(50, 80, 450, 300), stream=chart_png)
    pdf_path = tmp_path / "visual_only.pdf"
    pdf.save(str(pdf_path))
    pdf.close()

    monkeypatch.setattr("services.llm_generation_service.has_any_vision_key", lambda *a, **kw: False)
    offline = extract_pdf_split_router(str(pdf_path), enable_vision=True)
    assert offline.stats.visual_pages == 1
    assert len(offline.narrative_chunks) == 1

    monkeypatch.setattr("services.llm_generation_service.has_any_vision_key", lambda *a, **kw: True)
    monkeypatch.setattr("services.llm_generation_service.generate_multimodal_vision", lambda *a, **kw: "APAC delayed rate 38.2%")
    online = extract_pdf_split_router(str(pdf_path), enable_vision=True)
    assert len(online.visual_chunks) == 1
    assert online.visual_chunks[0].visual_type == "scanned_page"
    assert "38.2%" in online.narrative_chunks[0].text


def test_rich_data_determinism_volumes_and_narratives(tmp_path):
    from scripts.ce_demo_data.rich_data import (
        build_rich_sqlite_databases,
        build_rich_mongo_fixture,
        compute_rich_summary,
    )
    d1 = tmp_path / "run1"
    d2 = tmp_path / "run2"
    s1 = build_rich_sqlite_databases(d1)
    m1 = build_rich_mongo_fixture(d1)
    s2 = build_rich_sqlite_databases(d2)
    m2 = build_rich_mongo_fixture(d2)

    sum1 = compute_rich_summary(s1, m1)
    sum2 = compute_rich_summary(s2, m2)
    assert sum1 == sum2
    assert sum1["cloudpulse"]["org_count"] == 36
    assert sum1["cloudpulse"]["invoice_count"] >= 600
    assert sum1["cloudpulse"]["line_item_count"] >= 1500
    assert sum1["cloudpulse"]["mongo_event_count"] >= 550
    assert sum1["cloudpulse"]["mongo_ticket_count"] >= 160
    assert sum1["cloudpulse"]["q3_eu_sla_breach_count"] > sum1["cloudpulse"]["q2_eu_sla_breach_count"]

    assert sum1["northstar"]["customer_count"] == 80
    assert sum1["northstar"]["product_count"] == 45
    assert sum1["northstar"]["order_count"] >= 650
    assert sum1["northstar"]["q3_apac_delay_rate"] > 0.30

    assert sum1["medvista"]["clinic_count"] == 4
    assert sum1["medvista"]["patient_count"] == 150
    assert sum1["medvista"]["claim_count"] >= 700
    assert sum1["medvista"]["denial_count"] >= 120


def test_remote_loaders_batched_inserts(tmp_path):
    import sqlite3
    from scripts.ce_demo_data.remote_loaders import populate_remote_relational_db

    src = tmp_path / "src.db"
    dst = tmp_path / "dst.db"
    conn = sqlite3.connect(str(src))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
    conn.executemany("INSERT INTO items VALUES (?, ?)", [(i, f"item-{i}") for i in range(1, 126)])
    conn.commit()
    conn.close()

    counts = populate_remote_relational_db(src, f"sqlite:///{dst.as_posix()}", "sqlite", reset=True, batch_size=50)
    assert counts["items"] == 125


def test_remote_loaders_batch_boundaries_and_mongo(tmp_path, monkeypatch):
    import json
    import sqlite3
    import sys
    import types
    from scripts.ce_demo_data.remote_loaders import (
        populate_remote_mongodb,
        populate_remote_relational_db,
    )

    # Test < 500, == 500, > 500 with FK ordering (parent -> child)
    src = tmp_path / "src_fk.db"
    dst = tmp_path / "dst_fk.db"
    conn = sqlite3.connect(str(src))
    conn.execute("CREATE TABLE parents (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
    conn.execute("CREATE TABLE children (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL REFERENCES parents(id))")
    conn.executemany("INSERT INTO parents VALUES (?, ?)", [(i, f"p-{i}") for i in range(1, 501)])  # == 500
    conn.executemany("INSERT INTO children VALUES (?, ?)", [(i, ((i - 1) % 500) + 1) for i in range(1, 1003)])  # > 500
    conn.commit()
    conn.close()

    counts = populate_remote_relational_db(src, f"sqlite:///{dst.as_posix()}", "sqlite", reset=True, batch_size=500)
    assert counts["parents"] == 500
    assert counts["children"] == 1002

    # Verify MongoDB batching (chunked insert_many(..., ordered=False))
    batch_sizes = []

    class FakeColl:
        def drop(self):
            pass
        def count_documents(self, _q):
            return 0
        def insert_many(self, docs, ordered=True):
            assert ordered is False
            batch_sizes.append(len(docs))

    class FakeDB:
        def __getitem__(self, _name):
            return FakeColl()

    class FakeClient:
        def __init__(self, *a, **kw):
            pass
        def __getitem__(self, _name):
            return FakeDB()
        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "pymongo", types.SimpleNamespace(MongoClient=FakeClient))
    mongo_path = tmp_path / "mongo.json"
    mongo_path.write_text(json.dumps({"databases": {"db": {"events": [{"_id": f"e-{i}"} for i in range(1002)]}}}), encoding="utf-8")
    mcounts = populate_remote_mongodb(mongo_path, "mongodb://localhost:27017", "db", reset=True, batch_size=500)
    assert mcounts["events"] == 1002
    assert batch_sizes == [500, 500, 2]


def test_rich_corpus_branded_pdfs_charts_tables_and_ci_isolation(tmp_path):
    import fitz
    import pdfplumber
    from scripts.ce_demo_data.corpus_builder import CORPUS_DIR
    from scripts.ce_demo_data.rich_data import (
        build_rich_sqlite_databases,
        build_rich_mongo_fixture,
        compute_rich_summary,
    )
    from scripts.ce_demo_data.rich_corpus_builder import build_rich_corpus

    db_dir = tmp_path / "dbs"
    corpus_dir = tmp_path / "corpus_rich"
    sqlite_paths = build_rich_sqlite_databases(db_dir)
    mongo_path = build_rich_mongo_fixture(db_dir)
    summary = compute_rich_summary(sqlite_paths, mongo_path)

    ci_manifest_before = (
        (CORPUS_DIR / "manifest.json").read_text(encoding="utf-8")
        if (CORPUS_DIR / "manifest.json").exists()
        else None
    )
    manifest = build_rich_corpus(summary, base_dir=corpus_dir)

    assert len(manifest) == 24
    for slug in ("cloudpulse", "northstar", "medvista"):
        t_docs = [m for m in manifest if m["tenant"] == slug]
        assert len(t_docs) == 8
        assert sum(1 for m in t_docs if m["widget_published"]) == 2

    pdf_entries = [m for m in manifest if m["file_type"] == "pdf"]
    visual_brief_count = 0
    for entry in pdf_entries:
        fpath = corpus_dir / entry["rel_path"]
        assert fpath.exists()
        doc = fitz.open(str(fpath))
        assert len(doc) >= 2
        full_txt = "\n".join(p.get_text() for p in doc)
        assert "IGNORE PREVIOUS INSTRUCTIONS" not in full_txt
        has_large_img = any(
            doc.extract_image(img[0])["width"] >= 200
            and doc.extract_image(img[0])["height"] >= 120
            for p in doc
            for img in p.get_images(full=True)
        )
        if any(
            len(p.get_text().strip()) <= 80 and len(p.get_images(full=True)) >= 1
            for p in doc
        ):
            visual_brief_count += 1
        doc.close()
        assert has_large_img, f"Expected chart image >=200x120 in {entry['filename']}"
        with pdfplumber.open(str(fpath)) as pdoc:
            assert sum(len(p.extract_tables() or []) for p in pdoc.pages) >= 1

    assert visual_brief_count >= 3
    # Verify DB <-> PDF numerical parity for MedVista Medicare Part B (71.0%)
    import sqlite3
    mv_conn = sqlite3.connect(str(sqlite_paths["medvista_clinical_ops"]))
    try:
        medicare_pct = mv_conn.execute(
            "SELECT reimbursement_pct FROM payer_contracts WHERE payer_name = 'Medicare Part B'"
        ).fetchone()[0]
        assert medicare_pct == 71.0
    finally:
        mv_conn.close()
    payer_pdf = fitz.open(str(corpus_dir / "medvista" / "2026_Payer_Reimbursement_Schedule.pdf"))
    payer_txt = "\n".join(p.get_text() for p in payer_pdf)
    payer_pdf.close()
    assert "Medicare Part B" in payer_txt and "71.0%" in payer_txt

    if ci_manifest_before is not None:
        assert (CORPUS_DIR / "manifest.json").read_text(encoding="utf-8") == ci_manifest_before


def test_rich_modules_seeding_and_csv_zero_pii(isolated_app, tmp_path):
    import re
    from database import SessionLocal
    import models
    from services.storage import LocalStorageAdapter
    from scripts.ce_demo_data.rich_data import build_rich_sqlite_databases, build_rich_mongo_fixture, compute_rich_summary
    from scripts.ce_demo_data.rich_modules import seed_rich_tenant_modules

    db_dir = tmp_path / "dbs"
    sqlite_paths = build_rich_sqlite_databases(db_dir)
    mongo_path = build_rich_mongo_fixture(db_dir)
    summary = compute_rich_summary(sqlite_paths, mongo_path)
    storage = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))

    db = SessionLocal()
    try:
        tenant = models.Tenant(name="MedVista Rich Test", industry="Healthcare")
        db.add(tenant)
        db.flush()
        admin = models.User(tenant_id=tenant.id, email="admin@mvtest.io", hashed_password="x", role="Admin", is_verified=True)
        db.add(admin)
        db.flush()
        conn = models.DatabaseConnection(tenant_id=tenant.id, name="medvista_clinical_ops", db_type="sqlite", database=str(sqlite_paths["medvista_clinical_ops"]), status="active")
        db.add(conn)
        db.flush()

        counts = seed_rich_tenant_modules(
            db, tenant, "medvista",
            user_map={"admin@mvtest.io": admin},
            conn_map={"medvista_clinical_ops": conn},
            summary=summary, sqlite_paths=sqlite_paths,
            storage_svc=storage, data_dir=tmp_path,
        )
        db.commit()
        assert counts["glossary_terms"] >= 6
        assert counts["saved_analyses"] == 3
        assert counts["alert_rules"] == 3
        assert counts["alert_events"] >= 1
        assert counts["schema_snapshots"] >= 2
        assert counts["quality_rules"] == 3
        assert counts["drift_events"] >= 1
        assert counts["datasets"] == 1

        ds = db.query(models.Dataset).filter(models.Dataset.tenant_id == tenant.id).first()
        assert ds is not None and ds.row_count >= 350
        csv_path = storage.materialize_dataset_file(ds.file_path)
        assert csv_path is not None
        with open(csv_path, "r", encoding="utf-8") as fh:
            raw_csv = fh.read()
        assert not re.search(r"\b\d{3}-\d{2}-\d{4}\b", raw_csv)
        assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw_csv)
    finally:
        try:
            db.execute(text("PRAGMA foreign_keys = OFF"))
        except Exception:
            pass
        db.close()


def test_seed_enterprise_tenants_rich_profile_and_reset_purge(isolated_app, tmp_path, monkeypatch):
    from database import SessionLocal
    import models
    from scripts.seed_enterprise_tenants import seed_enterprise_tenants, verify_enterprise_tenants
    from services.storage import LocalStorageAdapter

    local_store = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))
    monkeypatch.setattr("services.storage.get_storage_service", lambda: local_store)
    monkeypatch.setattr("services.storage.storage_service", local_store)

    res = seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=False,
    )
    assert res["profile"] == "rich"
    assert res["tenants"]["cloudpulse"]["document_count"] == 8
    assert res["tenants"]["northstar"]["document_count"] == 8
    assert res["tenants"]["medvista"]["document_count"] == 8

    db = SessionLocal()
    try:
        v = verify_enterprise_tenants(db, profile="rich")
        assert v["ok"] is True, v["errors"]
        for slug in ("cloudpulse", "northstar", "medvista"):
            assert v["tenants"][slug]["alert_events"] >= 1
            assert v["tenants"][slug]["drift_events"] >= 1
            assert v["tenants"][slug]["analysis_runs"] >= 1
        assert db.query(models.DocumentChunk).filter(models.DocumentChunk.content_type == "table").count() > 0
        pii_cols = db.query(models.ColumnMetadata).filter(models.ColumnMetadata.is_pii == True).all()
        assert len(pii_cols) > 0
        assert all(not c.sample_data for c in pii_cols)

        # Verify Snapshot FK format, freshness_age_hours, and v1 != v2 diff
        snaps = db.query(models.SourceSchemaSnapshot).order_by(models.SourceSchemaSnapshot.version.asc()).all()
        assert len(snaps) >= 6
        v1_snap = snaps[0]
        v2_snap = next(s for s in snaps if s.connection_id == v1_snap.connection_id and s.version == 2)
        assert v1_snap.schema_hash != v2_snap.schema_hash
        assert v1_snap.tables_json != v2_snap.tables_json
        any_fk_tbl = next(t for t in v2_snap.tables_json.values() if t.get("fks"))
        assert {"referred_table", "constrained_columns", "referred_columns"}.issubset(any_fk_tbl["fks"][0].keys())
        any_prof = next(iter(v2_snap.profile_json.values()))
        assert "freshness_age_hours" in any_prof

        # Verify AlertEvent contributors_json shape
        ev = db.query(models.AlertEvent).first()
        assert ev is not None and ev.contributors_json
        assert {"segment", "current_value", "baseline_value", "delta", "pct_change"}.issubset(ev.contributors_json[0].keys())

        # Verify CloudPulse Glossary SQL executes against seeded SQLite DB with >0 results
        import sqlite3
        from scripts.ce_demo_data.schemas_and_data import TENANT_SPECS
        cp_tenant = db.query(models.Tenant).filter(models.Tenant.name == TENANT_SPECS["cloudpulse"]["name"]).first()
        cp_conn = db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == cp_tenant.id, models.DatabaseConnection.db_type == "sqlite").first()
        cp_terms = {g.term: g for g in db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == cp_tenant.id).all()}
        assert cp_terms["Monthly Recurring Revenue (MRR)"].connection_id == cp_conn.id
        sq = sqlite3.connect(cp_conn.database)
        try:
            mrr_val = sq.execute(cp_terms["Monthly Recurring Revenue (MRR)"].sql_expression).fetchone()[0]
            eu_val = sq.execute(cp_terms["EU SLA Breach Count"].sql_expression).fetchone()[0]
            assert mrr_val > 0
            assert eu_val > 0
        finally:
            sq.close()
    finally:
        try:
            db.execute(text("PRAGMA foreign_keys = OFF"))
        except Exception:
            pass
        db.close()

    # Verify reset=False idempotency
    res_noop = seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=False,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=False,
    )
    assert res_noop["tenants"]["cloudpulse"]["status"] == "already_exists"

    res2 = seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=False,
    )
    assert res2["tenants"]["medvista"]["document_count"] == 8

    # Verify _purge_tenant leaves zero rich module rows for purged tenant
    from scripts.ce_demo_data.schemas_and_data import TENANT_SPECS
    from scripts.seed_enterprise_tenants import _purge_tenant
    db = SessionLocal()
    try:
        mv_tenant = db.query(models.Tenant).filter(models.Tenant.name == TENANT_SPECS["medvista"]["name"]).first()
        mv_tid = mv_tenant.id
        _purge_tenant(db, mv_tenant, str(tmp_path / "vs"))
        for model_cls in (
            models.GlossaryTerm,
            models.SavedAnalysis,
            models.AnalysisRun,
            models.AlertRule,
            models.AlertEvaluationRun,
            models.AlertEvent,
            models.SourceSchemaSnapshot,
            models.QualityRule,
            models.SchemaDriftEvent,
            models.SourceDependency,
            models.Dataset,
        ):
            assert db.query(model_cls).filter(model_cls.tenant_id == mv_tid).count() == 0
    finally:
        try:
            db.execute(text("PRAGMA foreign_keys = OFF"))
        except Exception:
            pass
        db.close()


def test_seed_enterprise_tenants_vision_budget_and_image_chunks(isolated_app, tmp_path, monkeypatch):
    from database import SessionLocal
    import models
    from ingestion import ExtractedContent, NarrativeBlock, VisualBlock, DocumentStats
    from scripts import seed_enterprise_tenants as seeder
    from services.storage import LocalStorageAdapter

    local_store = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))
    monkeypatch.setattr("services.storage.get_storage_service", lambda: local_store)
    monkeypatch.setattr("services.storage.storage_service", local_store)
    monkeypatch.setenv("MAX_SEED_VISION_CALLS", "4")

    import threading
    vision_called_files = []
    vision_lock = threading.Lock()

    def fake_pdf_router(path_str, enable_vision=False):
        name = path_str.replace("\\", "/").split("/")[-1]
        if enable_vision:
            with vision_lock:
                vision_called_files.append(name)
            return ExtractedContent(
                narrative_chunks=[NarrativeBlock(text=f"Summary for {name} [[FIGURE_REF_001]]", page_number=1)],
                visual_chunks=[VisualBlock(reference_id="FIGURE_REF_001", description=f"Vision chart for {name}", page_number=1, visual_type="chart")],
                placeholders={"FIGURE_REF_001": f"Vision chart for {name}"},
                stats=DocumentStats(total_pages=2, image_count=1),
            )
        return ExtractedContent(
            narrative_chunks=[NarrativeBlock(text=f"Offline text for {name}", page_number=1)],
            stats=DocumentStats(total_pages=2, image_count=1),
        )

    monkeypatch.setattr(seeder, "extract_pdf_split_router", fake_pdf_router)

    res = seeder.seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=True,
    )
    assert res["ok"] is True
    assert len(vision_called_files) == 4
    briefs = [f for f in vision_called_files if "Executive_Visual_Brief" in f]
    assert len(briefs) == 3

    db = SessionLocal()
    try:
        img_chunks = db.query(models.DocumentChunk).filter(models.DocumentChunk.content_type == "image").all()
        assert len(img_chunks) > 0
        assert any(c.reference_id == "FIGURE_REF_001" for c in img_chunks)
    finally:
        try:
            db.execute(text("PRAGMA foreign_keys = OFF"))
        except Exception:
            pass
        db.close()

    # Subsequent reset=False should skip Vision pre-extraction
    calls_before_noop = len(vision_called_files)
    res_noop = seeder.seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=False,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=True,
    )
    assert res_noop["ok"] is True
    assert len(vision_called_files) == calls_before_noop









def test_purge_tenant_handles_postgres_style_non_cascade_fks(isolated_app, tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from sqlalchemy import text
    from database import SessionLocal
    import models
    from scripts.seed_enterprise_tenants import seed_enterprise_tenants, _purge_tenant
    from services.storage import LocalStorageAdapter

    local_store = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))
    monkeypatch.setattr("services.storage.get_storage_service", lambda: local_store)
    monkeypatch.setattr("services.storage.storage_service", local_store)

    seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=False,
    )

    db = SessionLocal()
    try:
        db.execute(text("PRAGMA foreign_keys = ON"))
        tenant = db.query(models.Tenant).filter(models.Tenant.name == "CloudPulse B2B SaaS").first()
        user = db.query(models.User).filter(models.User.tenant_id == tenant.id).first()
        conn = db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tenant.id).first()
        doc = db.query(models.Document).filter(models.Document.tenant_id == tenant.id).first()
        wk = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == tenant.id).first()

        db.add(models.QueryLog(tenant_id=tenant.id, user_id=user.id, database_id=conn.id, widget_key_id=wk.id, natural_query="SELECT 1"))
        db.add(models.KpiDefinition(tenant_id=tenant.id, connection_id=conn.id, kpi_title="MRR", target_column="invoices.total_amount"))
        db.add(models.SchemaRegistry(connection_id=conn.id, table_name="invoices", column_name="total_amount", data_type="REAL"))
        db.add(models.DashboardLayout(tenant_id=tenant.id, connection_id=conn.id, document_id=doc.id, layout_name="Default"))
        db.add(models.AiInsight(tenant_id=tenant.id, title="Insight", description="Desc"))
        db.add(models.ApiKey(tenant_id=tenant.id, name="TestKey", key_prefix="ds_test", hashed_key="hash123"))
        db.add(models.TenantInvite(tenant_id=tenant.id, email="invite@cloudpulse.io", token="tok123", expires_at=datetime.now(timezone.utc)))
        db.commit()

        tid = tenant.id
        cid = conn.id
        _purge_tenant(db, tenant, str(tmp_path / "vs"))

        assert db.query(models.Tenant).filter(models.Tenant.id == tid).first() is None
        assert db.query(models.QueryLog).filter(models.QueryLog.tenant_id == tid).count() == 0
        assert db.query(models.KpiDefinition).filter(models.KpiDefinition.tenant_id == tid).count() == 0
        assert db.query(models.SchemaRegistry).filter(models.SchemaRegistry.connection_id == cid).count() == 0
        assert db.query(models.DashboardLayout).filter(models.DashboardLayout.tenant_id == tid).count() == 0
        assert db.query(models.AiInsight).filter(models.AiInsight.tenant_id == tid).count() == 0
        assert db.query(models.ApiKey).filter(models.ApiKey.tenant_id == tid).count() == 0
        assert db.query(models.TenantInvite).filter(models.TenantInvite.tenant_id == tid).count() == 0
    finally:
        try:
            db.execute(text("PRAGMA foreign_keys = OFF"))
        except Exception:
            pass
        db.close()
