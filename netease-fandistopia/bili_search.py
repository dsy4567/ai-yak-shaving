import json,subprocess,re,urllib.parse,sys
def get(url):
    out=subprocess.run(['curl','-s','-m','20','-A','Mozilla/5.0','-e','https://www.bilibili.com/',url],capture_output=True,text=True).stdout
    try:return json.loads(out)
    except:return {}
for kw in ['litterzy 12w','李特基 赔款','litterzy 诉讼','litterzy 赔偿 原因','82w5 赔款']:
    d=get('https://api.bilibili.com/x/web-interface/search/type?search_type=video&keyword='+urllib.parse.quote(kw)+'&page=1')
    print('='*20,kw,d.get('code'))
    for v in ((d.get('data') or {}).get('result') or [])[:12]:
        t=re.sub('<[^>]+>','',v['title'])
        print(v['bvid'],v['author'],'|',t,'|',re.sub('<[^>]+>','',v.get('description',''))[:90])
