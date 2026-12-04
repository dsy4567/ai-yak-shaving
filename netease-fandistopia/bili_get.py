import json,subprocess,sys,re
def get(url):
    out=subprocess.run(['curl','-s','-m','20','-A','Mozilla/5.0','-e','https://www.bilibili.com/',url],capture_output=True,text=True).stdout
    try:return json.loads(out)
    except Exception as e:return {'code':'parse','raw':out[:300]}
for bv in ['BV1ns4a68Eqn','BV13W41127Qz','BV1csWo6dEmA','BV1EjWq68EjB']:
    d=get(f'https://api.bilibili.com/x/web-interface/view?bvid={bv}')
    if d.get('code')!=0: print('ERR',bv,d.get('code'),d.get('message')); continue
    x=d['data']
    print('='*20,bv,x['title'])
    print('UP',x['owner']['name'],'pub',x['pubdate'],'view',x['stat']['view'],'reply',x['stat']['reply'])
    print('DESC:',x.get('desc'))
    aid=x['aid']
    r=get(f'https://api.bilibili.com/x/v2/reply?type=1&oid={aid}&sort=2&ps=20&pn=1')
    def show(c,ind=''):
        print(ind+f"[{c['like']}] {c['member']['uname']}: {c['content']['message']}")
        for s in (c.get('replies') or []): show(s,ind+'   └')
    for c in ((r.get('data') or {}).get('replies') or []): show(c)
