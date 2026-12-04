import json,subprocess,time,re
def get(url):
    for _ in range(3):
        out=subprocess.run(['curl','-s','-m','20','-A','Mozilla/5.0','-e','https://www.bilibili.com/',url],capture_output=True,text=True).stdout
        try:return json.loads(out)
        except:time.sleep(1)
    return {}
RE=re.compile(r'(张老师|原告|被告|起诉|诉讼|名誉|诽谤|造谣|AI|ai|12w|12万|82|825|赔|法院|开庭|一审|二审|律师|证据)')
def walk(c,out):
    m=c['content']['message']
    if RE.search(m): out.append((c['like'],c['member']['uname'],m,c['ctime']))
    for s in (c.get('replies') or []): walk(s,out)
for bv in ['BV1QK4p6DECY','BV1yh4B6SELo','BV1RVEF6uECH']:
    d=get(f'https://api.bilibili.com/x/web-interface/view?bvid={bv}')
    if d.get('code')!=0: print('ERR',bv); continue
    aid=d['data']['aid']; title=d['data']['title']; out=[]
    for pn in range(1,26):
        r=get(f'https://api.bilibili.com/x/v2/reply?type=1&oid={aid}&sort=2&ps=20&pn={pn}')
        reps=(r.get('data') or {}).get('replies') or []
        if not reps: break
        for c in reps: walk(c,out)
        time.sleep(0.25)
    print('='*25,bv,title,'抓取相关',len(out))
    with open(f'bili-deep-{bv}.txt','w') as f:
        for like,user,m,t in sorted(out,key=lambda x:-x[0]):
            f.write(f'[{like}] {user}: {m}\n')
    for like,user,m,t in sorted(out,key=lambda x:-x[0])[:25]:
        print(f'[{like}] {user}: {m[:180]}')
