"""On-demand public-IP clues for sources present in the caller's own DMARC reports."""
from collections import OrderedDict
from datetime import datetime,timezone
import ipaddress,json,threading,time
from urllib.parse import quote
import dns.exception,dns.resolver,dns.reversename
import falcon,requests
from urllib3.exceptions import HTTPError as UpstreamReadError

LIMIT=128*1024
CACHE_LIMIT=256
_cache=OrderedDict()
_lock=threading.Lock()
_slots=threading.BoundedSemaphore(4)

def public_ip(value):
    try:
        if not isinstance(value,str) or len(value)>45 or '%' in value:raise ValueError()
        ip=ipaddress.ip_address(value)
        if not ip.is_global or ip.is_multicast or ip.is_reserved:raise ValueError()
        return str(ip)
    except ValueError:raise falcon.HTTPBadRequest(title='Choose a public IPv4 or IPv6 address') from None

def hostnames(ip):
    try:
        resolver=dns.resolver.Resolver();resolver.timeout=1;resolver.lifetime=2
        answer=resolver.resolve(dns.reversename.from_address(ip),'PTR',search=False,lifetime=2)
        values=sorted({x.target.to_text(omit_final_dot=True) for x in answer})[:5]
        return {'status':'found' if values else 'not_found','values':values}
    except (dns.resolver.NXDOMAIN,dns.resolver.NoAnswer):return {'status':'not_found','values':[]}
    except (dns.exception.DNSException,OSError,ValueError):return {'status':'unavailable','values':[]}

def network(ip):
    try:
        # Never visit a source IP, PTR hostname, registry-supplied link or redirect.
        with requests.get('https://stat.ripe.net/data/whois/data.json',params={'resource':ip},
                          headers={'Accept':'application/json'},timeout=(2,3),allow_redirects=False,stream=True) as response:
            if response.status_code!=200 or response.headers.get('Content-Type','').split(';')[0].strip()!='application/json':raise ValueError()
            raw=response.raw.read(LIMIT+1,decode_content=True)
            if len(raw)>LIMIT:raise ValueError()
            doc=json.loads(raw)
        if doc.get('status')!='ok' or not isinstance(doc.get('data',{}).get('records'),list):raise ValueError()
        fields={}
        for record in doc['data']['records'][:40]:
            if not isinstance(record,list):raise ValueError()
            for entry in record[:100]:
                if not isinstance(entry,dict):continue
                key=str(entry.get('key','')).lower();value=entry.get('value')
                if key not in ('org-name','orgname','netname','owner','descr','country') or not isinstance(value,str):continue
                value=' '.join(value.split())[:300]
                if value and value not in fields.setdefault(key,[]) and len(fields[key])<3:fields[key].append(value)
        name=next((fields[k][0] for k in ('org-name','orgname','owner','netname','descr') if fields.get(k)),None)
        return {'status':'found' if name else 'not_found','name':name,'description':fields.get('descr',[]),'country':(fields.get('country') or [None])[0]}
    except (requests.RequestException,UpstreamReadError,OSError,ValueError,TypeError,AttributeError):
        return {'status':'unavailable','name':None,'description':[],'country':None}

def lookup(ip):
    with _lock:
        cached=_cache.get(ip)
        if cached and cached[0]>time.monotonic():_cache.move_to_end(ip);return cached[1]
    if not _slots.acquire(blocking=False):raise falcon.HTTPTooManyRequests(title='Server lookups are busy; try again shortly',retry_after=5)
    try:
        result={'ip':ip,'hostname':hostnames(ip),'network':network(ip),'checked_at':datetime.now(timezone.utc).isoformat(),
                'record_url':'https://stat.ripe.net/'+quote(ip,safe='')}
        ttl=60 if any(result[k]['status']=='unavailable' for k in ('hostname','network')) else 3600
        with _lock:
            _cache[ip]=(time.monotonic()+ttl,result);_cache.move_to_end(ip)
            while len(_cache)>CACHE_LIMIT:_cache.popitem(last=False)
        return result
    finally:_slots.release()

class SourceLookup:
    def on_get(self,req,resp,ip):
        from .dmarc_reporting import authorize,installed
        owner=authorize(req);db=req.context['db'];ip=public_ip(ip)
        if not installed(db):raise falcon.HTTPServiceUnavailable(title='DMARC reporting migration required')
        if not db.single("""select 1 from dmarc_reports cross join lateral jsonb_array_elements(data->'rows') r
                            where owner_cid=%s and r->>'source_ip'=%s limit 1""",owner,ip):raise falcon.HTTPNotFound()
        resp.set_header('Cache-Control','no-store')
        req.context['result']=lookup(ip)
