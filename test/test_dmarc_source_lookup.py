import hashlib,json
from unittest.mock import patch,Mock
import dns.resolver
import test_base
from api import dmarc_source_lookup as m
class TestSourceLookup(test_base.TestBase):
 def setUp(self):
  super().setUp();self.owner=self.user_cookie['cid'];self.other=self.admin_cookie['cid'];self.clear();self.addCleanup(self.clear)
  with m._lock:m._cache.clear()
 def clear(self):self.db.execute('delete from dmarc_reports where owner_cid=any(%s)',[self.owner,self.other])
 def report(self,ip='8.8.8.8',owner=None):
  key=hashlib.sha256((ip+(owner or self.owner)).encode()).hexdigest()
  self.db.execute('insert into dmarc_reports(owner_cid,report_key,domain,content_hash,data) values(%s,%s,%s,%s,%s)',owner or self.owner,key,'owned.example',key,{'rows':[{'source_ip':ip}]})
 def get(self,ip='8.8.8.8',cookie=None):
  c=cookie or self.user_cookie
  return self.simulate_get('/api/dmarc-reporting/sources/'+ip+'/lookup',headers={'X-Auth-UID':c['uid'],'X-Auth-Cookie':c['id']})
 def test_only_owned_sources_are_lookupable_even_when_another_account_primed_cache(self):
  self.report(owner=self.other)
  with patch.object(m,'lookup',return_value={'ip':'8.8.8.8'}) as lookup:
   self.assertEqual(self.get().status_code,404);lookup.assert_not_called()
   self.assertEqual(self.get(cookie=self.admin_cookie).status_code,200);self.assertEqual(lookup.call_count,1)
 def test_ipv4_and_ipv6_work_and_do_not_change_database_state(self):
  for ip in ('8.8.8.8','2606:4700:4700::1111'):
   self.report(ip)
   with patch.object(m,'lookup',return_value={'ip':ip}) as lookup:
    result=self.get(ip);self.assertEqual(result.status_code,200);self.assertEqual(result.json['ip'],ip);self.assertIn('no-store',result.headers['cache-control']);lookup.assert_called_once_with(ip)
  self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),2)
 def test_private_reserved_multicast_zone_and_invalid_addresses_never_issue_requests(self):
  for ip in ('127.0.0.1','10.0.0.1','169.254.169.254','192.0.2.1','224.0.0.1','::1','fc00::1','fe80::1%eth0','bad-ip'):
   with patch.object(m,'lookup') as lookup:
    self.assertEqual(self.get(ip).status_code,400,ip);lookup.assert_not_called()
 def test_unsigned_and_query_parameter_requests_are_denied(self):
  with patch.object(m,'lookup') as lookup:
   self.assertIn(self.simulate_get('/api/dmarc-reporting/sources/8.8.8.8/lookup').status_code,(401,403))
   self.assertEqual(self.get('8.8.8.8?url=http://127.0.0.1').status_code,404) # malformed route cannot proxy anything
   c=self.user_cookie
   response=self.simulate_get('/api/dmarc-reporting/sources/8.8.8.8/lookup',query_string='url=http://127.0.0.1',headers={'X-Auth-UID':c['uid'],'X-Auth-Cookie':c['id']})
   self.assertEqual(response.status_code,400);lookup.assert_not_called()
 def test_cache_is_bounded_and_expires_and_partial_failures_are_preserved(self):
  with patch.object(m,'CACHE_LIMIT',2),patch.object(m,'hostnames',return_value={'status':'not_found','values':[]}) as ptr,patch.object(m,'network',return_value={'status':'unavailable','name':None,'description':[],'country':None}),patch.object(m.time,'monotonic',return_value=0):
   first=m.lookup('8.8.8.8');self.assertEqual(m.lookup('8.8.8.8'),first);self.assertEqual(ptr.call_count,1)
   m.lookup('1.1.1.1');m.lookup('9.9.9.9');self.assertEqual(len(m._cache),2)
  with patch.object(m,'hostnames',return_value={'status':'found','values':['dns.google']}) as ptr,patch.object(m,'network',return_value={'status':'found','name':'Google','description':[],'country':'US'}),patch.object(m.time,'monotonic',return_value=100):
   m.lookup('9.9.9.9');ptr.assert_called_once()
 def response(self,doc,status=200,ctype='application/json'):
  r=Mock(status_code=status,headers={'Content-Type':ctype});r.raw.read.return_value=json.dumps(doc).encode();r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False);return r
 def test_network_uses_only_fixed_https_endpoint_no_redirect_and_filtered_fields(self):
  doc={'status':'ok','data':{'records':[[{'key':'org-name','value':'Owned provider'},{'key':'descr','value':'Network description'},{'key':'e-mail','value':'private-contact@example.invalid'},{'key':'details_link','value':'http://127.0.0.1/'}]]}}
  with patch.object(m.requests,'get',return_value=self.response(doc)) as request:
   data=m.network('8.8.8.8');self.assertEqual(data['name'],'Owned provider');self.assertNotIn('private-contact',repr(data))
   args,kwargs=request.call_args;self.assertEqual(args,('https://stat.ripe.net/data/whois/data.json',));self.assertEqual(kwargs['params'],{'resource':'8.8.8.8'});self.assertFalse(kwargs['allow_redirects']);self.assertEqual(kwargs['timeout'],(2,3))
 def test_oversized_malformed_redirect_and_timeout_results_are_unavailable(self):
  responses=[self.response({},302),self.response([],200),self.response({},200,'text/html'),self.response({'status':'ok','data':{'records':[{}]}})]
  large=self.response({});large.raw.read.return_value=b'x'*(m.LIMIT+1);responses.append(large)
  for response in responses:
   with patch.object(m.requests,'get',return_value=response):self.assertEqual(m.network('8.8.8.8')['status'],'unavailable')
  with patch.object(m.requests,'get',side_effect=m.requests.Timeout()):self.assertEqual(m.network('8.8.8.8')['status'],'unavailable')
 def test_dns_missing_and_temporary_failure_are_distinct_and_bounded(self):
  resolver=Mock();value=Mock();value.target.to_text.return_value='dns.google';resolver.resolve.return_value=[value]
  with patch.object(m.dns.resolver,'Resolver',return_value=resolver):
   self.assertEqual(m.hostnames('8.8.8.8')['values'],['dns.google']);self.assertEqual(resolver.resolve.call_args.kwargs,{'search':False,'lifetime':2})
   resolver.resolve.side_effect=dns.resolver.NXDOMAIN();self.assertEqual(m.hostnames('8.8.8.8')['status'],'not_found')
   resolver.resolve.side_effect=dns.resolver.LifetimeTimeout();self.assertEqual(m.hostnames('8.8.8.8')['status'],'unavailable')
 def test_busy_lookup_returns_retryable_error_without_outbound_requests(self):
  with patch.object(m,'_slots') as slots,patch.object(m,'hostnames') as ptr:
   slots.acquire.return_value=False
   with self.assertRaises(m.falcon.HTTPTooManyRequests):m.lookup('8.8.8.8')
   ptr.assert_not_called();slots.release.assert_not_called()

 def test_api_keys_cannot_use_the_private_lookup_endpoint(self):
  import secrets
  user=self.db.users.get(self.user_cookie['uid']);old=user.get('apikey');key=secrets.token_hex(24)
  self.db.users.patch(user['id'],{'apikey':key})
  try:
   with patch.object(m,'lookup') as lookup:
    response=self.simulate_get('/api/dmarc-reporting/sources/8.8.8.8/lookup',headers={'X-Auth-APIKey':key})
    self.assertEqual(response.status_code,403);lookup.assert_not_called()
  finally:self.db.users.patch(user['id'],{'apikey':old})
 def test_valid_administrator_impersonation_is_limited_to_the_selected_account(self):
  self.report();c=self.admin_cookie
  headers={'X-Auth-UID':c['uid'],'X-Auth-Cookie':c['id'],'X-Auth-Impersonate':self.owner}
  with patch.object(m,'lookup',return_value={'ip':'8.8.8.8'}) as lookup:
   self.assertEqual(self.simulate_get('/api/dmarc-reporting/sources/8.8.8.8/lookup',headers=headers).status_code,200)
   headers.pop('X-Auth-Impersonate')
   self.assertEqual(self.simulate_get('/api/dmarc-reporting/sources/8.8.8.8/lookup',headers=headers).status_code,404)
   self.assertEqual(lookup.call_count,1)
