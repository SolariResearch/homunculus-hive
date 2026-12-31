"""Install the add-on into an existing Homunculus Command directory."""
import os,sys,tempfile
from pathlib import Path

LUA=r'''
-- Hive v1. Parse numeric data only. Never merge shared priors into saved local measurements.
local function hiveRead()
 local f=io.open("./AI/USER_AI/FocusHive.txt","r")
 if not f then S.hive={};return end
 local fresh={}
 local band=floor(S.mhp/500)
 for line in f:lines() do
  local t,h,m,n,k,d,a,b=string.match(line,"^(%d+) (%d+) (%d+) (%d+) (%d+) (%d+) (%d+) (%d+)%s*$")
  if tonumber(t)==S.type and tonumber(h)==band and CAT[tonumber(m)] then
   fresh[tonumber(m)]={n=tonumber(n),damage=tonumber(a),time=tonumber(b)/10}
  end
 end
 f:close()
 S.hive=fresh
end
local function hivePrior(kind,key,own,samples)
 local r=S.hive and S.hive[kind]
 if not r or r[key]<=0 or own<=0 then return own end
 local weight=min(0.35,0.1*r.n)/(1+samples)
 local clamped=min(own*1.6,max(own*0.8,r[key]))
 return own+(clamped-own)*weight
end
'''

RULE=r'''
-- Local rule v1. Only numeric coefficients and bounded prediction state.
local function ruleRead()
 local f=io.open(S.rulePath,"r")
 if not f then S.rule=nil;return end
 local r={}
 for i=1,8 do
  local a=f:read("*n")
  if not a or not (abs(a)<=100) then f:close();return end
  r[i]=a
 end
 local mem={}
 for line in f:lines() do
  local m,x,p=string.match(line,"^(%d+) ([%d%.%-]+) ([%d%.%-]+)")
  if m and tonumber(x) and tonumber(p) and abs(tonumber(p))<=0.7 and tonumber(x)>=-0.2 and tonumber(x)<=0.35 then
   mem[tonumber(m)]={tonumber(x),tonumber(p)}
  end
 end
 f:close()
 S.rule=r;S.feedback=mem
end
local function learnKill(kind,base,actual)
 if not (base>0.01 and base<10000 and actual>=0.5 and actual<=3600) then return end
 local f=io.open(S.replayPath,"a")
 if f then f:write(kind," ",string.format("%.6f %.6f",base,actual),"\n");f:close() end
 local r=S.rule
 if not r then return end
 local pair=S.feedback[kind] or {0,0}
 local x,p=pair[1],pair[2]
 local e=max(-0.7,min(0.7,actual/base-1-x))
 local v=(r[1]*x+r[2]*e+r[3]*p+r[4]*x*e+r[5]*e*abs(e)+r[6]*p*e+r[7]*abs(e)*x+r[8]*p*abs(p))/100
 S.feedback[kind]={max(-0.2,min(0.35,v)),e}
end
'''

def edit(src,a,b):
    if src.count(a)!=1: raise ValueError('Incompatible Command build. Missing unique hook: '+a)
    return src.replace(a,b)

def write(path,b):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(b)
    try: os.replace(f.name,path)
    finally: Path(f.name).unlink(missing_ok=True)

def install(folder):
    folder=Path(folder).resolve()
    app=folder/'native_app.py'
    brain=folder.parent/'AI'/'USER_AI'/'Brain.lua'
    module=folder/'hive.py'
    ui=app.read_bytes().decode('utf8')
    lua=brain.read_bytes().decode('latin1')
    if 'self.hive = Sync(self)' not in ui:
        ui=edit(ui,"('overview', '', 'Overview'),","('overview', '', 'Overview'), ('hive', '', 'Hive mind'),")
        ui=edit(ui,'        self.reload(initial=True)','        from hive import Sync\n        self.hive = Sync(self)\n        self.reload(initial=True)')
        ui=edit(ui,'    def page_overview(self):','    def page_hive(self):\n        from hive import page\n        page(self)\n\n    def page_overview(self):')
    if '-- Hive v1.' not in lua:
        lua=edit(lua,'local function dps(kind)',LUA+'\nlocal function dps(kind)')
        lua=edit(lua,'local prior=sheet(kind)*scale()','local prior=hivePrior(kind,"damage",sheet(kind)*scale(),b and b.t/6 or 0)')
        lua=edit(lua,'if b and b.kn>0 then return (guess','guess=hivePrior(kind,"time",guess,b and b.kn or 0)\n if b and b.kn>0 then return (guess')
        lua=edit(lua,'local ok=sense(id)','''local ok=sense(id)
 if ok and (not S.hiveAt or S.now<S.hiveAt or S.now-S.hiveAt>=60000) then
  S.hiveAt=S.now
  pcall(hiveRead)
 end''')
    if '-- Local rule v1.' not in lua:
        lua=edit(lua,'local function ttk(kind)',RULE+'\nlocal function baseTTK(kind)')
        lua=edit(lua,'local function chaseShare(kind,fast)',"""local function ttk(kind)
 local state=S.rule and S.feedback[kind]
 return baseTTK(kind)*(1+(state and state[1] or 0))
end
local function chaseShare(kind,fast)""")
        lua=edit(lua,'S.mhp=max(1,tonumber(GetV(10,id)) or 1)',"""S.rulePath="./AI/USER_AI/FocusRule_"..base
 S.replayPath="./AI/USER_AI/FocusReplay_"..base
 S.mhp=max(1,tonumber(GetV(10,id)) or 1)""")
        lua=edit(lua,'local before=ttk(f.kind)','pcall(learnKill,f.kind,f.forecast or baseTTK(f.kind),tr.hurt)')
        lua=edit(lua,'S.fight={id=p.target,kind=p.m.kind}', 'S.fight={id=p.target,kind=p.m.kind,forecast=baseTTK(p.m.kind)}')
        lua=edit(lua,'local ok=sense(id)','''local ok=sense(id)
 if ok and (not S.ruleAt or S.now<S.ruleAt or S.now-S.ruleAt>=10000) then
  S.ruleAt=S.now
  pcall(ruleRead)
 end''')
    if '-- Tactics v1.' not in lua:
        circuit=Path(__file__).with_name('tactics.lua').read_text('ascii')
        lua=edit(lua,'local function better(a,b)',circuit+'\nlocal function better(a,b)')
        lua=edit(lua,'S.rulePath=', 'S.circuitPath="./AI/USER_AI/FocusTactics_"..base\n S.rulePath=')
        lua=edit(lua,'pcall(ruleRead)','pcall(ruleRead);pcall(readCircuit)')
        lua=edit(lua,'o.p=p;o.u=u-p*cost','o.p=p;o.u=u-p*cost+circuitValue(o,p,gain,t,follow,low,rate)')
    compile(ui,str(app),'exec')
    client=Path(__file__).with_name('hive.py').read_bytes()
    compile(client,str(module),'exec')
    learner=Path(__file__).with_name('hive_learn.py').read_bytes()
    compile(learner,'hive_learn.py','exec')
    changes={folder/'hive_learn.py':learner,module:client,brain:lua.encode('latin1'),app:ui.encode('utf8')}
    for name in ('hive_evolve.py','hive_verify.py'):
        raw=Path(__file__).with_name(name).read_bytes()
        compile(raw,name,'exec')
        changes[folder/name]=raw
    original={p:p.read_bytes() if p.exists() else None for p in changes}
    done=[]
    try:
        for p,b in changes.items():
            if original[p]!=b:
                write(p,b)
                done.append(p)
    except Exception:
        for p in reversed(done):
            if original[p] is None: p.unlink()
            else: write(p,original[p])
        raise
    print('Hive installed. Restart Command and reload the game AI.')

if __name__=='__main__':
    if len(sys.argv)!=2: sys.exit('Pass the path to Homunculus Command.')
    install(sys.argv[1])
