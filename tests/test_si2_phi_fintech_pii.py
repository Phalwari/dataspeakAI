"""SI-2.2-B-T01: Opt-in Healthcare PHI & Fintech regex packs in pii_service.py."""
from __future__ import annotations

import models
from services.pii_service import (
    get_tenant_pii_redaction_rules,
    mask_for_llm_egress,
    mask_pii_text,
)


def test_healthcare_phi_pack_masks_regulated_tokens():
    sample = (
        "Patient MRN-123456 seen by NPI: 1234567890 DEA: AB1234567 "
        "DOB: 1984-05-12 date of birth May 12, 1984 Patient ID: PT-99812"
    )
    masked = mask_pii_text(sample, pii_redaction_rules={"healthcare_phi": True})
    assert "123456" not in masked
    assert "1234567890" not in masked
    assert "AB1234567" not in masked
    assert "1984-05-12" not in masked
    assert "May 12, 1984" not in masked
    assert "PT-99812" not in masked
    assert "[REDACTED_MRN]" in masked
    assert "[REDACTED_NPI]" in masked
    assert "[REDACTED_DEA]" in masked
    assert "[REDACTED_DOB]" in masked
    assert "[REDACTED_PATIENT_ID]" in masked


def test_fintech_pack_masks_iban_routing_and_account_tokens():
    sample = "Wire to IBAN DE89370400440532013000 Routing: 021000021 Account Token: tok_9f8e7d6c5b"
    masked = mask_pii_text(sample, pii_redaction_rules={"fintech": True})
    assert "DE89370400440532013000" not in masked
    assert "021000021" not in masked
    assert "tok_9f8e7d6c5b" not in masked
    assert "[REDACTED_IBAN]" in masked
    assert "[REDACTED_ROUTING]" in masked
    assert "[REDACTED_ACCOUNT_TOKEN]" in masked


def test_default_off_avoids_false_positive_masking():
    # Review Focus #4: non-healthcare tenant with pii_redaction_rules=None or {} must NOT mask
    sample = "Order NPI 1234567890 and Routing 021000021 MRN-123456"
    assert mask_pii_text(sample) == sample
    assert mask_pii_text(sample, pii_redaction_rules={}) == sample
    rows = [{"note": sample}]
    egress = mask_for_llm_egress(rows, pii_columns=set(), pii_redaction_rules=None)
    assert egress[0]["note"] == sample


def test_get_tenant_pii_redaction_rules_loads_from_security_policy(isolated_db):
    tenant = models.Tenant(name="MedVistaTest")
    isolated_db.add(tenant)
    isolated_db.flush()
    assert get_tenant_pii_redaction_rules(isolated_db, tenant.id) == {}

    isolated_db.add(
        models.SecurityPolicy(
            tenant_id=tenant.id,
            pii_redaction_rules={"healthcare_phi": True, "fintech": False},
        )
    )
    isolated_db.commit()
    assert get_tenant_pii_redaction_rules(isolated_db, tenant.id) == {
        "healthcare_phi": True,
        "fintech": False,
    }
