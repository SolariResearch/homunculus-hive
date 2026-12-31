"""Local-only search for better online kill-time predictors."""
import json, random, re, math, os, tempfile
from pathlib import Path

ZERO=[0]*8
def clip(v): return max(-.20,min(.35,v))

def update(rule,x,previous,actual):
    # Coefficients in hundredths. Degree-two feedback with a clipped residual.
    error=max(-.7,min(.7,actual-x))
    a,b,c,d,e,f,g,h=rule
    return clip((a*x+b*error+c*previous+d*x*error+e*error*abs(error)
                 +f*previous*error+g*abs(error)*x+h*previous*abs(previous))/100),error

def replay(rule,events):
    memory={}; losses=[]
    for monster,base,observed in events:
        x,prev=memory.get(monster,(0,0))
        diff=(base*(1+x)-observed)/max(1,observed)
        # Underestimating time in combat is more dangerous than overestimating.
        losses.append(min(2,abs(diff))*(1.25 if diff<0 else 1))
        memory[monster]=update(rule,x,prev,observed/base-1)
    return losses,memory

def loss(rule,events,start):
    return sum(replay(rule,events)[0][start:])/max(1,len(events)-start)

def search(events,current,total):
    rng=random.Random(total)
    population=[ZERO,current,[75,25,0,0,0,0,0,0],[30,50,0,0,0,0,0,0]]
    for generation in range(4):
        pool=list(population)
        for _ in range(28):
            child=rng.choice(population).copy()
            for _ in range(rng.randint(1,4)):
                j=rng.randrange(8)
                child[j]=max(-100,min(100,child[j]+rng.randint(-60,60)))
            pool.append(child)
        population=sorted(pool,key=lambda r:loss(r,events,8)+.0001*sum(v!=0 for v in r))[:5]
    return population[0]

def beats(new,old,events,start,margin):
    a,b=loss(new,events,start),loss(old,events,start)
    return a+.001<b*(1-margin)

def advance(state,events,total):
    current=state['rule']
    pending=state.get('trial')
    if pending:
        if total<pending['at']+32: return
        # Lock the test interval to the first 32 outcomes AFTER selection.
        end=len(events)-(total-pending['at']-32)
        sample=events[:end]
        candidate=pending['rule']
        i=end-32
        # A fresh learner gets no state from discovery. Its first 32 predictions
        # must also improve, even when the incumbent has already adapted.
        fresh=sample[i:] if i>=32 else []
        state['audit']={'start':pending['at'],'rule':candidate}
        if fresh:
            for label,r in [('candidate',candidate),('current',current),('original',ZERO)]:
                state['audit'][label]=[round(loss(r,sample,i),6),round(loss(r,fresh,0),6)]
        if i>=32 and all(beats(candidate,r,fresh,0,.05) for r in [current,ZERO]) and all(beats(candidate,r,sample,i,.05) for r in [current,ZERO]) and all(
            beats(candidate,current,sample[:j],j-16,0) for j in [i+16,end]):
            state['rule']=current=candidate
            state['promotions']+=1
            state['result']='Retained after 32 new fights'
        else: state['result']='Trial rejected'
        state['trial']=None
        state['checked']=total
        return
    if total<96 or total-state['checked']<32: return
    state['checked']=total
    if current!=ZERO and beats(ZERO,current,events,len(events)-32,.05):
        state['rule']=ZERO
        state['result']='Original rule restored'
        return
    if loss(current,events,len(events)-32)<.04:
        state['result']='Current error is low'
        return
    candidate=search(events[:-32],current,total)
    i=len(events)-32
    if all(beats(candidate,r,events,i,.05) for r in [current,ZERO]):
        state['trial']={'rule':candidate,'at':total}
        state['result']='Testing on new fights'
    else: state['result']='No improvement on replay'

def atomic(path,text):
    with tempfile.NamedTemporaryFile(dir=path.parent,mode='w',encoding='ascii',delete=False) as f:
        f.write(text)
    try: os.replace(f.name,path)
    finally: Path(f.name).unlink(missing_ok=True)

def process(path):
    meta=path.with_name(path.name.replace('FocusReplay_','FocusLearner_')).with_suffix('.json')
    output=path.with_name(path.name.replace('FocusReplay_','FocusRule_'))
    size=path.stat().st_size
    state=dict(rule=ZERO,trial=None,checked=0,promotions=0,result='Collecting clean fights',offset=0,total=0,history=[])
    if meta.exists():
        prior=json.loads(meta.read_text('ascii'))
        if prior['offset']<=size: state=prior
    if state['offset']!=size or not output.exists():
        with path.open('rb') as f:
            f.seek(state['offset'])
            for line in f:
                if not line.endswith(b'\n'): break
                state['offset']=f.tell()
                try:
                    m,v,y=line.split()
                    m,v,y=int(m),float(v),float(y)
                    if not (0<m<=100000 and .01<v<10000 and .5<=y<=3600): continue
                except ValueError: continue
                state['history'].append((m,v,y))
                state['total']+=1
        state['history']=state['history'][-384:]
        advance(state,state['history'],state['total'])
        rule=state['rule']
        _,mem=replay(rule,state['history'])
        lines=[' '.join(map(str,rule))]
        if rule!=ZERO:
            lines.extend(f'{k} {x:.8f} {p:.8f}' for k,(x,p) in mem.items())
        atomic(output,'\n'.join(lines)+'\n')
        atomic(meta,json.dumps(state,separators=(',',':')))
    total=state['total']
    trial=state.get('trial')
    detail=f"{total-trial['at']}/32 new fights" if trial else state['result']
    mode='Adapted' if state['rule']!=ZERO else 'Original'
    audit=state.get('audit',{})
    evidence=''
    if 'candidate' in audit:
        evidence=f"\nLast fresh learner error: {audit['current'][1]:.3f} to {audit['candidate'][1]:.3f} (lower is better)"
    return f"{mode} rule  ·  {total} clean fights  ·  {detail}  ·  {state['promotions']} retained{evidence}"

def scan(user):
    reports={}
    for p in user.glob('FocusReplay_*.txt'):
        if re.fullmatch(r'FocusReplay_\d+_\d+\.txt',p.name):
            reports[p.name.replace('FocusReplay_','FocusStatus_')]=process(p)
    return reports
