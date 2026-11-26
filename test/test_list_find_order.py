"""Stable contact sorting across bucket boundaries and legacy task contracts."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import falcon
from api import lists


class ListFindOrderTest(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        for index in range(137):
            row={'Email':[f'person-{index:03}@example.invalid'], '!!added':[[9,10,100][index%3]],
                 'Name':[['same','SAME','Zulu'][index%3]]}
            if index%4==0: row['!!tags']=['red','blue']
            if index==136: row['Only on last contact']=['present']
            self.rows.append(row)

    def page(self, column, desc=False, before=None, after=None, buckets=3, modern=True):
        sort={'id':column,'desc':desc}
        with patch.object(lists,'get_segment_rows',side_effect=lambda db,cid,bucket,factors,total:[r for i,r in enumerate(self.rows) if i%total==bucket]), \
             patch.object(lists,'get_segment_sentrows',return_value=[]), \
             patch.object(lists,'segment_eval_parts',return_value=True):
            parts=[lists.do_list_find(MagicMock(),'owned',{'parts':[],'operator':'and'},sort,before,after,
                    bucket,[],buckets,[],modern) for bucket in range(buckets)]
        return lists.list_find_finish(parts)['result']

    def verify_pages(self, column, expected, desc=False):
        if desc: expected=list(reversed(expected))
        pages=[]; after=None
        for index in range(4):
            page=self.page(column,desc,after=after)
            pages.append(page)
            self.assertEqual(index>0,page['has_previous'])
            self.assertEqual(137,page['count'])
            self.assertIn('Only on last contact',page['allprops'])
            self.assertEqual(1,page['allprops'].count('Email'))
            if not page['has_next']: break
            after=page['last_cursor']
        emails=[row['Email'] for page in pages for row in page['rows']]
        self.assertEqual(expected,emails)
        self.assertEqual(137,len(set(emails)))
        for index in range(len(pages)-1,0,-1):
            previous=self.page(column,desc,before=pages[index]['first_cursor'])
            self.assertEqual(pages[index-1]['rows'],previous['rows'])

    def test_numeric_creation_dates_in_both_directions_with_many_equal_values(self):
        expected=[self.rows[i]['Email'][0] for group in range(3) for i in range(137) if i%3==group]
        for desc in (False,True):
            with self.subTest(desc=desc):self.verify_pages('!!added',expected,desc)

    def test_case_insensitive_custom_field_sort_keeps_equal_values_and_pages_stable(self):
        expected=[r['Email'][0] for i,r in enumerate(self.rows) if i%3!=2]+[r['Email'][0] for i,r in enumerate(self.rows) if i%3==2]
        for desc in (False,True):
            with self.subTest(desc=desc):self.verify_pages('Name',expected,desc)

    def test_missing_tags_and_empty_value_cursors_work_in_both_directions(self):
        expected=[r['Email'][0] for i,r in enumerate(self.rows) if i%4]+[r['Email'][0] for i,r in enumerate(self.rows) if i%4==0]
        for desc in (False,True):
            with self.subTest(desc=desc):self.verify_pages('!!tags',expected,desc)

    def test_original_email_cursor_and_row_contract_are_preserved_without_optin(self):
        first=self.page('Email',modern=False)
        second=self.page('Email',after=first['rows'][-1]['Email'],modern=False)
        self.assertNotIn('!!added',first['allprops'])
        self.assertNotIn('!!added',first['rows'][0])
        self.assertNotIn('metadata_version',first)
        self.assertEqual(self.rows[50]['Email'][0],second['rows'][0]['Email'])

    def test_selected_column_stays_visible_when_the_filtered_rows_have_no_values(self):
        self.rows=self.rows[:20]
        self.assertIn('Only on last contact',self.page('Only on last contact')['allprops'])

    def test_mixed_worker_generations_never_claim_enhanced_metadata(self):
        common={'count':1,'sort':{'id':'Email'},'before':None,'after':None,'has_previous':False,'has_next':False}
        old=dict(common,rows=[{'Email':'old@example.invalid'}])
        new=dict(common,include_added=True,rows=[{'Email':'new@example.invalid','!!added':'10'}])
        self.assertNotIn('metadata_version',lists.list_find_finish([old,new])['result'])

    def test_http_cursor_is_normalized_without_changing_parent_or_child_task_signatures(self):
        db=MagicMock();db.lists.get.return_value={'cid':'owned','id':'list'}
        req=SimpleNamespace(context={'admin':False,'api':False,'db':db,'doc':{'operator':'and','parts':[],
            'sort':{'id':'!!added','desc':True},'include_added':True,
            'after':{'value':'10','email':'person@example.invalid'}}})
        with patch.object(lists,'segment_get_campaignids',return_value=[]),patch.object(lists,'segment_get_params',return_value=(3,[])), \
             patch.object(lists,'gather_init',return_value='gather'),patch.object(lists,'run_task') as run:
            lists.ListFind().on_post(req,falcon.Response(),'list')
        args=run.call_args.args
        self.assertEqual(10,len(args))
        self.assertEqual('10',args[5])
        self.assertEqual('person@example.invalid',args[3]['cursor_email'])
        with patch.object(lists,'run_tasks') as children:
            lists.list_find_start.run(*args[1:])
        self.assertEqual(3,len(children.call_args.args[0]))
        self.assertTrue(all(len(child)==11 for child in children.call_args.args[0]))

    def test_invalid_order_or_cursor_fails_before_dispatch(self):
        for change in ({'sort':{'id':'Email','desc':'yes'}},{'before':{'value':[],'email':'a@example.invalid'}},
                       {'before':'a','after':'b'},{'include_added':'true'},
                       {'sort':{'id':'!!added'},'after':{'value':False,'email':'a@example.invalid'}}):
            doc={'sort':{'id':'Email'},**change}
            with self.subTest(change=change),self.assertRaises(falcon.HTTPBadRequest):lists.validate_list_find_order(doc)


if __name__=='__main__':unittest.main()
