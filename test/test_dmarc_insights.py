import hashlib
from datetime import datetime,timezone,timedelta
import test_base
from api import dmarc_insights as m
class TestDmarcInsights(test_base.TestBase):
 def setUp(self):
  super().setUp();self.owner=self.user_cookie['cid'];self.other=self.admin_cookie['cid'];self.at=datetime(2026,11,13,tzinfo=timezone.utc);self.clear();self.addCleanup(self.clear)
 def clear(self):self.db.execute('delete from dmarc_reports where owner_cid=any(%s)',[self.owner,self.other])
 def report(self,label,rows,owner=None,age=1):
  end=int((self.at-timedelta(days=age)).timestamp());total=sum(x['count'] for x in rows);passed=sum(x['count'] for x in rows if x['dkim']=='pass' or x['spf']=='pass')
  data={'begin':end-86400,'end':end,'total':total,'aligned':passed,'reporter':'Owned receiver','rows':rows};key=hashlib.sha256(label.encode()).hexdigest()
  self.db.execute('insert into dmarc_reports(owner_cid,report_key,domain,content_hash,data) values(%s,%s,%s,%s,%s)',owner or self.owner,key,'owned.example',key,data)
 def row(self,ip,count,dkim='fail',spf='fail',action='none'):return {'source_ip':ip,'count':count,'dkim':dkim,'spf':spf,'disposition':action}
 def test_one_aligned_check_is_enough_and_provider_actions_are_separate(self):
  self.report('first',[self.row('192.0.2.1',3,'pass'),self.row('192.0.2.2',2,spf='pass'),self.row('192.0.2.3',4,action='reject')])
  view=m.overview(self.db,self.owner,self.at)
  self.assertEqual((view['messages'],view['passed'],view['failed']),(9,5,4));self.assertEqual(view['sources'][0]['ip'],'192.0.2.3');self.assertEqual(view['sources'][0]['rejected'],4)
 def test_account_scope_and_report_period_not_receipt_date(self):
  self.report('old',[self.row('192.0.2.1',90)],age=16);self.report('other',[self.row('192.0.2.2',80)],owner=self.other);self.report('recent',[self.row('192.0.2.3',2,'pass')])
  view=m.overview(self.db,self.owner,self.at);self.assertEqual(view['messages'],2);self.assertEqual(view['reports'],1);self.assertEqual(view['domains'][0]['reporters'],1)
 def test_source_limit_does_not_truncate_domain_or_overall_totals(self):
  self.report('many',[self.row('192.0.2.'+str(x),1) for x in range(1,104)])
  view=m.overview(self.db,self.owner,self.at);self.assertEqual(len(view['sources']),100);self.assertTrue(view['sources_truncated']);self.assertEqual(view['messages'],103);self.assertEqual(view['failed'],103)
 def test_no_reports_is_not_a_clean_bill_of_health(self):
  view=m.overview(self.db,self.owner,self.at);self.assertEqual(view['reports'],0);self.assertEqual(view['sources'],[]);self.assertEqual(view['domains'],[])
 def test_future_period_is_not_presented_as_completed_recent_data(self):
  self.report('future',[self.row('192.0.2.1',100)],age=-1)
  self.report('completed',[self.row('192.0.2.2',3,'pass')])
  view=m.overview(self.db,self.owner,self.at);self.assertEqual(view['messages'],3);self.assertEqual(view['reports'],1)
 def test_only_sending_servers_assigned_to_this_account_are_recognised(self):
  import shortuuid
  parent=self.db.single('select cid from companies where id=%s',self.owner)
  company=self.db.single('select data from companies where id=%s',self.owner);original=company.get('routes',[])
  created=[]
  def clear_routes():
   self.db.execute('update companies set data=data||%s where id=%s',{'routes':original},self.owner)
   for table,ident in reversed(created):self.db.execute('delete from '+table+' where id=%s',ident)
  self.addCleanup(clear_routes)
  route_ids=[]
  for ip in ('192.0.2.1','192.0.2.2'):
   sink,policy,route=[shortuuid.uuid() for _ in range(3)]
   for table,ident,data in [('sinks',sink,{'ipdata':[{'ip':ip}]}),('policies',policy,{'published':{'sinks':[{'sink':sink,'pct':100}]}}),('routes',route,{'published':{'rules':[{'splits':[{'policy':policy,'pct':100}]}]}})]:
    self.db.execute('insert into '+table+'(id,cid,data) values(%s,%s,%s)',ident,parent,data);created.append((table,ident))
   route_ids.append(route)
  self.db.execute('update companies set data=data||%s where id=%s',{'routes':[route_ids[0]]},self.owner)
  self.report('recognition',[self.row('192.0.2.1',2,'pass'),self.row('192.0.2.2',1,'pass')])
  sources={x['ip']:x for x in m.overview(self.db,self.owner,self.at)['sources']}
  self.assertTrue(sources['192.0.2.1']['known_edcom']);self.assertFalse(sources['192.0.2.2']['known_edcom'])
