"""Versioned Markdown copy editing with exact unchanged design round trips."""
import copy, difflib, hashlib, html, json, re
from collections import defaultdict
from html.parser import HTMLParser

MAGIC = '<!-- edcom-email-text:1 -->'
PAYLOAD = '<!-- edcom-preserved-design:1 -->'
FIELDS = ('name','subject','preheader','fromname','fromemail','replyto','returnpath','type','rawText','parts','bodyStyle','track_replies','reply_tags')
MAX_BYTES = 8*1024*1024
MAX_EMAILS = 200
MAX_UNITS = 20000

class TransferError(ValueError): pass

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()
def definition(email):return {key:copy.deepcopy(email[key]) for key in FIELDS if key in email}
def fingerprint(email,setup=None):return digest([definition(email),setup])
def normal(value):return ' '.join(html.unescape(value).split())
def get(root,path):
    for key in path:root=root[key]
    return root

def put(root,path,value):
    parent=get(root,path[:-1]);parent[path[-1]]=value

class TextSpans(HTMLParser):
    def __init__(self,source):
        super().__init__(convert_charrefs=False);self.source=source;self.lines=[0];self.stack=[];self.spans=[]
        self.lines.extend(match.end() for match in re.finditer('\n',source));self.feed(source)
    def handle_starttag(self,tag,attrs):
        hidden=tag in ('head','script','style','noscript','iframe','object') or bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',dict(attrs).get('style',''),re.I))
        if tag not in ('br','hr','img','input','meta','link','source','wbr'):
            if len(self.stack)>=256:raise TransferError('The HTML is nested too deeply.')
            self.stack.append((tag,hidden or any(pair[1] for pair in self.stack)))
    def handle_endtag(self,tag):
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0]==tag:self.stack=self.stack[:index];break
    def add(self,value):
        if any(pair[1] for pair in self.stack):return
        line,col=self.getpos();start=self.lines[line-1]+col;end=start+len(value)
        if self.spans and self.spans[-1]['end']==start:self.spans[-1]['end']=end
        else:
            if len(self.spans)>=MAX_UNITS:raise TransferError('Too many HTML text blocks.')
            self.spans.append({'start':start,'end':end})
    def handle_data(self,value):self.add(value)
    def handle_entityref(self,name):self.add('&'+name+(';' if self.source[self.lines[self.getpos()[0]-1]+self.getpos()[1]+len(name)+1:self.lines[self.getpos()[0]-1]+self.getpos()[1]+len(name)+2]==';' else ''))
    def handle_charref(self,name):self.add('&#'+name+(';' if self.source[self.lines[self.getpos()[0]-1]+self.getpos()[1]+len(name)+2:self.lines[self.getpos()[0]-1]+self.getpos()[1]+len(name)+3]==';' else ''))
    def units(self):
        return [dict(span,value=normal(self.source[span['start']:span['end']])) for span in self.spans if normal(self.source[span['start']:span['end']])]


def walk(value,path=(),depth=0):
    if depth>64:raise TransferError('The design is nested too deeply.')
    yield path,value
    if isinstance(value,dict):
        for key in sorted(value):yield from walk(value[key],path+(key,),depth+1)
    elif isinstance(value,list):
        for index,item in enumerate(value):yield from walk(item,path+(index,),depth+1)


def body_units(email):
    kind=email.get('type')
    if kind=='beefree':
        try:bee=json.loads(email['rawText']);source=bee['html'];design=bee['json']
        except (ValueError,KeyError,TypeError):raise TransferError('The BeeFree email is missing its HTML or design JSON.')
        if not isinstance(source,str) or not isinstance(design,dict):raise TransferError('Invalid BeeFree design.')
        candidates=defaultdict(list)
        for path,value in walk(design):
            if not isinstance(value,str) or not path or path[-1] not in ('html','text','label','title'):continue
            if '<' in value:
                for span in TextSpans(value).units():candidates[span['value']].append({'path':('json',)+path,'span':span})
            elif normal(value):candidates[normal(value)].append({'path':('json',)+path,'plain':True})
        rendered=defaultdict(list)
        for span in TextSpans(source).units():rendered[span['value']].append(span)
        result=[]
        for value,spans in rendered.items():
            matches=candidates[value]
            result.append({'kind':'bee','value':value,'spans':spans,'matches':matches,'editable':len(matches)==1})
        return result
    if kind in ('raw','wysiwyg') or (kind is None and not isinstance(email.get('parts'),list)):
        return [dict(span,kind='html',path=('rawText',)) for span in TextSpans(email.get('rawText') or '').units()]
    result=[]
    for path,value in walk(email.get('parts') or [],('parts',)):
        if not isinstance(value,dict):continue
        rendered=[]
        for length in range(2,len(path)+1):
            ancestor=get(email,path[:length])
            if isinstance(ancestor,dict) and isinstance(ancestor.get('html'),str):rendered.append(path[:length]+('html',))
        content=value.get('content')
        if isinstance(content,dict) and isinstance(content.get('blocks'),list):
            for index,block in enumerate(content['blocks']):
                if not isinstance(block,dict) or not isinstance(block.get('text'),str):raise TransferError('Invalid legacy text block.')
                result.append({'kind':'draft','path':path+('content','blocks',index),'value':block['text'],'rendered':rendered})
        if isinstance(value.get('customHtml'),str):
            result.extend(dict(span,kind='html',path=path+('customHtml',),rendered=rendered) for span in TextSpans(value['customHtml']).units())
        if value.get('type')=='Button' and isinstance(value.get('text'),str):
            if '<' in value['text']:result.extend(dict(span,kind='html',path=path+('text',),rendered=rendered) for span in TextSpans(value['text']).units())
            else:result.append({'kind':'plain','path':path+('text',),'value':value['text'],'rendered':rendered})
    return result


def validate_definition(email,setup):
    if not isinstance(email,dict) or set(email)-set(FIELDS):raise TransferError('Unexpected email settings.')
    for key in ('name','subject','preheader','fromname','fromemail','replyto','returnpath','type','rawText'):
        if key in email and not isinstance(email[key],str):raise TransferError('Invalid email field: '+key)
    if not email.get('name','').strip() or not email.get('subject','').strip():raise TransferError('Email names and subjects are required.')
    if email.get('type','') not in ('','raw','wysiwyg','beefree'):raise TransferError('Unsupported email editor.')
    if 'parts' in email and not isinstance(email['parts'],list):raise TransferError('Invalid legacy design.')
    if 'bodyStyle' in email and not isinstance(email['bodyStyle'],dict):raise TransferError('Invalid body style.')
    if 'track_replies' in email and type(email['track_replies']) is not bool:raise TransferError('Invalid reply setting.')
    if 'reply_tags' in email and (not isinstance(email['reply_tags'],list) or len(email['reply_tags'])>100 or not all(isinstance(x,str) and 1<=len(x)<=256 for x in email['reply_tags'])):raise TransferError('Invalid reply tags.')
    if setup is not None:
        if not isinstance(setup,dict) or set(setup)!={'variants','maximum_sends','hours','metric'}:raise TransferError('Invalid subject test setup.')
        if type(setup['maximum_sends']) is not int or not 1<=setup['maximum_sends']<=10000000 or type(setup['hours']) not in (int,float) or not 1<=setup['hours']<=8760 or setup['metric'] not in ('or','ctr'):raise TransferError('Invalid subject test limits.')
        vv=setup['variants']
        if not isinstance(vv,list) or not 2<=len(vv)<=10 or not all(isinstance(v,dict) and set(v)=={'subject','weight'} and isinstance(v['subject'],str) and v['subject'].strip() and type(v['weight']) is int and 0<=v['weight']<=100 and len(v['subject'])<=1024 and not any(c in v['subject'] for c in '\r\n') for v in vv):raise TransferError('Invalid subject variants.')
        if not any(v['weight'] for v in vv) or len({v['subject'] for v in vv})!=len(vv):raise TransferError('Subject variants need distinct text and a positive weight.')
    # Bound nested JSON before walking it or editing a design.
    for path,value in walk(email):
        if isinstance(value,str) and len(value.encode())>MAX_BYTES//2:raise TransferError('A design field is too large.')


def units(item):
    result=[{'id':'subject','value':item['email'].get('subject',''),'label':'Subject'},
            {'id':'preheader','value':item['email'].get('preheader',''),'label':'Preheader'}]
    for index,variant in enumerate((item.get('setup') or {}).get('variants',[])):
        result.append({'id':'variant'+str(index),'value':variant['subject'],'label':'Subject variant '+str(index+1)})
    result.extend(dict(unit,id='body'+str(index),label='Body text '+str(index+1)) for index,unit in enumerate(body_units(item['email'])))
    if len(result)>MAX_UNITS:raise TransferError('Too many text blocks in an email.')
    return result


def fenced(value,language='text'):
    runs=re.findall(r'`+',value);fence='`'*max([6]+[len(run)+1 for run in runs])
    return fence+language+'\n'+value+'\n'+fence


def export_document(scope,automation_id,name,emails):
    if not emails:raise TransferError('This automation has no emails to export.')
    if len(emails)>MAX_EMAILS:raise TransferError('Export at most 200 emails at once.')
    payload={'format':1,'source_scope':scope,'automation_id':automation_id,'emails':emails}
    if len(json.dumps(payload,ensure_ascii=False).encode())>MAX_BYTES//2:raise TransferError('The preserved designs exceed the editable export limit.')
    if sum(len(units(item)) for item in emails)>MAX_UNITS:raise TransferError('Too many editable text blocks.')
    lines=[MAGIC,'# Editable email text: '+name.replace('\n',' ').replace('\r',' ').replace('<','&lt;'),'','Edit the text inside the text fences. Keep identifiers, fences and preserved design data intact. Imports save drafts; the workflow stays unchanged.','']
    for index,item in enumerate(emails):
        validate_definition(item['email'],item['setup'])
        lines+=['## Email '+str(index+1)+': '+item['email']['name'].replace('\n',' ').replace('\r',' ').replace('<','&lt;'),'']
        for unit in units(item):
            lines+=['### '+unit['label']+(' — read-only: design mapping is ambiguous' if unit.get('editable') is False else ''),
                '<!-- edcom-text:e'+str(index)+'.'+unit['id']+' -->',fenced(unit['value']),'']
    lines+=['## Preserved design data — do not edit',PAYLOAD,fenced(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')),'json'),'']
    result='\n'.join(lines)
    if len(result.encode())>MAX_BYTES:raise TransferError('The editable export exceeds the 8 MB limit.')
    return result


def parse_document(source):
    if not isinstance(source,str) or len(source.encode())>MAX_BYTES:raise TransferError('Choose an editable Markdown file of at most 8 MB.')
    lines=source.lstrip('\ufeff').replace('\r\n','\n').split('\n')
    if not lines or lines[0]!=MAGIC:raise TransferError('This is not an editable email export. Use Export editable text to create a version 1 file.')
    values={};payload=None;index=1
    while index<len(lines):
        match=re.fullmatch(r'<!-- edcom-text:(e[0-9]+\.(?:subject|preheader|variant[0-9]+|body[0-9]+)) -->',lines[index])
        preserved=lines[index]==PAYLOAD
        if not match and not preserved:
            if '<!-- edcom-text:' in lines[index] or '<!-- edcom-preserved-design:' in lines[index]:raise TransferError('Invalid text/design identifier.')
            index+=1;continue
        marker=match[1] if match else None
        index+=1
        if index>=len(lines) or not re.fullmatch(r'`{6,}(?:text|json)',lines[index]):raise TransferError('A text/design fence is missing or invalid.')
        fence=lines[index].rstrip('abcdefghijklmnopqrstuvwxyz');index+=1;start=index
        while index<len(lines) and lines[index]!=fence:index+=1
        if index>=len(lines):raise TransferError('A text/design fence is not closed.')
        value='\n'.join(lines[start:index]);index+=1
        if preserved:
            if payload is not None:raise TransferError('Duplicate preserved design section.')
            try:payload=json.loads(value)
            except (ValueError,RecursionError):raise TransferError('Invalid preserved design JSON.')
        else:
            if marker in values:raise TransferError('Duplicate text block identifier.')
            values[marker]=value
            if len(values)>MAX_UNITS:raise TransferError('Too many editable text blocks.')
    if not isinstance(payload,dict) or set(payload)!= {'format','source_scope','automation_id','emails'} or payload['format']!=1 or not isinstance(payload['emails'],list) or not 1<=len(payload['emails'])<=MAX_EMAILS:
        raise TransferError('Missing or unsupported preserved design data.')
    if not all(isinstance(payload[key],str) and 1<=len(payload[key])<=256 for key in ('source_scope','automation_id')):raise TransferError('Invalid source identity.')
    seen=set();selected=[];known=set()
    for index,item in enumerate(payload['emails']):
        if not isinstance(item,dict) or set(item)!= {'id','email','setup','fingerprint'} or not isinstance(item['id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',item['id']) or item['id'] in seen or not isinstance(item['email'],dict):raise TransferError('Invalid or duplicate email identity.')
        validate_definition(item['email'],item['setup'])
        if set(item['email'])-set(FIELDS):raise TransferError('Unexpected email settings in preserved data.')
        if fingerprint(item['email'],item['setup'])!=item['fingerprint']:raise TransferError('Preserved design data changed. Edit the text sections instead.')
        seen.add(item['id']);specs=units(item);keys={'e'+str(index)+'.'+unit['id'] for unit in specs};known.update(keys)
        present=keys & values.keys()
        if not present:continue
        if present!=keys:raise TransferError('An email is missing text blocks. Clear a block to remove text; keep its identifier and fences.')
        result,setup,variant_changed=apply_edits(item,{unit['id']:values['e'+str(index)+'.'+unit['id']] for unit in specs},specs)
        selected.append({'source':item,'email':result,'setup':setup,'variant_changed':variant_changed})
    if values.keys()-known:raise TransferError('Unknown text block identifiers.')
    if not selected:raise TransferError('No complete email sections were found.')
    return payload,selected


def replace_html(source,edits):
    for span,value in sorted(edits,key=lambda pair:pair[0]['start'],reverse=True):
        original=source[span['start']:span['end']]
        spaces=r'(?:\s|&nbsp;|&#160;|&#x[aA]0;)'
        prefix=re.match('^'+spaces+'*',original)[0];suffix=re.search(spaces+'*$',original)[0]
        encoded=html.escape(value,quote=False).replace('\n','<br>')
        source=source[:span['start']]+prefix+encoded+suffix+source[span['end']:]
    return source


def replace_draft(block,value):
    if not block.get('inlineStyleRanges') and not block.get('entityRanges'):
        block['text']=value;return
    # Draft.js raw ranges use Unicode character counts, not JS UTF-16 offsets.
    old=list(block['text']);new=list(value)
    if len(old)>10000 or len(new)>10000:raise TransferError('Edit this large formatted block in the original editor.')
    operations=difflib.SequenceMatcher(None,old,new,autojunk=True).get_opcodes()
    def boundary(position,end=False):
        for tag,i,j,k,l in operations:
            if i<=position<=j:
                if tag=='equal':return k+position-i
                if position==i:return l if tag=='insert' and end else k
                if position==j:return l
                if tag=='delete':return k
                raise TransferError('An edit crosses an inline-format or link boundary. Make smaller text edits in that block.')
        return len(new)
    for field in ('inlineStyleRanges','entityRanges'):
        adjusted=[]
        for entry in block.get(field,[]):
            start=boundary(entry['offset']);end=boundary(entry['offset']+entry['length'],True)
            if end>start:adjusted.append(dict(entry,offset=start,length=end-start))
        if field in block:block[field]=adjusted
    block['text']=value


def synchronize_rendered(source,old,new):
    # Legacy sends use compiled HTML, while its editor uses Draft.js/custom data.
    # Patch both only when the original text is unique; ambiguous repeats fail closed.
    spans=TextSpans(source).spans
    pieces=[html.unescape(source[span['start']:span['end']]) for span in spans]
    joined=''.join(pieces)
    if not old or joined.count(old)!=1:raise TransferError('Legacy text cannot be matched uniquely to its rendered design. Edit that block in the original editor.')
    start=joined.index(old);end=start+len(old);changed=joined[:start]+new+joined[end:]
    if len(old)>10000 or len(new)>10000:raise TransferError('Edit this large legacy block in the original editor.')
    operations=difflib.SequenceMatcher(None,old,new,autojunk=True).get_opcodes()
    def mapped(position):
        if position<=start:return position
        if position>=end:return position+len(new)-len(old)
        local=position-start
        for tag,i,j,k,l in operations:
            if i<=local<=j:
                if tag=='equal':return start+k+local-i
                if local==i:return start+k
                if local==j:return start+l
                if tag=='delete':return start+k
                raise TransferError('An edit crosses a rendered inline-format boundary. Make smaller text edits in that block.')
        return start+len(new)
    patches=[];position=0
    for span,piece in zip(spans,pieces):
        stop=position+len(piece)
        if stop>start and position<end:
            replacement=changed[mapped(position):mapped(stop)]
            patches.append((span,replacement))
        position=stop
    # Spans already include their whitespace, so replace without adding it twice.
    for span,value in reversed(patches):source=source[:span['start']]+html.escape(value,quote=False).replace('\n','<br>')+source[span['end']:]
    return source


def apply_edits(item,values,specs=None):
    email=copy.deepcopy(item['email']);setup=copy.deepcopy(item['setup']);specs=specs or units(item)
    patches=defaultdict(list);bee=None;bee_patches=defaultdict(list);variant_changed=False
    for unit in specs:
        value=values[unit['id']]
        if value==unit['value']:continue
        if len(value.encode())>LIMIT_TEXT:raise TransferError('A text block exceeds 256 KB.')
        uid=unit['id']
        for path in unit.get('rendered',[]):put(email,path,synchronize_rendered(get(email,path),unit['value'],value))
        if uid in ('subject','preheader'):
            if '\n' in value or '\r' in value:raise TransferError('Subjects and preheaders must be single lines.')
            email[uid]=value
        elif uid.startswith('variant'):
            if '\n' in value or '\r' in value:raise TransferError('Subject variants must be single lines.')
            setup['variants'][int(uid[7:])]['subject']=value;variant_changed=True
        elif unit['kind']=='html':patches[unit['path']].append((unit,value))
        elif unit['kind']=='plain':put(email,unit['path'],value)
        elif unit['kind']=='draft':replace_draft(get(email,unit['path']),value)
        elif unit['kind']=='bee':
            if not unit['editable']:raise TransferError('This BeeFree text cannot be matched uniquely to its design. Edit that block in the original editor.')
            if bee is None:bee=json.loads(email['rawText'])
            bee_patches[('html',)].extend((span,value) for span in unit['spans'])
            match=unit['matches'][0]
            if match.get('plain'):put(bee,match['path'],value)
            else:bee_patches[match['path']].append((match['span'],value))
    for path,edits in patches.items():put(email,path,replace_html(get(email,path),edits))
    if bee is not None:
        for path,edits in bee_patches.items():put(bee,path,replace_html(get(bee,path),edits))
        email['rawText']=json.dumps(bee,ensure_ascii=False,separators=(',',':'))
    return email,setup,variant_changed

LIMIT_TEXT=256*1024
