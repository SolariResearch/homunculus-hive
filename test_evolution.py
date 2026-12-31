"""Offline regression tests. No authenticated requests and no game access."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import hive_evolve as evo
import hive_verify as verify
import hive_learn as learn
import master
import json
import random

P=[1,6,3,120,1,9,12,120]
STATUS='FocusStatus_1_9.txt'

def results():
    return [dict(scene=m,incumbent=dict(deaths=0,owner=0,kills=4,exp=100,invalid=0,requests=1),
                 candidate=dict(deaths=0,owner=0,kills=5,exp=110,invalid=0,requests=1))
            for _ in range(2) for m in verify._MAPS]

class EvolutionTests(unittest.TestCase):
    def test_selection_does_not_control_the_gate(self):
        rows=results()
        self.assertTrue(verify._judge(rows,False)['passed'])
        self.assertFalse(verify._judge(rows,True)['passed'])
        rows[0]['candidate']['owner']=1
        report=verify._judge(rows,False)
        self.assertFalse(report['passed'])
        self.assertGreater(evo.revise_rubric({},report)['owner'],6000)
        rows[0]['candidate']['owner']=0
        for r in rows[1:]: r['candidate']['exp']=100
        rows[0]['candidate']['exp']=500
        self.assertFalse(verify._judge(rows,False)['passed'])

    def test_data_only(self):
        for bad in ([0,1,1,10],[1,19,1,4],[True,1,1,4],[1,1,1,201],P*9,['code']):
            self.assertFalse(evo.valid(bad))
            self.assertFalse(master.proposal([9,bad]))
            with self.assertRaises(ValueError): verify._config(bad)
        rng=random.Random(81)
        program=P
        for _ in range(250):
            program=evo.mutate(program,rng,rng.randrange(5))
            self.assertTrue(evo.valid(program))
            self.assertTrue(master.proposal([9,program]))
            verify._config(program)

    def test_shared_suggestions_are_not_deployments(self):
        body=json.dumps(dict(records=[[9,6,1177,6,1,100,90,5]],tactics=[[9,P]]))
        issue=dict(title=master.TITLE,user={'id':42},body=body)
        self.assertEqual(master.aggregate([issue,issue])['tactics'],[[9,P]])
        issue['body']=body.replace('120','999')
        self.assertNotIn('tactics',master.aggregate([issue]))

    def test_local_episodes(self):
        state=dict(checked=0,rule=learn.ZERO,promotions=0)
        events=[(1177,10,10*(1+.18*(-1)**i)) for i in range(128)]
        learn.advance(state,events[:96],96)
        self.assertEqual(state['rule'],learn.ZERO)
        learn.advance(state,events,128)
        self.assertIn('memory',state['rule'])
        self.assertLess(state['audit']['candidate'][1],state['audit']['current'][1])
        self.assertEqual(len(state['versions']),1)

    def test_repeat_gate_and_live_rollback(self):
        good=verify._judge(results(),False)
        bad=verify._judge(results(),True)
        with tempfile.TemporaryDirectory() as d, patch.object(verify,'score',return_value=20):
            user=Path(d)
            mind=user/'FocusMind_1_9.txt'
            mind.write_text('kills=50\ndeaths=2\n')
            with patch.object(verify,'verify',side_effect=[good.copy(),bad]):
                state=evo.evolve(user,STATUS,seed=140)
                self.assertFalse(state['active'])
            with patch.object(verify,'verify',side_effect=[good.copy(),good.copy()]):
                state=evo.evolve(user,STATUS,seed=155)
                self.assertTrue(state['active'])
                self.assertEqual(evo.offers(user),[])
            mind.write_text('kills=70\ndeaths=2\n')
            evo.monitor(user,STATUS)
            self.assertEqual(evo.offers(user),[[9,state['active']]])
            mind.write_text('kills=71\ndeaths=4\n')
            rolled=evo.monitor(user,STATUS)
            self.assertFalse(rolled['active'])
            self.assertTrue(rolled['paused'])
            self.assertFalse(evo.offers(user))
            self.assertEqual((user/'FocusTactics_1_9.txt').read_text().strip(),'')
            self.assertEqual(len(rolled['history']),2)

if __name__=='__main__':unittest.main()
