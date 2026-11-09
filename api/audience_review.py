"""Server validation for the new studio's explicit send/schedule review."""
import hashlib
import json
from datetime import datetime,timezone
from dateutil.parser import isoparse
import falcon


def fingerprint(campaign):
    fields=('lists','segments','tags','supplists','suppsegs','supptags','is_resend','route')
    return hashlib.sha256(json.dumps({field:campaign.get(field) for field in fields},sort_keys=True,separators=(',',':')).encode()).hexdigest()


def validate(req,campaign):
    if req.get_header('X-EDCOM-Reviewed')!='true' or campaign.get('when') not in ('now','schedule'):return
    db=req.context['db'];ident=req.get_header('X-EDCOM-Audience-Review')
    record=db.single("select data from taskgather where id=%s and data->>'owner_cid'=%s and data->>'campaign_id'=%s",ident,db.get_cid(),campaign['id'])
    result=(record or {}).get('result') or {}
    if not result.get('complete') or record.get('audience_fingerprint')!=fingerprint(campaign):
        raise falcon.HTTPConflict(title='Audience review is missing or changed',description='Refresh the audience and review it again before sending or scheduling.')
    try:age=(datetime.now(timezone.utc)-isoparse(result['checked_at'])).total_seconds()
    except (KeyError,TypeError,ValueError):age=999999
    if not -60<=age<=300:
        raise falcon.HTTPConflict(title='Audience review is stale',description='Refresh the audience and review it again.')
    if not isinstance(result.get('remaining'),int) or result['remaining']<=0:
        raise falcon.HTTPBadRequest(title='No eligible recipients')
    if campaign.get('when')=='schedule':
        try:
            instant=isoparse(campaign.get('scheduled_for',''))
            valid=instant.tzinfo is not None and instant>datetime.now(timezone.utc)
        except (ValueError,TypeError,OverflowError):valid=False
        if not valid:raise falcon.HTTPBadRequest(title='Choose a future schedule with an explicit timezone')
