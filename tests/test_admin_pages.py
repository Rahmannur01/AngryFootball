import asyncio
from pathlib import Path

from backend.modules.admin import router as admin_router_module


def test_admin_pages_are_registered_and_exist() -> None:
    paths = {route.path for route in admin_router_module.router.routes}

    assert "/admin/users" in paths
    assert "/admin/football-statistics" in paths

    users_response = asyncio.run(admin_router_module.users_page())
    statistics_response = asyncio.run(
        admin_router_module.football_statistics_page()
    )

    assert Path(users_response.path).is_file()
    assert Path(statistics_response.path).is_file()

    users_html = Path(users_response.path).read_text(encoding="utf-8")
    assert "/static/frontend/admin/src/users.js" in users_html
    assert 'id="users-body"' in users_html
    assert 'id="user-form"' in users_html
