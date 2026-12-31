"""Independent, paired combat evaluation for numeric Hive policies.

Only the private simulator supplied with the local game is used. Search has
its own seed range. Smoke tests cannot authorize deployment. The simulator
models skill eligibility for all types but only Lif's two buff effects.
"""
import json
import math
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

_FIELDS = ('deaths', 'owner', 'kills', 'exp', 'invalid', 'requests')
_PROFILES = ({}, {'hp': 2400, 'attack': 130, 'delay': 850},
             {'hp': 4300, 'attack': 162, 'delay': 1200},
             {'hp': 3050, 'attack': 165, 'range': 3})
_MAPS = ('orcs!', 'ants!', 'archers!', 'flies!', 'easy!')


def _config(policy):
    if (not isinstance(policy, list) or len(policy) > 64 or len(policy) % 4 or
            any(type(v) is not int or abs(v) > 200 for v in policy)):
        raise ValueError('Invalid numeric policy')
    for i in range(0, len(policy), 4):
        op, a, b, weight = policy[i:i+4]
        limit = 18 + i // 4
        if not (1 <= op <= 6 and 1 <= a <= limit and 1 <= b <= limit):
            raise ValueError('Unknown operation or invalid input reference')
    return 'FocusConfig.EvolutionTrial={' + ','.join(map(str, policy)) + '}'


def _cases(seed, mode, focus=None):
    rng = random.Random(int(seed))
    if mode == 'screen':
        return [(m, rng.randrange(1, 70000), .65, _PROFILES[0])
                for m in (focus or 'orcs!',rng.choice([m for m in _MAPS if m!=(focus or 'orcs!')]))]
    if mode == 'smoke':
        return [(m, rng.randrange(70000, 90000), .35, _PROFILES[i])
                for i, m in enumerate(_MAPS[:2])]
    # The same map runs twice, with independent terrain and different stats.
    return [(m, rng.randrange(90000, 240000), 2, _PROFILES[(j + i) % 4])
            for j in (0, 2) for i, m in enumerate(_MAPS)]


def _worker():
    import importlib.util
    req = json.load(sys.stdin)
    user = Path(req['user'])
    if not (user / 'Brain.lua').is_file():
        raise RuntimeError('Missing local Brain.lua')
    app = user.parent.parent / 'Homunculus Command'
    simulator = app / 'tests'
    # Snapshot all game inputs once. Each one() also starts a fresh simulation.
    # No local replays, account data, caches or mutable state cross trials.
    work = Path.cwd()
    snapshot = work / 'snapshot'
    snapshot.mkdir()
    for f in user.glob('*.lua'):
        shutil.copyfile(f, snapshot / f.name)
    for name in ('sim.lua', 'run.py'):
        shutil.copyfile(simulator / name, work / name)
    for path, marker in ((snapshot / 'Brain.lua', b'C.EvolutionTrial'),
                         (work / 'sim.lua', b'SIM_TYPE'),
                         (work / 'run.py', b'SIM_PROFILE')):
        if marker not in path.read_bytes():
            raise RuntimeError('Incompatible AI or simulator')
    sys.path.insert(0, str(app / 'py'))
    spec = importlib.util.spec_from_file_location('local_combat_test', work / 'run.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = []
    for scene, seed, minutes, stats in _cases(req['seed'], req['mode'],req.get('focus')):
        case = dict(scene=scene, seed=seed, minutes=minutes, profile=stats)
        for key, rule in req['policies'].items():
            result = module.one((snapshot.as_posix(), scene, seed, minutes,
                                 _config(rule), req['type'], stats))
            if result.get('fail') or result.get('err') or result.get('invalid'):
                raise RuntimeError('Simulator fault or invalid skill in ' + scene)
            values = {k:result[k] for k in _FIELDS}
            if not all(type(v) in (int,float) and math.isfinite(v) and v >= 0
                       for v in values.values()):
                raise RuntimeError('Invalid simulator measurements')
            case[key] = values
        rows.append(case)
    return rows


def _simulate(user, htype, policies, seed, mode, focus=None):
    if type(htype) is not int or not (1 <= htype <= 16 or 48 <= htype <= 52):
        raise ValueError('Unknown companion type')
    for rule in policies.values():
        _config(rule)
    req = dict(user=str(Path(user).resolve()), type=htype, policies=policies,
               mode=mode, seed=int(seed),focus=focus if focus in _MAPS else None)
    # Use console Python with redirected pipes even under a pythonw GUI.
    python = Path(sys.executable)
    if python.name.lower() == 'pythonw.exe':
        python = python.with_name('python.exe')
    with tempfile.TemporaryDirectory(prefix='hive-gate-') as scratch:
        job = subprocess.run([str(python), str(Path(__file__).resolve()), '--worker'],
                             cwd=scratch, input=json.dumps(req).encode('ascii'),
                             capture_output=True, timeout=38 if mode == 'verify' else 8,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if job.returncode:
        raise RuntimeError('Simulator unavailable or failed. Check tests/run.py, sim.lua, and lupa.lua51.')
    result = json.loads(job.stdout)
    if isinstance(result, dict) and result.get('error'):
        raise RuntimeError(result['error'])
    return result


def _total(rows, key):
    return {k:sum(c[key][k] for c in rows) for k in _FIELDS}


def score(user, htype, policy, seed, rubric=None):
    """Fast search heuristic only. Its score never authorizes promotion."""
    rubric = rubric or {}
    rows = _simulate(user, htype, {'candidate':policy}, seed, 'screen',rubric.get('focus'))
    stats = _total(rows,'candidate')
    floor = min(row['candidate']['exp'] for row in rows)
    return float(stats['exp'] + rubric.get('kills',20)*stats['kills']
                 +rubric.get('consistency',0)*floor
                 -rubric.get('death',4000)*stats['deaths'] -rubric.get('owner',6000)*stats['owner'])


def _judge(rows, quick):
    old, new = (_total(rows, name) for name in ('incumbent', 'candidate'))
    gains = []
    for scene in sorted({c['scene'] for c in rows}):
        subset = [c for c in rows if c['scene'] == scene]
        a, b = (_total(subset, key) for key in ('incumbent', 'candidate'))
        if b['kills'] and b['exp'] > a['exp']:
            gains.append(scene)
    report = dict(passed=False, incumbent=old, candidate=new,
                  scenarios=rows, improved_maps=gains)
    if quick:
        reason = 'Smoke test only'
    elif len(rows) != 10 or {r['scene'] for r in rows} != set(_MAPS):
        reason = 'Incomplete verification'
    elif old['invalid'] or new['invalid']:
        reason = 'Invalid skills'
    elif not min(new['kills'],new['exp'],old['kills'],old['exp']):
        reason = 'No productive comparison'
    elif any(c['candidate'][metric] > c['incumbent'][metric]
             for c in rows for metric in ('owner','deaths')):
        reason = 'More deaths in a paired scenario'
    elif any(c['incumbent']['kills'] and not c['candidate']['kills'] for c in rows):
        reason = 'Lost all kills in a productive scenario'
    elif len(gains) < 2:
        reason = 'Needs gains on two distinct maps'
    elif new['exp'] < 1.03 * old['exp']:
        reason = 'EXP gain below 3%'
    else:
        report['passed'] = True
        reason = 'Higher EXP on multiple maps with no extra deaths'
    report['reason'] = reason
    return report


def verify(user, htype, incumbent, candidate, seed, quick=False):
    """Fail closed on missing local dependencies, timeouts, faults and bad inputs."""
    try:
        rows = _simulate(user, htype, dict(incumbent=incumbent, candidate=candidate),
                         seed, 'smoke' if quick else 'verify')
        return _judge(rows, quick)
    except Exception as exc:
        reason = str(exc) if isinstance(exc,(RuntimeError,ValueError)) else type(exc).__name__
        return dict(passed=False, reason=reason, incumbent={}, candidate={}, scenarios=[],
                    improved_maps=[])


if __name__ == '__main__' and sys.argv[1:] == ['--worker']:
    try:
        print(json.dumps(_worker()))
    except RuntimeError as exc:
        print(json.dumps({'error': str(exc)}))
