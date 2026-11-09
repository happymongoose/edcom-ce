from pathlib import Path
from urllib.parse import urlsplit
from audit_ui_routes import inventory


def test_every_existing_route_has_a_redesign_workstream_without_changing_its_path():
    rows=inventory(Path('/workspace'))
    assert len(rows)>100
    assert all(row['group'] for row in rows)
    assert any(row['route']=='/broadcasts/template' for row in rows)
    assert any(row['route']=='/automations/:automation_id/emails/:email_id' for row in rows)
    assert any(row['route']=='/contacts/editcontact' for row in rows)
    assert any(row['route']=='/backups' for row in rows)


def test_workspace_destination_links_point_to_retained_routes():
    import re
    rows=inventory(Path('/workspace'))
    routes={row['route'] for row in rows}
    source=Path('/workspace/client/src/utils/workspaceNavigation.js').read_text()
    links=re.findall(r"\['[^']+',\s*'[^']+',\s*'(/[^']+)'",source)
    assert links
    for link in links:
        assert urlsplit(link).path in routes,link
