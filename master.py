"""Build a bounded Maroll knowledge snapshot from public GitHub issue data."""
import json, statistics, os, urllib.request, pathlib, collections

TITLE = "Maroll combat snapshot v1"
TYPES = {*range(1,17), *range(48,53)}

def valid(row):
    if not isinstance(row,list) or len(row)!=8 or not all(type(v) is int for v in row):
        return False
    t,h,m,k,d,damage,seconds,n=row
    return (t in TYPES and 0<=h<=200 and 1<=m<=100000 and 0<=d<=k+d<=100000
            and 0<=damage<=100000 and 0<=seconds<=6000 and 0<=n<=25
            and (k+d>=1) and n<=k and bool(n)==bool(seconds))

def proposal(item):
    if not isinstance(item,list) or len(item)!=2:return False
    t,c=item
    if type(t)!=int or t not in TYPES or type(c)!=list or not 4<=len(c)<=64 or len(c)%4:return False
    if any(type(v)!=int or abs(v)>200 for v in c):return False
    return all(1<=c[i]<=6 and 1<=c[i+1]<=18+i//4 and 1<=c[i+2]<=18+i//4 for i in range(0,len(c),4))

def aggregate(issues):
    proposals=collections.Counter()
    groups=collections.defaultdict(list)
    users=set()
    for issue in issues:
        if issue.get('title')!=TITLE or 'pull_request' in issue or issue.get('locked'): continue
        user=issue['user']['id']
        if user in users: continue
        try:
            obj=json.loads(issue['body'])
            hints=[]
            if type(obj)==dict:
                hints=obj.get('tactics',[])
                obj=obj.get('records')
                if type(hints)!=list or len(hints)>12 or not all(map(proposal,hints)):hints=[]
            if not isinstance(obj,list) or not 1<=len(obj)<=1200: continue
            if not all(map(valid,obj)) or len({tuple(r[:3]) for r in obj})!=len(obj): continue
        except (TypeError,ValueError,RecursionError): continue
        users.add(user)
        proposals.update({(t,tuple(p)) for t,p in hints})
        for row in obj: groups[tuple(row[:3])].append(row[3:])
    rows=[]
    for key,g in sorted(groups.items()):
        # One vote per account, never weight by self-reported sample count.
        med=lambda a:round(statistics.median(a)) if a else 0
        rows.append([*key,len(g),sum(min(500,k) for k,*_ in g),
                     sum(min(500,d) for _,d,*_ in g),med([r[2] for r in g if r[2]]),
                     med([r[3] for r in g if r[4]>=2])])
    result=dict(version=1,server='maroll',contributors=len(users),rows=rows)
    if proposals:
        result['tactics']=[[t,list(c)] for t in sorted(TYPES)
             for _,c in sorted(((n,c) for (typ,c),n in proposals.items() if typ==t),reverse=True)[:3]]
    return result

def issues():
    for page in range(1,101):
        url=f"https://api.github.com/repos/SolariResearch/homunculus-hive/issues?state=open&sort=updated&direction=desc&per_page=100&page={page}"
        req=urllib.request.Request(url,headers={'Authorization':'Bearer '+os.environ['GH_TOKEN']})
        with urllib.request.urlopen(req,timeout=25) as r: batch=json.load(r)
        yield from batch
        if len(batch)<100: return
    raise RuntimeError('Review pagination capacity')

if __name__=='__main__':
    result=json.dumps(aggregate(issues()),separators=(',',':'))
    if len(result)>4000000: raise ValueError('Snapshot too large')
    pathlib.Path('maroll.json').write_text(result+'\n',encoding='ascii')
