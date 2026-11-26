"""Tag deltas for existing contacts; never imports or resubscribes."""
from contextlib import nullcontext
import falcon
from jsonschema import validate, ValidationError
from .shared.crud import check_noadmin
from .shared.utils import emailre
from .shared import contacts
from .shared.webhooks import send_webhooks

SCHEMA = {"type": "object", "required": ["contact_id"], "additionalProperties": False,
    "properties": {"contact_id": {"type": "integer", "minimum": 1},
        **{key: {"type": "array", "maxItems": 25, "uniqueItems": True,
                 "items": {"type": "string", "pattern": "^[a-z0-9_][a-z0-9_ .#-]{0,99}$"}}
           for key in ("tags", "removetags")}}}

class ExistingContactTags:
    def on_post(self, req, resp, email):
        check_noadmin(req, True)
        doc = req.context.get("doc")
        try:
            validate(doc, SCHEMA)
        except ValidationError:
            raise falcon.HTTPBadRequest(title="Invalid tag update")
        added, removed = doc.get("tags", []), doc.get("removetags", [])
        email = email.strip().lower()
        if not emailre.fullmatch(email) or not 1 <= len(added) + len(removed) <= 25 or set(added) & set(removed):
            raise falcon.HTTPBadRequest(title="Invalid tag update")
        db = req.context["db"]
        cid = db.get_cid()
        webhook_msgs = []
        with db.transaction() if db.conn.autocommit else nullcontext():
            contacts.lock_exit_rule_changes(db, cid)
            row = db.row(f'select contact_id from contacts."contacts_{cid}" where email=%s for update', email)
            if not row:
                raise falcon.HTTPNotFound(title="Contact not found", description="Contact not found")
            if row[0] != doc["contact_id"]:
                raise falcon.HTTPConflict(title="Contact changed")
            for tag in added:
                db.execute("insert into alltags (cid,tag,added,count) values (%s,%s,now(),0) on conflict (cid,tag) do nothing", cid, tag)
            contacts.update_tags(db, cid, [email], added + ["-" + tag for tag in removed], webhook_msgs,
                                 email_contact_ids=[(email, row[0])])
        if webhook_msgs:
            send_webhooks(db, cid, webhook_msgs)
        resp.set_header("Cache-Control", "no-store")
        req.context["result"] = {"contact_id": row[0], "updated": True}
