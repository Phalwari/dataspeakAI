"""Release the rows that block deleting a database connection."""
from __future__ import annotations

from sqlalchemy.orm import Session

import models


def detach_connection_dependents(db: Session, connection: models.DatabaseConnection) -> bool:
    """Prepare `connection` for deletion; returns True when it disconnected a connector.

    These tables reference the connection without an ON DELETE rule (the baseline schema
    is built from models.py), so Postgres refuses the delete while any of their rows
    remain. Query history stays (the monthly query quota counts it) but is unlinked;
    grants, the column registry and KPI definitions only existed for this source and go
    with it. Everything else is removed by ON DELETE CASCADE / SET NULL. Nothing is
    committed here: the caller deletes the connection and commits once.

    A connector (e.g. Shopify) that feeds this database is disconnected with it, the same
    way its Disconnect button does it (status and wiped secrets), so no later sync brings
    the deleted database back. Disconnecting alone keeps the database.
    """
    conn_id = connection.id
    kpi_ids = [
        row.id
        for row in db.query(models.KpiDefinition.id).filter(models.KpiDefinition.connection_id == conn_id).all()
    ]
    if kpi_ids:
        db.query(models.AlertRule).filter(models.AlertRule.kpi_id.in_(kpi_ids)).update(
            {models.AlertRule.kpi_id: None}, synchronize_session=False
        )
        db.query(models.KpiDefinition).filter(models.KpiDefinition.id.in_(kpi_ids)).delete(synchronize_session=False)
    db.query(models.QueryLog).filter(models.QueryLog.database_id == conn_id).update(
        {models.QueryLog.database_id: None}, synchronize_session=False
    )
    db.query(models.DashboardLayout).filter(models.DashboardLayout.connection_id == conn_id).update(
        {models.DashboardLayout.connection_id: None}, synchronize_session=False
    )
    db.query(models.UserDatabaseAccess).filter(models.UserDatabaseAccess.database_id == conn_id).delete(
        synchronize_session=False
    )
    db.query(models.SchemaRegistry).filter(models.SchemaRegistry.connection_id == conn_id).delete(
        synchronize_session=False
    )
    installations = db.query(models.ConnectorInstallation).filter(
        models.ConnectorInstallation.tenant_id == connection.tenant_id,
        models.ConnectorInstallation.database_connection_id == conn_id,
    ).all()
    disconnected = False
    for inst in installations:
        if (inst.status or "").lower() == "active":
            inst.status = "disconnected"
            inst.encrypted_credentials = None
            inst.encrypted_webhook_secret = None
            disconnected = True
        inst.database_connection_id = None
    return disconnected
