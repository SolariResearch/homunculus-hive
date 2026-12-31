import unittest,tempfile,json
from pathlib import Path
import hive,hive_learn as learn,master

class HiveTests(unittest.TestCase):
    def test_aggregation(self):
        row=[9,6,1177,6,1,100,90,5]
        def issue(uid,r):
            return dict(user={'id':uid},title=hive.TITLE,body=json.dumps([r]))
        result=master.aggregate([issue(1,row),issue(1,row),issue(2,[*row[:5],900,100,4]),
                                 issue(3,row),issue(4,[*row[:-1],-1]),issue(5,['payload'])])
        self.assertEqual(result['contributors'],3)
        self.assertEqual(result['rows'],[[9,6,1177,3,18,3,100,90]])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            hive.install_cache(p,result)
            data=(p/hive.CACHE).read_bytes()
            result['rows'][0][0]='invalid'
            with self.assertRaises(ValueError): hive.install_cache(p,result)
            self.assertEqual((p/hive.CACHE).read_bytes(),data)

    def test_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'FocusStatus_999999_9.txt').write_text('maxhp=3201\nname=private\n')
            (p/'FocusBrain_999999_9.txt').write_text('private\nk 1177 10 200 50 0 0 30 3 1 6 1 0\n')
            self.assertEqual(hive.snapshot(p),[[9,6,1177,6,1,20,100,3]])

    def test_future_gate_and_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'FocusReplay_1_9.txt'
            def step(count,y):
                with path.open('a') as f: f.write(f'1177 10 {y}\n'*count)
                learn.process(path)
                return json.loads((path.parent/'FocusLearner_1_9.json').read_text())
            self.assertTrue(step(96,13)['trial'])
            self.assertEqual(step(31,13)['rule'],learn.ZERO)
            adapted=step(1,13)
            self.assertNotEqual(adapted['rule'],learn.ZERO)
            self.assertLess(adapted['audit']['candidate'][1],adapted['audit']['current'][1])
            self.assertEqual(step(32,10)['rule'],learn.ZERO)

    def test_failed_trial(self):
        state=dict(checked=0,rule=learn.ZERO,promotions=0)
        data=[(1177,10,13)]*96
        learn.advance(state,data,96)
        learn.advance(state,data+[(1177,10,10)]*32,128)
        self.assertEqual(state['rule'],learn.ZERO)
        self.assertIsNone(state['trial'])

if __name__=='__main__': unittest.main()
