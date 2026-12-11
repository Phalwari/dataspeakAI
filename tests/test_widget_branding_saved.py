"""Saved widget branding (title and sound) must reach the public widget config."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base  # noqa: E402
import models  # noqa: E402
import schemas  # noqa: E402


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def test_saved_title_and_sound_are_persisted_and_served_to_the_widget(db):
    from routers.chatbot_config import update_chatbot_config
    from routers.widget import get_widget_config

    tenant = models.Tenant(name="BrandCo")
    db.add(tenant)
    db.flush()
    admin = models.User(tenant_id=tenant.id, email="admin@brandco.io", hashed_password="x", role="Admin", is_verified=True)
    db.add(admin)
    db.add(models.WidgetKey(tenant_id=tenant.id, public_key="pk_live_brandco", allowed_origins=["https://brandco.io"]))
    db.commit()

    saved = update_chatbot_config(
        schemas.ChatbotConfigCreate(
            theme_color="#7c3aed",
            widget_title="BrandCo Helper",
            greeting_message="Welcome to BrandCo!",
            position="bottom-left",
            welcome_delay=2,
            max_history=12,
            sound_enabled=True,
        ),
        current_user=admin,
        db=db,
    )
    assert saved.widget_title == "BrandCo Helper"
    assert saved.sound_enabled is True

    served = get_widget_config(request=None, response=None, key="pk_live_brandco", db=db)
    assert served.widget_title == "BrandCo Helper"
    assert served.sound_enabled is True
    assert served.theme_color == "#7c3aed"
    assert served.greeting_message == "Welcome to BrandCo!"
    assert served.position == "bottom-left"
