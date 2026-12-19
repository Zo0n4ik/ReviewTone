from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import sys,shutil,re
root=Path(sys.argv[1])
lib=Path(sys.executable).parent/'Lib/site-packages'
with ZipFile('application.zip','w',ZIP_DEFLATED) as z:
 for name in ['flask','werkzeug','blinker','itsdangerous','jinja2','markupsafe','click','openpyxl','defusedxml','et_xmlfile']:
  for d in [lib/name,*lib.glob(name+'-*.dist-info')]:
   for p in d.rglob('*'):
    if p.is_file() and (p.suffix=='.py' or p.name=='METADATA' or 'license' in p.name.lower() or 'licence' in p.name.lower()):
     z.write(p,p.relative_to(lib))
 for folder in ['app','data/demo','ml/reports/agro']:
  for p in (root/folder).rglob('*'):
   if not p.is_file() or p.suffix not in ['.py','.html','.csv','.xlsx','.json'] or p.name in ['split.json','evaluation.json']:continue
   if p.name=='sentiment.py':
    src=p.read_text('utf8')
    suffix=src[src.index('        aspects = analyze(text)'):src.index('        word =')]+src[src.index('        return dict('):]
    suffix=suffix.replace('proba.argmax()', 'proba.index(max(proba))')
    code="""import re, json
from js import classify
from .aspects import analyze

class Sentiment:
    def __init__(self,root):
        self.model=True
        self.report=json.loads((root/'ml/reports/agro/current.json').read_text(encoding='utf-8'))

    def predict(self,text,threshold=0.55):
        if not isinstance(text,str) or not 3<=len(text)<=3000 or not re.search('[а-яА-ЯёЁ]',text):
            raise ValueError('Нужен русский текст длиной 3–3000 символов.')
        labels=['negative','neutral','positive']
        proba=json.loads(classify(text))
        known=proba is not None
"""
    z.writestr(str(p.relative_to(root)).replace(chr(92),'/'),code+suffix)
   elif p.name=='settings.html':
    src=p.read_text('utf8').replace('{{ config.DATABASE }}','SQLite · в этом браузере').replace('Приложение слушает только 127.0.0.1. Инструкция восстановления — в README.', 'Очистка данных сайта удалит базу. Скачайте копию перед сменой устройства.')
    z.writestr('app/templates/settings.html',src)
   elif p.name=='base.html':
    src=p.read_text('utf8').replace('Локальное приложение','Браузерная версия').replace('Данные хранятся на этом компьютере','Данные хранятся в этом браузере').replace('<div class="workspace">{{ settings.name }}</div>','<div class="workspace">{{ settings.name }}<br><button type="button" id="switch-db"></button></div>').replace('</p></main>', ' · <a href="https://github.com/Zo0n4ik/ReviewTone/blob/main/MODEL_REPORT.md">Данные и лицензия</a></p></main>')
    z.writestr('app/templates/base.html',src)
   elif p.name=='ml-lab.html':
    z.writestr('app/templates/ml-lab.html',p.read_text('utf8').replace("badge(r.true)","badge(r.label)").replace("Ткань приятная, но размер не подошёл.","Кофе вкусный, но упаковка порвана."))
   else:z.write(p,p.relative_to(root))
for p in (root/'app/static').glob('*.css'):shutil.copy(p,p.name)
s=(root/'app/static/live.js').read_text('utf8')
s=s.replace('await fetch(url,options)','await localRequest(url,options)').replace('location.reload()','refresh()').replace('location.href=r.url','navigate(r.url)').replace("location.href=$('.close-detail').href","navigate($('.close-detail').href)").replace('location.search','currentPath()')
s=s.replace("document.addEventListener('keydown',e=>{if(e.key==='Escape')navigate($('.close-detail').href)})","document.onkeydown=e=>{if(e.key==='Escape')navigate($('.close-detail').href)}")
s=s.replace('new ResizeObserver(draw).observe(canvas.parentElement)','observeChart(draw,canvas.parentElement)')
Path('live.js').write_text("function bindPage(){\n"+s+"\n}",encoding='utf8')


