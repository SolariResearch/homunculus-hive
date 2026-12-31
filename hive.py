"""Optional public stats sync. No game process access or remote code execution."""
import base64, json, os, re, shutil, subprocess, threading, time, urllib.request, tempfile
from pathlib import Path
from datetime import datetime

REPO='SolariResearch/homunculus-hive'
TITLE='Maroll combat snapshot v1'
TYPES={*range(1,17),*range(48,53)}
CACHE='FocusHive.txt'

def snapshot(user):
    rows={}
    for path in sorted(user.glob('FocusBrain_*_*.txt'),key=lambda p:p.stat().st_mtime):
        match=re.fullmatch(r'FocusBrain_(\d+)_(\d+)\.txt',path.name)
        if not match: continue
        t=int(match[2])
        status=user/path.name.replace('FocusBrain_', 'FocusStatus_')
        if t not in TYPES or not status.exists(): continue
        hp=re.search(r'(?m)^maxhp=(\d+)$',status.read_text(errors='replace'))
        if not hp or not 0<int(hp[1])<=100000: continue
        band=int(hp[1])//500
        for line in path.read_text(errors='replace').splitlines():
            a=line.split()
            if len(a)!=13 or a[0]!='k': continue
            try:
                m=int(a[1])
                contact,loss,_,_,_,kt,kn,_,kills,deaths,_=map(float,a[2:])
                k,d,n=int(kills),int(deaths),int(kn)
                if not (0<m<=100000 and 0<=n<=min(k,25) and d>=0 and 1<=k+d<=100000): continue
                dmg=round(loss/contact) if contact>=3 else 0
                sec=round(10*kt/kn) if n else 0
                if 0<=dmg<=100000 and 0<=sec<=6000 and bool(sec)==bool(n):
                    rows[t,band,m]=[t,band,m,k,d,dmg,sec,n]
            except (ValueError,OverflowError): continue
    return sorted(sorted(rows.values(),key=lambda r:-r[3]-r[4])[:1200])

def gh(path,data=None,method='POST'):
    exe=shutil.which('gh.exe') or shutil.which('gh')
    if not exe: raise RuntimeError('Install GitHub CLI and run gh auth login to contribute.')
    args=[exe,'api','--hostname','github.com',path]
    if data is not None: args+=['--method',method,'--input','-']
    proc=subprocess.run(args,input=json.dumps(data).encode() if data is not None else b'',
        capture_output=True,timeout=35,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode: raise RuntimeError('Upload failed. Check GitHub CLI sign-in and permissions.')
    return json.loads(proc.stdout)

def upload(user,expected=None,share_tactics=False):
    rows=snapshot(user)
    if not rows: return 'No completed encounters to share'
    from hive_evolve import offers
    hints=offers(user) if share_tactics else []
    while True:
        body=json.dumps(dict(records=rows,tactics=hints) if hints else rows,separators=(',',':'))
        if len(body)<64000:break
        rows=rows[:-20]
    login=gh('user')['login']
    if expected and login!=expected: raise RuntimeError('GitHub account changed. Re-enable sharing to confirm.')
    path='repos/'+REPO+'/issues'
    previous=gh(path+'?state=open&creator='+login+'&per_page=100&sort=updated')
    old=next((i for i in previous if i['title']==TITLE and 'pull_request' not in i and i['user']['login']==login),None)
    if old and old['locked']: return 'Contribution locked by moderator'
    if not old: gh(path,dict(title=TITLE,body=body))
    elif old['body']!=body: gh(path+'/'+str(old['number']),dict(body=body),'PATCH')
    return f'{len(rows)} local records shared'

def download():
    try:
        endpoint='https://api.github.com/repos/'+REPO+'/contents/maroll.json'
        with urllib.request.urlopen(endpoint,timeout=15) as res:
            doc=json.loads(res.read(1600000))
        if doc['encoding']=='base64' and doc['size']<=1000000:
            return json.loads(base64.b64decode(doc['content']))
    except Exception:
        pass
    url='https://raw.githubusercontent.com/'+REPO+'/main/maroll.json'
    with urllib.request.urlopen(url,timeout=20) as res: raw=res.read(4000001)
    if len(raw)>4000000: raise ValueError()
    return json.loads(raw)

def install_cache(user,obj):
    if obj['server']!='maroll' or obj['version']!=1 or type(obj['contributors'])!=int or not 0<=obj['contributors']<=10000:
        raise ValueError()
    lines=[]; kills=deaths=0
    for row in obj['rows']:
        if len(row)!=8 or not all(type(v)==int for v in row): raise ValueError()
        t,h,m,count,k,d,damage,sec=row
        if not (t in TYPES and 0<=h<=200 and 0<m<=100000 and 1<=count<=obj['contributors']
                and 0<=k<=500*count and 0<=d<=500*count and 0<=damage<=100000 and 0<=sec<=6000):
            raise ValueError()
        lines.append(' '.join(map(str,row)))
        kills+=k; deaths+=d
    with tempfile.NamedTemporaryFile(mode='w',dir=user,delete=False,encoding='ascii') as f:
        f.write('\n'.join(lines)+'\n')
    try: os.replace(f.name,user/CACHE)
    finally: Path(f.name).unlink(missing_ok=True)
    people='contributor' if obj['contributors']==1 else 'contributors'
    return f"{obj['contributors']} {people}  ·  {len(lines)} records  ·  {kills} kills  ·  {deaths} deaths"

class Sync:
    def __init__(self,app):
        self.app=app
        self.user=Path(app.store.user)
        self.busy=False
        self.status='Waiting for first sync'
        self.epoch=0
        self.account=app.settings.get('hiveAccount')
        from hive_evolve import Coach
        self.proposals=[]
        self.coach=Coach(app)
        self.reports={}
        self.learning=False
        self.study()
        self.tick()

    def study(self):
        if not self.learning:
            self.learning=True
            def worker():
                try:
                    from hive_learn import scan
                    self.reports=scan(self.user)
                except Exception:
                    self.reports={'error':'Learning paused. Check local replay files.'}
                finally: self.learning=False
            threading.Thread(target=worker,daemon=True).start()
        self.app.root.after(10000,self.study)

    def tick(self):
        self.start()
        self.app.root.after(900000,self.tick)

    def start(self):
        if self.busy: return
        if not self.app.settings.get('hiveRead',True):
            self.status='Offline · local learning only'
            return
        self.busy=True
        self.status='Syncing with GitHub…'
        threading.Thread(target=self.run,args=(self.epoch,bool(self.account and self.app.settings.get('hiveShare',False))),daemon=True).start()

    def run(self,epoch,share):
        try:
            try:
                obj=download()
                if epoch!=self.epoch: return
                report=install_cache(self.user,obj)
                from hive_evolve import valid
                self.proposals=[item for item in obj.get('tactics',[])[:63] if type(item)==list and len(item)==2
                                  and type(item[0]) is int and item[0] in TYPES and valid(item[1])]
            except Exception:
                report='Download failed · previous knowledge retained'
            extra='Downloads only'
            if share and epoch==self.epoch:
                try: extra=upload(self.user,self.account,self.app.settings.get('hiveTactics',False))
                except RuntimeError as exc: extra=str(exc)
                except Exception: extra='Upload unavailable · retrying next sync'
            if epoch==self.epoch:
                self.status=datetime.now().strftime('%H:%M')+'  ·  '+report+'\n'+extra
        finally:
            self.busy=False

def page(app):
    import tkinter as tk
    from tkinter import ttk
    app.heading('Hive mind','Shared combat knowledge for Maroll. Local experience has priority.')
    sync=app.hive
    coach=sync.coach
    tactics=app.card('Combat experiments')
    status=app.label(tactics,'',11,anchor='w',justify='left',wraplength=650)
    status.pack(fill='x',padx=20,pady=(0,8))
    app.text(tactics,'After 24 more kills, Command can run a trial every 30 minutes. A challenger must pass twice on five maps. Restoring original tactics pauses trials.')
    row=tk.Frame(tactics,bg=tactics.cget('bg'))
    row.pack(fill='x',padx=20,pady=(0,14))
    run=app.button(row,'Run trial',coach.start,True)
    run.pack(side='left')
    app.button(row,'Restore original tactics',coach.reset).pack(side='left',padx=8)
    app.button(row,'Resume',lambda:coach.reset(False)).pack(side='left')
    lab=app.card('Prediction and memory')
    info=app.label(lab,'',11,anchor='w',justify='left',wraplength=660)
    info.pack(fill='x',padx=20,pady=(0,10))
    app.text(lab,'After 96 clean kills, new prediction and memory rules must also improve the next 32 fights for a fresh learner. Replays stay on this PC.')
    box=app.card('GitHub sync')
    label=app.label(box,'',11,anchor='w',justify='left',wraplength=660)
    label.pack(fill='x',padx=20,pady=(0,14))
    def refresh():
        if label.winfo_exists():
            label.configure(text=sync.status)
            who=app.homunculus(coach.target) or 'No companion'
            status.configure(text=who+'  ·  '+coach.note)
            app.enable(run, bool(coach.target) and not coach.busy)
            reports=sync.reports
            prefix=app.homunculus(app.active_file)
            info.configure(text=reports.get('error') or ((prefix+'  ·  '+reports.get(app.active_file,'Waiting for clean kills')) if prefix else 'Waiting for a live companion'))
            app.root.after(800,refresh)
    refresh()
    read=tk.BooleanVar(value=app.settings.get('hiveRead',True))
    share=tk.BooleanVar(value=app.settings.get('hiveShare',False))
    tactics_opt=tk.BooleanVar(value=app.settings.get('hiveTactics',False))
    app.vars['hiveTactics']=tactics_opt
    app.vars['hiveRead']=read
    app.vars['hiveShare']=share
    def toggle():
        sync.epoch+=1
        if not read.get(): share.set(False);sync.proposals=[]
        if share.get():
            try: sync.account=gh('user')['login']
            except Exception:
                share.set(False)
                from tkinter import messagebox
                messagebox.showwarning('GitHub sign-in needed','Install GitHub CLI and run gh auth login before sharing.')
        else: sync.account=None
        if not share.get():tactics_opt.set(False)
        tactics_box.configure(state='normal' if share.get() else 'disabled')
        app.set_setting('hiveTactics',tactics_opt.get())
        app.set_setting('hiveAccount',sync.account)
        app.set_setting('hiveRead',read.get())
        app.set_setting('hiveShare',share.get())
        upload_box.configure(state='normal' if read.get() else 'disabled')
        if not read.get():
            try: (sync.user/CACHE).unlink(missing_ok=True)
            except OSError:
                sync.status='Close the game and retry disabling the cache';return
        def restart():
            if sync.busy: app.root.after(500,restart)
            else: sync.start()
        restart()
    ttk.Checkbutton(box,text='Download community stats every 15 minutes',variable=read,command=toggle).pack(anchor='w',padx=16)
    upload_box=ttk.Checkbutton(box,text='Share my combat statistics publicly under my GitHub username',variable=share,command=toggle,state='normal' if read.get() else 'disabled')
    upload_box.pack(anchor='w',padx=16,pady=(6,12))
    tactics_box=ttk.Checkbutton(box,text='Also share verified tactics after 20 live kills',variable=tactics_opt,
        command=lambda:app.set_setting('hiveTactics',tactics_opt.get()),state='normal' if share.get() else 'disabled')
    tactics_box.pack(anchor='w',padx=16,pady=(0,10))
    app.text(box,'Sharing uses the signed-in GitHub CLI. It publishes monster IDs, companion types, HP bands, kills, deaths, damage and fight times. No game account IDs or character names. Turning sharing off stops future uploads. Close your GitHub issue to withdraw from the next aggregate.')
    app.button(box,'Sync now',sync.start,True).pack(anchor='w',padx=20,pady=(0,16))
    app.text(box,'Keep Command open while playing. The AI checks the local cache every minute. Offline play uses the last valid download.')
