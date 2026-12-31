"""Local-only search for better online kill-time predictors."""
import json, random, re, os, tempfile
from pathlib import Path

ZERO=[0]*8
def clip(v): return max(-.20,min(.35,v))

def update(rule,x,previous,actual):
    # Coefficients in hundredths. Degree-two feedback with a clipped residual.
    error=max(-.7,min(.7,actual-x))
    if isinstance(rule,dict):
        args=x,previous,error,max(-.7,min(.7,actual))
        value=evaluate(rule['prediction'],*args)
        memory=evaluate(rule['memory'],*args)
        return clip(value),max(-.7,min(.7,memory))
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

# Variable-length postfix expressions. Tokens are local data, never source code.
# Recurrence variables: x = correction, p = memory, e = error, y = target residual.
# Each expression has its own output. Both outputs see the same previous state.
OPS=('+','-','*','min','max','mean','abs','neg')
TERMS=('x','p','e','y',-0.5,0.0,0.1,0.25,0.5,0.75,1.0)
MUTATIONS=('replace','grow','prune','mix','scale')
MAX_TOKENS=49
HOLD=[100,0,0,0,0,0,0,0]


def evaluate(expr,x,p,e,y):
    stack=[]
    if not 1<=len(expr)<=MAX_TOKENS:
        raise ValueError('Invalid expression size')
    for token in expr:
        if token=='x': stack.append(x)
        elif token=='p': stack.append(p)
        elif token=='e': stack.append(e)
        elif token=='y': stack.append(y)
        elif type(token) in (float,int) and -1<=token<=1: stack.append(token)
        elif token=='abs': stack[-1]=abs(stack[-1])
        elif token=='neg': stack[-1]=-stack[-1]
        else:
            b=stack.pop()
            a=stack.pop()
            if token=='+': v=a+b
            elif token=='-': v=a-b
            elif token=='*': v=a*b
            elif token=='min': v=min(a,b)
            elif token=='max': v=max(a,b)
            elif token=='mean': v=(a+b)*.5
            else: raise ValueError('Unknown expression token')
            stack.append(max(-2,min(2,v)))
    if len(stack)!=1: raise ValueError('Invalid expression shape')
    return stack[0]


def tree_span(expr,rng):
    end=rng.randrange(1,len(expr)+1)
    start=end
    need=1
    while need:
        start-=1
        token=expr[start]
        if token in OPS[:6]: need+=1
        elif token not in OPS: need-=1
    return start,end


def mutate(parent,donor,op,rng):
    key='prediction' if rng.random()<.65 else 'memory'
    expr=parent[key]
    start,end=tree_span(expr,rng)
    part=expr[start:end]
    if op=='replace': part=[rng.choice(TERMS)]
    elif op=='grow':
        if rng.random()<.2: part+=[rng.choice(OPS[-2:])]
        else: part+=[rng.choice(TERMS),rng.choice(OPS[:6])]
    elif op=='prune':
        a,b=tree_span(part,rng)
        part=part[a:b]
        if rng.random()<.5: start,end=0,len(expr)
    elif op=='mix':
        other=donor[rng.choice(('prediction','memory'))]
        a,b=tree_span(other,rng)
        part=other[a:b]
    elif op=='scale': part+=[round(rng.uniform(-1,1),2),'*']
    updated=expr[:start]+part+expr[end:]
    return {**parent,key:updated} if len(updated)<=MAX_TOKENS else parent


def evolve(events,current,total,weights):
    # Only the training prefix reaches this function. Success on that prefix
    # changes how the next generation proposes rules, never the test criterion.
    rng=random.Random(total)
    population=[
        dict(prediction=['y'],memory=['e']),
        dict(prediction=['x','y','mean'],memory=['y']),
        dict(prediction=['p','y','mean'],memory=['y']),
        dict(prediction=['x','e',.25,'*','+'],memory=['e']),
        dict(prediction=['x','p','e','mean','+'],memory=['p','e','mean'])]
    if isinstance(current,dict): population.append(current)
    scores={}
    def fitness(rule):
        key=tuple(rule['prediction']),tuple(rule['memory'])
        if key not in scores:
            scores[key]=loss(rule,events,8)+.0001*sum(map(len,key))
        return scores[key]
    for _ in range(5):
        pool=list(population)
        counts={op:0 for op in MUTATIONS}
        wins=counts.copy()
        for _ in range(24):
            parent=rng.choice(population)
            op=rng.choices(MUTATIONS,[weights[o] for o in MUTATIONS])[0]
            child=mutate(parent,rng.choice(population),op,rng)
            if child in pool: continue
            counts[op]+=1
            if fitness(child)<fitness(parent): wins[op]+=1
            pool.append(child)
        for op,n in counts.items():
            if n: weights[op]=round(.8*weights[op]+.2*(.2+3*wins[op]/n),4)
        population=sorted(pool,key=fitness)[:6]
    return population[0]


def search(events,current,total):
    return evolve(events,current,total,dict.fromkeys(MUTATIONS,1.0))


def record(state,total,event,rule):
    # Keep a rollback lineage independently of the rolling fight window.
    state['revision']=state.get('revision',0)+1
    history=state.setdefault('versions',[])
    history.append(dict(revision=state['revision'],at=total,event=event,
                        old=state['rule'],rule=rule,audit=state.get('audit',{})))
    state['versions']=history[-32:]
    state['rule']=rule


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
            record(state,total,'promote',candidate)
            state['promotions']+=1
            state['result']='Retained after 32 new fights'
        else: state['result']='Trial rejected'
        state['trial']=None
        state['checked']=total
        return
    if total<96 or total-state['checked']<32: return
    state['checked']=total
    if current!=ZERO:
        candidates=[ZERO]
        lineage=state.get('versions',[])
        if lineage and lineage[-1]['event']=='promote':
            candidates.append(lineage[-1]['old'])
        start=len(events)-32
        fallback=min(candidates,key=lambda r:loss(r,events,start))
        if beats(fallback,current,events,start,.05):
            state['audit']={'rollback_at':total,'before':loss(current,events,start),
                            'after':loss(fallback,events,start)}
            record(state,total,'rollback',fallback)
            state['result']='Original rule restored' if fallback==ZERO else 'Previous rule restored'
            return
    if loss(current,events,len(events)-32)<.04:
        state['result']='Current error is low'
        return
    weights=state.setdefault('proposal_weights',dict.fromkeys(MUTATIONS,1.0))
    candidate=evolve(events[:-32],current,total,weights)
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
        # Lua reads the identity recurrence for evolved programs and holds
        # the calculated per-monster corrections until the next local scan.
        header=HOLD if isinstance(rule,dict) else rule
        lines=[' '.join(map(str,header))]
        if rule!=ZERO:
            lines.extend(f'{k} {x:.8f} {p:.8f}' for k,(x,p) in mem.items())
        atomic(output,'\n'.join(lines)+'\n')
        atomic(meta,json.dumps(state,separators=(',',':')))
    total=state['total']
    trial=state.get('trial')
    detail=f"{total-trial['at']}/32 new fights" if trial else state['result']
    mode='Adapted' if state['rule']!=ZERO else 'Original'
    if isinstance(state['rule'],dict):
        mode=f"Evolved v{state.get('revision',1)}"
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
