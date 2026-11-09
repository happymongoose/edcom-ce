"""Build a private PNG review atlas from already-redacted route captures."""
import argparse,html,json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

ap=argparse.ArgumentParser();ap.add_argument('root',type=Path);args=ap.parse_args();root=args.root
report=json.loads((root/'report.json').read_text());parts=[];gallery=[]
try:font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',17)
except OSError:font=ImageFont.load_default()
captures=[]
for item in report['screens']:
 captures.append(item)
 for png in item.get('supplementary_pngs',[]):captures.append({**item,'png':png,'route':item['route']+' (preview viewport)'})
for item in captures:
 path=root/item['png']
 if not path.is_file():continue
 with Image.open(path) as source:
  image=source.convert('RGB');left=240 if item['width']==1440 and item['role']!='public' else 0
  # Desktop navigation is shared and reviewed separately; retain full originals.
  image=image.crop((left,0,image.width,image.height))
  for n,top in enumerate(range(0,image.height,1050)):
   parts.append((item['route']+' | '+str(item['width'])+' | band '+str(n+1),left,item['png'],top))
 gallery.append('<section><h2>'+html.escape(item['route'])+' · '+str(item['width'])+'</h2><a href="'+item['png']+'"><img loading="lazy" src="'+item['png']+'"></a></section>')
sheets=[]
for start in range(0,len(parts),4):
 canvas=Image.new('RGB',(1960,1880),'#d5dae2');draw=ImageDraw.Draw(canvas);manifest=[]
 for j,(title,left,png,top) in enumerate(parts[start:start+4]):
  with Image.open(root/png) as source:
   band=source.crop((left,top,source.width,min(top+1100,source.height))).convert('RGB');band.thumbnail((960,880))
  x=20+(j%2)*980;y=20+(j//2)*930
  draw.text((x,y),title,fill='#111111',font=font);canvas.paste(band,(x,y+34));manifest.append({'png':png,'top':top,'title':title})
 name='sheet-'+str(start//4+1).zfill(3)+'.jpg';canvas.save(root/name,quality=92);sheets.append({'file':name,'parts':manifest})
(root/'atlas.json').write_text(json.dumps(sheets,indent=2))
(root/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>EDCOM private visual review</title><style>body{font:16px system-ui;background:#eef1f5;margin:24px}section{margin:24px 0;background:white;padding:16px}img{max-width:100%;height:auto}h2{font-size:18px}</style><h1>Route captures — inspect full images</h1>'+''.join(gallery))
print(json.dumps({'screens':len(gallery),'bands':len(parts),'sheets':len(sheets)}))
