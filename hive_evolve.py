"""Local combat evolution. Only the external gate can promote a circuit."""
import json,random,re,secrets,time,threading
from pathlib import Path
from hive_learn import atomic
import hive_verify as gate

TYPES={*range(1,17),*range(48,53)}
LOCK=threading.Lock()
def valid(c):
    if type(c)!=list or not 4<=len(c)<=64 or len(c)%4 or any(type(v)!=int or abs(v)>200 for v in c):
        return False
    return all(1<=c[i]<=6 and 1<=c[i+1]<=18+i//4 and 1<=c[i+2]<=18+i//4 for i in range(0,len(c),4))

def mutate(c,rng,operator):
    # A node may use a sensory input or any earlier node. Mutations can
    # change wiring as well as weights, or splice in a new interaction.
    out=c.copy()
    if not c or operator==0 and len(c)<64:
        top=18+len(c)//4
        return out+[rng.randint(1,6),rng.randint(2,top),rng.randint(1,top),rng.choice([-150,-80,80,150])]
    i=4*rng.randrange(len(c)//4)
    if operator==1 and len(c)>4:
        # Truncate a suffix to keep references acyclic.
        return out[:max(4,i)]
    if operator==2:
        out[i+rng.choice([1,2])]=rng.randint(1,18+i//4)
    elif operator==3: out[i]=rng.randint(1,6)
    else: out[i+3]=max(-200,min(200,out[i+3]+rng.choice([-90,-40,40,90])))
    return out

def load(path):
    if path.exists(): return json.loads(path.read_text('ascii'))
    return dict(active=[],round=0,history=[],weights=[2,1,1,1,2],frontier=[],paused=False,
                message='Ready for a simulation',last=0,lastkills=0,revision=0)

def paths(user,status):
    if not re.fullmatch(r'FocusStatus_\d+_(\d+)\.txt',status): raise ValueError('Missing companion')
    suffix=status.split('_',1)[1]
    return user/('FocusEvolution_'+suffix[:-4]+'.json'),user/('FocusTactics_'+suffix)

def counters(user,status):
    file=user/status.replace('FocusStatus_', 'FocusMind_')
    if not file.exists(): return None
    values=dict(line.split('=',1) for line in file.read_text(errors='ignore').splitlines() if '=' in line)
    if not all(values.get(k,'').isdigit() for k in ('kills','deaths')):return None
    return int(values['kills']),int(values['deaths'])

def save(state,meta,output):
    # Make an interrupted deployment recoverable on the next poll.
    atomic(meta,json.dumps(state,separators=(',',':')))
    deployed=' '.join(map(str,state['active']))+'\n'
    if not output.exists() or output.read_text('ascii')!=deployed:
        atomic(output,deployed)

def revision(state,program,why,counters):
    state['revision']+=1
    state['active']=program
    state['history'].append(dict(version=state['revision'],policy=program,at=int(time.time()),reason=why))
    state['since']=list(counters)
    state['window']=list(counters)
    state['message']=why
    state['public']=False

def monitor(user,status,reset=False,resume=False):
    meta,out=paths(user,status)
    s=load(meta)
    readings=counters(user,status)
    kills,deaths=readings or (0,0)
    if reset:
        revision(s,[],'Restored original tactics', (kills,deaths))
        s['paused']=True
    elif resume:
        s['paused']=False
        s['message']='Evolution enabled'
    elif s['active'] and readings:
        k,d=s['window']
        if kills<k or deaths<d:
            s['window']=[kills,deaths]
            s['public']=False
        elif deaths-d>=2 and kills-k<20:
            revision(s,[],'Rolled back after two deaths before 20 kills',(kills,deaths))
            s['paused']=True
        elif kills-k>=20:
            s['window']=[kills,deaths]
            s['public']=True
    if reset or resume or meta.exists() and (s!=load(meta) or not out.exists() or
            out.read_text('ascii').strip()!=' '.join(map(str,s['active']))):
        save(s,meta,out)
    return s

def describe(s):
    text=f"Generation {s['round']}   ·   Version {s['revision']}   ·   "+('Paused   ·   ' if s['paused'] else '')+s['message']
    r=s.get('last_test',{}).get('report')
    if r and not s['paused']:
        r=r.get('confirmation',r)
        a,b=r['incumbent'],r['candidate']
        text+=f"\nLast trial · EXP {a['exp']:,} to {b['exp']:,}   ·   Better on {len(r['improved_maps'])} of 5 maps"
        for row in r['scenarios']:
            for metric,name in [('owner','owner'),('deaths','companion')]:
                if row['candidate'][metric]>row['incumbent'][metric]:
                    return text+f"   ·   Extra {name} death on {row['scene'].rstrip('!')}"
    return text

def revise_rubric(previous,report):
    # Learn where the inexpensive screen was too optimistic. This only
    # affects the next generation. The acceptance test remains independent.
    rules=dict(death=4000,owner=6000,kills=20,consistency=0)
    rules.update(previous)
    rows=report['scenarios']
    def gap(row,key):return row['candidate'][key]-row['incumbent'][key]
    failures={}
    for r in rows:
        failures[r['scene']]=failures.get(r['scene'],0)+gap(r,'exp')-4000*max(0,gap(r,'deaths'))-6000*max(0,gap(r,'owner'))
    rules['focus']=min(failures,key=failures.get)
    for field,metric,minimum in [('death','deaths',4000),('owner','owner',6000)]:
        multiplier=1.4 if any(gap(r,metric)>0 for r in rows) else .95
        rules[field]=min(20000,max(minimum,round(rules[field]*multiplier)))
    rules['consistency']=min(1.5,max(0,rules['consistency']+(.25 if len(report['improved_maps'])<2 else -.1)))
    if sum(gap(r,'kills') for r in rows)>0 and sum(gap(r,'exp') for r in rows)<=0:
        rules['kills']=max(0,rules['kills']-5)
    return rules

def evolve(user,status,shared=(),notify=lambda x:None,seed=None):
    user=Path(user)
    meta,out=paths(user,status)
    ht=int(status.rsplit('_',1)[1][:-4])
    with LOCK:
        s=monitor(user,status)
        if s['paused']: return s
    rev=s['revision']
    incumbent=s['active']
    seed=secrets.randbelow(2**31) if seed is None else seed
    rng=random.Random(seed)
    # Search and verification use disjoint terrain seeds. A search score
    # may influence proposal generation, never the verification thresholds.
    notify('Comparing new tactics in the simulator')
    rubric=s.get('rubric',{})
    initial=gate.score(user,ht,incumbent,seed,rubric)
    pool=[(initial,incumbent)]
    def try_one(policy):
        if valid(policy) and all(policy!=old for _,old in pool):
            score=gate.score(user,ht,policy,seed,rubric)
            pool.append((score,policy))
            return score
    for p in list(shared)[:1]+s['frontier'][:1]: try_one(p)
    # Start with several distinct hypotheses including threat-sensitive
    # retreat, protection, kill efficiency, and saving SP.
    starters=[[1,6,3,120,1,9,12,120],[1,8,4,180,1,5,12,100],
              [2,15,13,125,1,16,18,-115],[6,9,17,-130,1,5,14,155]]
    for p in rng.sample(starters,2): try_one(p)
    for _ in range(5):
        ranked=sorted(pool,reverse=True)
        oldscore,parent=rng.choice(ranked[:2])
        op=rng.choices(range(5),s['weights'])[0]
        child=mutate(parent,rng,op)
        result=try_one(child)
        if result is not None:
            s['weights'][op]=min(12,max(1,s['weights'][op]+(2 if result>oldscore else -1)))
    ranked=sorted(((v,p) for v,p in pool if p!=incumbent),reverse=True)
    if not ranked: raise RuntimeError('No valid proposals')
    s['frontier']=[p for _,p in ranked[:2]]
    winner=ranked[0][1]
    notify('Checking the finalist on five maps')
    verdict=gate.verify(user,ht,incumbent,winner,seed+1)
    if not verdict.get('scenarios'): raise RuntimeError(verdict['reason'])
    if verdict['passed']:
        notify('Repeating verification with fresh terrain')
        confirmation=gate.verify(user,ht,incumbent,winner,seed+2)
        if not confirmation.get('scenarios'): raise RuntimeError(confirmation['reason'])
        verdict['confirmation']=confirmation
        if not confirmation['passed']:
            verdict.update(passed=False,reason='Repeat test: '+confirmation['reason'])
    s['rubric']=revise_rubric(rubric,verdict.get('confirmation',verdict))
    with LOCK:
        current=monitor(user,status)
        if current['paused'] or current['revision']!=rev: return current
        for key in ('window','public'):
            if key in current:s[key]=current[key]
        s['round']+=1
        s['last']=int(time.time())
        counts=counters(user,status)
        if not counts:raise RuntimeError('Waiting for complete local combat statistics')
        s['lastkills']=counts[0]
        s['last_test']=dict(seed=seed,program=winner,report=verdict,screen=rubric)
        s.setdefault('ledger',[]).append(dict(round=s['round'],seed=seed,reason=verdict['reason'],program=winner,
            before=verdict['incumbent'],after=verdict['candidate'],passed=verdict['passed']))
        if verdict['passed']:
            revision(s,winner,'Passed two independent map trials',counts)
        else:
            s['message']='Kept current tactics. '+verdict['reason']
        save(s,meta,out)
        return s

def offers(user):
    results=[]
    for file in user.glob('FocusEvolution_*_*.json'):
        s=load(file)
        if s.get('public') and valid(s['active']) and not s['paused']:
            results.append([int(file.stem.split('_')[-1]),s['active']])
    return results[:12]

class Coach:
    def __init__(self,app):
        self.app=app
        self.user=Path(app.store.user)
        self.busy=False
        self.next_try=0
        self.note='Waiting for a companion'
        self.target=''
        self.tick()

    def select(self):
        if getattr(self.app,'active_file',''):return self.app.active_file
        p=max(self.user.glob('FocusStatus_*_*.txt'),key=lambda f:f.stat().st_mtime,default=None)
        return p.name if p else ''

    def tick(self):
        self.app.root.after(15000,self.tick)
        try:
            target=self.select()
            if not target:return
            if not self.busy:self.target=target
            with LOCK:s=monitor(self.user,target)
            if self.busy or time.time()<self.next_try:return
            self.note=describe(s)
            k,d=counters(self.user,target) or (0,0)
            if (getattr(self.app,'active_file','') and not s['paused'] and time.time()-s['last']>=1800
                    and k>=s['lastkills']+24):
                self.start()
        except Exception as ex:self.note='Check failed: '+str(ex)[:100]

    def reset(self,undo=True):
        if not self.target:return
        with LOCK:s=monitor(self.user,self.target,reset=undo,resume=not undo)
        self.note=describe(s)
        self.next_try=0

    def start(self):
        if self.busy or not self.select():return
        self.target=target=self.select()
        with LOCK:
            if monitor(self.user,target)['paused']:
                self.note='Paused. Resume before testing.'
                return
        self.busy=True
        self.next_try=0
        def work():
            try:
                ht=int(target.rsplit('_',1)[1][:-4])
                sync=getattr(self.app,'hive',None)
                proposals=[p for t,p in getattr(sync,'proposals',[]) if t==ht] if self.app.settings.get('hiveRead',True) else []
                s=evolve(self.user,target,proposals,lambda text:setattr(self,'note',text))
                self.note=describe(s)
            except Exception as ex:
                self.note='No change. '+str(ex)[:140]
                self.next_try=time.time()+1800
            finally:self.busy=False
        threading.Thread(target=work,daemon=True).start()
