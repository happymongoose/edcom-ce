import copy,json,re
import pytest
from api import email_text_transfer as t


def source(email,setup=None):
    return {'id':'ownedEmail','email':email,'setup':setup,'fingerprint':t.fingerprint(email,setup)}

def doc(email,setup=None):return t.export_document('ownedAccount','ownedAutomation','Text export',[source(email,setup)])

def change(document,uid,value):
    pattern=r'(<!-- edcom-text:e0\.'+uid+r' -->\n)(`{6,})text\n.*?\n\2'
    return re.sub(pattern,lambda m:m[1]+t.fenced(value),document,count=1,flags=re.S)

def fixtures():
    raw={'name':'HTML','subject':'Hello {{Name}}','preheader':'Preview','type':'raw','rawText':'<html><head><style>a{color:red}</style></head><body><p> Hello &amp; {{Name}} </p><a href="https://example.test/path?a=1&amp;b=2"><b>Open gift</b></a><img src="https://example.test/x.png" alt="Gift"></body></html>','fromemail':'sender@example.test','replyto':'human@example.test','track_replies':True,'reply_tags':['reply']}
    legacy={'name':'Legacy','subject':'Hello','type':'','rawText':'<p>Unused fallback</p>','parts':[{'type':'Columns','parts':[[{'type':'Text','content':{'blocks':[{'key':'abc','text':'Hello 🌍 friend','type':'unstyled','depth':0,'inlineStyleRanges':[{'offset':0,'length':5,'style':'BOLD'}],'entityRanges':[{'offset':8,'length':6,'key':0}],'data':{}}],'entityMap':{'0':{'type':'LINK','mutability':'MUTABLE','data':{'url':'https://example.test/gift'}}}}}],[{'type':'Button','text':'Gift','link':'https://example.test/gift'},{'type':'Image','src':'https://example.test/image.png'}]]}],'bodyStyle':{'backgroundColor':'#abcdef'}}
    bee={'name':'BeeFree','subject':'Bee','type':'beefree','rawText':json.dumps({'html':'<p>Hello &amp; welcome</p><a href="https://example.test">Gift</a>','json':{'page':{'rows':[{'columns':[{'modules':[{'descriptor':{'text':{'html':'<p>Hello &amp; welcome</p>'}}},{'descriptor':{'button':{'label':'Gift','href':'https://example.test'}}}]}]}]}}},indent=2)}
    legacy['parts'][0]['widths']=[6,6]
    legacy['parts'][0]['id']='owned-columns'
    legacy['parts'][0]['parts'][0][0]['id']='owned-text'
    legacy['parts'][0]['parts'][1][0]['id']='owned-button'
    legacy['parts'][0]['parts'][1][1]['id']='owned-image'
    paragraph='<p><strong>Hello</strong> 🌍 <a href="https://example.test/gift">friend</a></p>'
    legacy['parts'][0]['parts'][0][0]['html']=paragraph
    legacy['parts'][0]['parts'][1][0]['html']='<a href="https://example.test/gift">Gift</a>'
    legacy['parts'][0]['parts'][1][1]['html']='<img src="https://example.test/image.png">'
    legacy['parts'][0]['html']='<table><tr><td>'+paragraph+'</td><td><a href="https://example.test/gift">Gift</a><img src="https://example.test/image.png"></td></tr></table>'
    return [raw,dict(raw,name='WYSIWYG',type='wysiwyg'),legacy,bee]

@pytest.mark.parametrize('email',fixtures())
def test_unchanged_roundtrip_preserves_exact_full_email(email):
    payload,result=t.parse_document(doc(email));assert result[0]['email']==email
    assert result[0]['email'].get('rawText')==email.get('rawText')
    assert t.parse_document(doc(result[0]['email']))[1][0]['email']==email

def test_html_edits_escape_text_preserve_links_styles_images_variables_and_entities():
    email=fixtures()[0];result=t.parse_document(change(doc(email),'body0','Hi <friend> & {{Name}}\nWelcome'))[1][0]['email']
    assert '<p> Hi &lt;friend&gt; &amp; {{Name}}<br>Welcome </p>' in result['rawText']
    for token in ['href="https://example.test/path?a=1&amp;b=2"','<b>Open gift</b>','<img src="https://example.test/x.png" alt="Gift">','a{color:red}']:assert token in result['rawText']

def test_beefree_updates_html_and_editor_json_together():
    result=t.parse_document(change(doc(fixtures()[3]),'body0','Welcome back'))[1][0]['email']
    bee=json.loads(result['rawText']);assert '<p>Welcome back</p>' in bee['html']
    assert bee['json']['page']['rows'][0]['columns'][0]['modules'][0]['descriptor']['text']['html']=='<p>Welcome back</p>'
    assert 'https://example.test' in bee['html']

def test_ambiguous_beefree_edit_is_rejected_but_unchanged_copy_works():
    email=fixtures()[3];bee=json.loads(email['rawText']);bee['json']['duplicate']={'html':'<p>Hello &amp; welcome</p>'};email['rawText']=json.dumps(bee)
    assert t.parse_document(doc(email))[1][0]['email']==email
    with pytest.raises(t.TransferError,match='uniquely'):t.parse_document(change(doc(email),'body0','Changed'))

def test_draftjs_styled_unicode_edit_retains_ranges_and_link_metadata():
    result=t.parse_document(change(doc(fixtures()[2]),'body0','Hello 🌍 dear friend'))[1][0]['email']
    block=result['parts'][0]['parts'][0][0]['content']['blocks'][0]
    assert 'dear friend' in result['parts'][0]['html'];assert 'dear friend' in result['parts'][0]['parts'][0][0]['html'];assert block['text']=='Hello 🌍 dear friend';assert block['inlineStyleRanges']==[{'offset':0,'length':5,'style':'BOLD'}]
    entity=block['entityRanges'][0];assert block['text'][entity['offset']:entity['offset']+entity['length']]=='dear friend'
    assert result['parts'][0]['parts'][0][0]['content']['entityMap']==fixtures()[2]['parts'][0]['parts'][0][0]['content']['entityMap']

def test_variants_and_punctuation_fences_survive_without_starting_anything():
    setup={'variants':[{'subject':'One','weight':40},{'subject':'Two','weight':60}],'maximum_sends':2000,'hours':2000,'metric':'ctr'}
    result=t.parse_document(change(doc(fixtures()[0],setup),'variant1','Two {{Name}} *gift* `yes`'))[1][0]
    assert result['setup']['variants'][1]=={'subject':'Two {{Name}} *gift* `yes`','weight':60};assert result['variant_changed']
    value='Markdown # [] \n\n``````code {{Name}}';assert t.parse_document(change(doc(fixtures()[0]),'body0',value))[1][0]['email']

@pytest.mark.parametrize('alter',[
 lambda s:s.replace(t.MAGIC,'<!-- edcom-email-text:2 -->'),
 lambda s:s.replace('e0.subject','e0.unknown'),
 lambda s:s.replace('e0.body0','e0.subject'),
 lambda s:s.replace('<!-- edcom-text:e0.subject -->','<!-- edcom-text:e0.subject -->\ninvalid'),
 lambda s:s.replace('"fingerprint":"','"fingerprint":"tampered'),
 lambda s:s.replace('"setup":null','"setup":[]'),
])
def test_malformed_files_fail_closed(alter):
    with pytest.raises(t.TransferError):t.parse_document(alter(doc(fixtures()[0])))

def test_bounds_and_single_line_headers():
    with pytest.raises(t.TransferError):t.parse_document('x'*(t.MAX_BYTES+1))
    with pytest.raises(t.TransferError):t.parse_document(change(doc(fixtures()[0]),'subject','Header\nInjected'))
    email=fixtures()[0];email['rawText']='<div>'*300+'Hello'+'</div>'*300
    with pytest.raises(t.TransferError):doc(email)
