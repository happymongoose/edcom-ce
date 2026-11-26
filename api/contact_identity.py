"""Account-scoped, read-only lookup of a stable contact identity."""
import re
import falcon
from .shared.crud import check_noadmin


class ContactIdentity:
    def on_get(self, req, resp, contact_id):
        check_noadmin(req, True)
        if not re.fullmatch(r"[1-9][0-9]{0,9}", contact_id) or int(contact_id) > 2147483647:
            raise falcon.HTTPBadRequest(title="Invalid contact ID")
        db = req.context["db"]
        row = db.row(
            f'select contact_id,email from contacts."contacts_{db.get_cid()}" where contact_id=%s',
            int(contact_id),
        )
        if row is None:
            raise falcon.HTTPNotFound(title="Contact identity not found", description="contact_identity_not_found")
        req.context["result"] = {"contact_id": row[0], "email": row[1]}
        resp.set_header("Cache-Control", "no-store")
