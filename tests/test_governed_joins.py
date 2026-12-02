"""Tests for NR-5.1-B: Governed Cross-Table Analysis."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from database import Base
from services.join_service import (
    JoinAmbiguityError,
    JoinFanOutError,
    JoinGovernanceError,
    resolve_join_paths,
    sync_joins_from_catalog,
    validate_join_path,
)


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _seed_connection(db, tenant_id: int = 1):
    tenant = models.Tenant(id=tenant_id, name=f"Tenant {tenant_id}")
    db.add(tenant)
    conn = models.DatabaseConnection(
        id=tenant_id * 10,
        tenant_id=tenant_id,
        name="sales_db",
        db_type="sqlite",
    )
    db.add(conn)
    schema = models.DatabaseSchema(
        id=tenant_id * 100,
        connection_id=conn.id,
        schema_name="public",
    )
    db.add(schema)
    db.commit()
    return conn, schema


def test_sync_joins_separates_fk_and_inferred(db_session):
    conn, schema = _seed_connection(db_session)
    db_session.add_all([
        models.TableRelationship(
            schema_id=schema.id,
            kind="foreign_key",
            constraint_name="fk_orders_customers",
            source_table="orders",
            source_columns=["customer_id"],
            target_table="customers",
            target_columns=["id"],
        ),
        models.TableRelationship(
            schema_id=schema.id,
            kind="inferred",
            source_table="orders",
            source_columns=["region_code"],
            target_table="regions",
            target_columns=["code"],
        ),
    ])
    db_session.commit()

    created = sync_joins_from_catalog(db_session, conn.id, conn.tenant_id)
    assert len(created) == 2
    by_target = {j.target_table: j for j in created}
    assert by_target["customers"].status == "approved"
    assert by_target["customers"].source_kind == "foreign_key"
    assert by_target["regions"].status == "pending_review"
    assert by_target["regions"].source_kind == "inferred"


def test_inferred_join_blocked_until_approved(db_session):
    conn, _ = _seed_connection(db_session)
    join = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="orders",
        source_columns=["region_code"],
        target_table="regions",
        target_columns=["code"],
        cardinality="many_to_one",
        source_kind="inferred",
        status="pending_review",
    )
    db_session.add(join)
    db_session.commit()

    with pytest.raises(JoinGovernanceError, match="No approved join path"):
        validate_join_path(db_session, conn.id, conn.tenant_id, "orders", "regions")

    with pytest.raises(JoinGovernanceError, match="not approved"):
        validate_join_path(db_session, conn.id, conn.tenant_id, "orders", "regions", [join.id])


def test_composite_key_and_multi_hop_path(db_session):
    conn, _ = _seed_connection(db_session)
    j1 = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="order_items",
        source_columns=["tenant_id", "order_id"],
        target_table="orders",
        target_columns=["tenant_id", "id"],
        cardinality="many_to_one",
        status="approved",
    )
    j2 = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="orders",
        source_columns=["customer_id"],
        target_table="customers",
        target_columns=["id"],
        cardinality="many_to_one",
        status="approved",
    )
    db_session.add_all([j1, j2])
    db_session.commit()

    plan = validate_join_path(db_session, conn.id, conn.tenant_id, "order_items", "customers")
    assert len(plan.steps) == 2
    assert plan.steps[0].left_columns == ["tenant_id", "order_id"]
    assert plan.requires_pre_aggregation is False


def test_many_to_many_rejected_and_one_to_many_flagged(db_session):
    conn, _ = _seed_connection(db_session)
    m2m = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="orders",
        source_columns=["id"],
        target_table="tags",
        target_columns=["order_id"],
        cardinality="many_to_many",
        status="approved",
    )
    o2m = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="customers",
        source_columns=["id"],
        target_table="orders",
        target_columns=["customer_id"],
        cardinality="one_to_many",
        status="approved",
    )
    db_session.add_all([m2m, o2m])
    db_session.commit()

    with pytest.raises(JoinFanOutError, match="many_to_many"):
        validate_join_path(db_session, conn.id, conn.tenant_id, "orders", "tags", [m2m.id])

    plan = validate_join_path(db_session, conn.id, conn.tenant_id, "customers", "orders", [o2m.id])
    assert plan.requires_pre_aggregation is True


def test_ambiguous_paths_raise_clarification(db_session):
    conn, _ = _seed_connection(db_session)
    j1 = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="orders",
        source_columns=["billing_customer_id"],
        target_table="customers",
        target_columns=["id"],
        cardinality="many_to_one",
        status="approved",
    )
    j2 = models.ApprovedJoin(
        tenant_id=conn.tenant_id,
        connection_id=conn.id,
        source_table="orders",
        source_columns=["shipping_customer_id"],
        target_table="customers",
        target_columns=["id"],
        cardinality="many_to_one",
        status="approved",
    )
    db_session.add_all([j1, j2])
    db_session.commit()

    paths = resolve_join_paths(db_session, conn.id, conn.tenant_id, "orders", "customers")
    assert len(paths) == 2

    with pytest.raises(JoinAmbiguityError) as exc_info:
        validate_join_path(db_session, conn.id, conn.tenant_id, "orders", "customers")
    assert len(exc_info.value.candidate_paths) == 2
