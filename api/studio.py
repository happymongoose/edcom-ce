"""New editor URLs fail closed on older servers instead of becoming live writes."""
import falcon
from .shared.crud import check_noadmin


class Record:
    def __init__(self,resource):self.resource=resource
    def on_get(self,req,resp,id):
        check_noadmin(req);self.resource.on_get(req,resp,id)
    def on_patch(self,req,resp,id):
        check_noadmin(req)
        if not req.get_header('If-Match'):raise falcon.HTTPBadRequest(title='A current editor revision is required')
        self.resource.on_patch(req,resp,id)


class ReviewedStart:
    def __init__(self,resource):self.resource=resource
    def on_post(self,req,resp,id):
        check_noadmin(req)
        if req.get_header('X-EDCOM-Reviewed')!='true':raise falcon.HTTPBadRequest(title='A fresh send review is required')
        self.resource.on_post(req,resp,id)
