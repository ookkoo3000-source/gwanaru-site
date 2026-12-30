"""Scoped GEO v10 build extension. Only home, cost, Songpa pilot paths. stdlib only."""
import re, json, html, urllib.parse
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / 'data/v10_content'
MANIFEST = json.loads((CONTENT/'manifest.json').read_text(encoding='utf-8'))
PRICE = '학년과 수업 방식별 시간당 기준 단가 및 월 4주 기준 예상 수업료는 가격표와 계산기에서 확인할 수 있습니다. 실제 적용 조건은 상담에서 확인합니다.'
OLD_PRICE = '수업료는 선생님과 학년·과목·수업 시간에 따라 달라집니다. 상담을 통해 희망 조건을 확인한 뒤 안내해 드립니다.'
OLD_FORM_PRICE = '수업료는 상담을 통해 안내해 드립니다.'
OLD_CONDITION = '수업료와 무료 체험 적용 조건은 상담 후 안내합니다.'

def read(p): return Path(p).read_text(encoding='utf-8')
def get(name): return json.loads(read(CONTENT/(name+'.json')))
def enc(path): return urllib.parse.quote(path, safe='/-_.#')
def patch_price(s):
    return s.replace(OLD_PRICE,PRICE).replace(OLD_FORM_PRICE,'예상 수업료는 수업료 안내에서, 실제 적용 조건은 상담에서 확인하실 수 있습니다.').replace(OLD_CONDITION,'가격표와 계산기에서 예상 수업료를 확인하고 무료 체험과 실제 수업 조건은 상담에서 안내합니다.').replace('수업료를 정하는 조건은 수업료 상담 안내 페이지에 정리해 두었습니다.','').replace('수업료를 정하는 조건은 수업료 상담 안내 페이지에 있습니다.','')

def tuition_block(grade,title):
    cfg=json.loads(read(ROOT/'data/tuition.json'))
    assert len(cfg['grades'])==4 and len(cfg['modes'])==3 and cfg['weeks']==4
    assert cfg['frequency']==[1,2,3,4,5] and cfg['duration']==[1,1.5,2,2.5,3], 'Price option UI needs review'
    e=html.escape; won=lambda n:f'{int(n):,}원'; g=cfg['grades'][grade];r=g['rates'][1]
    assert all(len(x['rates'])==3 and all(isinstance(v,int) and v>0 for v in x['rates']) for x in cfg['grades'])
    t=read(CONTENT/'tuition-template.html')
    t=re.sub(r'data-grade="\d+"',f'data-grade="{grade}"',t,count=1)
    t=re.sub(r'<h2>.*?</h2>',lambda m:f'<h2>{e(title)}</h2>',t,count=1,flags=re.S)
    def opt(m):
        i=int(m.group(2));return f'<input'+(' checked=""' if i==grade else '')+f' data-key="grade" name="t-grade" type="radio" value="{i}"/><span>{e(cfg["grades"][i]["label"])}</span>'
    t=re.sub(r'<input( checked="")? data-key="grade" name="t-grade" type="radio" value="(\d+)"/><span>.*?</span>',opt,t)
    t=re.sub(r'(<input[^>]+data-key="mode"[^>]+value="(\d+)"[^>]*>)(<span>).*?(</span>)',lambda m:m[1]+m[3]+e(cfg['modes'][int(m[2])])+m[4],t)
    vals={'total':won(r*12),'selection':f'{g["label"]} · {cfg["modes"][1]} · 주 2회 · 1.5시간','rate':won(r),'count':'8회','hours':'12시간','formula':f'{won(r)} × 2회 × 1.5시간 × 4주'}
    for k,v in vals.items():t=re.sub(r'(data-value="'+k+r'">).*?(</[^>]+>)',lambda m:m[1]+e(v)+m[2],t,count=1,flags=re.S)
    rows=''.join('<tr><th scope="row">'+e(x['label'])+'</th>'+''.join(f'<td><strong>{won(v)}</strong><small>월 {won(v*12)}</small></td>' for v in x['rates'])+'</tr>' for x in cfg['grades'])
    t=re.sub(r'<thead>.*?</thead>','<thead><tr><th scope="col">학년</th>'+''.join(f'<th scope="col">{e(x)}</th>' for x in cfg['modes'])+'</tr></thead>',t,flags=re.S)
    t=re.sub(r'<tbody>.*?</tbody>',lambda m:'<tbody>'+rows+'</tbody>',t,flags=re.S)
    t=re.sub(r'(<script class="tuition-data" type="application/json">).*?(</script>)',lambda m:m[1]+json.dumps(cfg,ensure_ascii=False).replace('<','\\u003c')+m[2],t,flags=re.S)
    t=t.replace('이 조건으로 상담하기 →','수업 상담하기 →')
    return t

def with_price(body):
    pattern=r'<section\b[^>]*data-release-price="1"[^>]*>.*?</section>'
    m=re.search(pattern,body,re.S);assert m, 'Missing common price component'
    old=m[0];grade=int(re.search(r'data-grade="(\d+)"',old)[1]);title=html.unescape(re.search(r'<h2>(.*?)</h2>',old,re.S)[1]);return body[:m.start()]+tuition_block(grade,title)+body[m.end():]

def section(s, ident):
    m=re.search(r'<section\b[^>]*\bid="'+ident+r'"[^>]*>.*?</section>',s,re.S);assert m,('Missing legacy section',ident);return m[0]

def add_assets(s,home=False):
    css='/css/v10-home.css' if home else '/css/v10-region.css'
    scripts='<script src="/js/v10-tuition.js" defer></script>' + ('<script src="/js/v10-home.js" defer></script>' if home else '')
    import hashlib
    ver=hashlib.md5((ROOT/'css'/'site.css').read_bytes()).hexdigest()[:8]
    s=re.sub(r'href="((?:\.\./)*|/)?css/site\.css(?:\?v=[0-9a-f]+)?"',lambda m:'href="'+(m[1] or '')+'css/site.css?v='+ver+'"',s)
    return s.replace('</head>',f'<link rel="stylesheet" href="{css}">\n</head>',1).replace('</body>',scripts+'\n</body>',1)

def main_replace(s,body):
    assert s.count('<main id="main">')==1 and s.count('</main>')==1
    return re.sub(r'(<main id="main">).*?(</main>)',lambda m:m[1]+body+m[2],s,count=1,flags=re.S)

def regional_links(name):
    entries=[]
    for f,url in MANIFEST.items():
        if name=='songpa.html' and f in ('jamsil.html','sincheon.html') or name=='jamsil.html' and f.startswith('jamsil-') or name=='sincheon.html' and f.startswith('sincheon-'):
            label=get(f)['title'];entries.append(f'<li><a href="{enc(url)}">{html.escape(label)}</a></li>')
    return '<h2>지역·학년·과목별 상세 수업 안내</h2><ul class="schools">'+''.join(entries)+'</ul>'

def apply(api):
    prior=json.loads(read(ROOT/'.lastmod.json')) if (ROOT/'.lastmod.json').exists() else {}
    pages=api['pages'];read_old=api['read'];write=api['write'];head=api['head'];foot=api['foot'];lastmod=api['lastmod_for'];site=api['D'].SITE_URL
    for name,url in MANIFEST.items():
        path=url.lstrip('/');target=path+'index.html';d=get(name)
        if name=='cost.html':
            from data.cost_guide import patch as cost_patch
            d=cost_patch(d,json.loads(read(ROOT/'data/tuition.json')))
        body=with_price(d['body']);existing=(ROOT/target).exists();old=read_old(target) if existing else None
        if name=='home.html':
            assert old
            # Keep real form and exact existing FAQ, blog and original header/footer/analytics.
            extra=section(old,'blog')+section(old,'faq')+section(old,'apply')
            body=body+patch_price(extra)
            s=add_assets(main_replace(patch_price(old),body),True)
        elif name in ('songpa.html','jamsil.html','sincheon.html'):
            # Preserve original GEO bodies/FAQ/school lists/anchors, augment only with new routes and fee calculator.
            assert old and '<article class="page__main">' in old
            block=re.search(r'<section class="tuition"[^>]*>.*?</section>',body,re.S)[0]
            link=regional_links(name)
            # scoped CSS wrapper, not original article replacement
            block='<div class="gn-v10-region">'+block+'</div>'
            s=patch_price(old).replace('<article class="page__main">','<article class="page__main">',1)
            assert '</article>' in s
            # New internal links near beginning (after original lead), pricing near bottom.
            match=re.search(r'(<article class="page__main">.*?<p class="lead">.*?</p>)',s,re.S)
            assert match,('Missing original lead',target)
            s=s[:match.end()]+link+s[match.end():]
            keep={'songpa.html':('송파구에서 과외를 찾을 때 먼저 확인할 것',),
                  'jamsil.html':('잠실동 중·고등학교와 실제 재학 학교 확인','내신 준비를 위한 자료와 학습 계획'),
                  'sincheon.html':('신천동 학생의 과외 상담 준비',)}[name]
            extra=''.join(x for x in re.findall(r'<section class="r-section[^>]*>.*?</section>',body,re.S) if any('<h2>'+k+'</h2>' in x for k in keep))
            if extra: block='<div class="gn-v10-region">'+extra+'</div>'+block
            s=s.replace('</article>',block+'</article>',1)
            # Existing anchor links retain their IDs but direct users to independent local pages where available.
            if name=='jamsil.html':
                for k,v in MANIFEST.items():
                    if re.match(r'jamsil-(middle|high)-(math|english|korean|science)\.html$',k):
                        slug=k.removeprefix('jamsil-').removesuffix('.html');s=s.replace(f'href="../../../{slug}/"',f'href="{enc(v)}"')
            body=re.search(r'<main id="main">(.*?)</main>',s,re.S)[1];s=add_assets(s)
        else:
            # New detail and price pages use the site's real production shell, never preview shell/noindex.
            if name!='cost.html': assert not existing or 'gn-v10-region' in old, ('New target already exists: review required',target)
            title=d['title']+' | 과외나루';desc=d['description'];depth=path.count('/')
            ld={'@context':'https://schema.org','@type':'WebPage','name':title,'description':desc,'url':site+enc(url),'inLanguage':'ko','publisher':{'@type':'Organization','name':'과외나루','url':site+'/'}}
            faq=api['faq_ld'](d['faq']) if d['faq'] else None
            s=head(title,desc,path,depth=depth,jsonld=[ld]+([faq] if faq else []))+body+foot(depth)
            s=add_assets(patch_price(s))
        assert 'noindex' not in s.lower() and '미리보기' not in s and '시범 시안' not in s and '검토용' not in s,(target,'preview residue')
        assert re.search(r'<link rel="canonical"[^>]+>',s),target
        write(target,s)
        if path in prior:api['LASTMOD'][path]=prior[path]
        else:api['LASTMOD'].pop(path,None)
        mod=lastmod(path,body);indices=[i for i,p in enumerate(pages) if p[0]==path]
        assert len(indices)<=1
        if indices:pages[indices[0]]=(path,mod,pages[indices[0]][2])
        else:pages.append((path,mod,'0.6'))
    print('V10: updated 5 existing pages + 11 new detail pages')
