import unittest
from optimizer import DEFAULTS, optimize, example, InputError, schedule

class PriorityModes(unittest.TestCase):
    def payload(self,**kw): return {**DEFAULTS,'rows':example(),'routing_mode':'haversine','capacity':8,**kw}
    def run_fallback(self,**kw): return optimize(self.payload(**kw),solver=lambda *a:None)
    def test_global(self):
        r=self.run_fallback(priority_mode='global')
        all_p=[s['priorite'] for t in r['trips'] for s in t['steps'] if not s['depot']]
        self.assertEqual(all_p,sorted(all_p));self.assertEqual(len(all_p),12)
        self.assertTrue(all(t['load']<=8 for t in r['trips']))
    def test_sequential_clock(self):
        r=self.run_fallback(priority_mode='weighted',collection_min=5,unload_min=15)
        for a,b in zip(r['trips'],r['trips'][1:]):
            self.assertEqual(a['steps'][-1]['departure_min'],b['steps'][0]['arrival_min'])
        for t in r['trips']:
            for s in t['steps'][1:-1]: self.assertAlmostEqual(s['departure_min']-s['arrival_min'],5,places=2)
            self.assertAlmostEqual(t['steps'][-1]['departure_min']-t['steps'][-1]['arrival_min'],15,places=2)
        self.assertAlmostEqual(r['schedule']['operation_h'],r['schedule']['matrix_driving_h']+12*5/60+len(r['trips'])*15/60,places=3)
    def test_comparison_shared_matrix(self):
        calls={'matrix':0,'route':0}
        class Fake:
            def __init__(self,truck): pass
            def matrix(self,n):
                calls['matrix']+=1
                return [[0 if a==b else 1000 for b in n] for a in n],[[0 if a==b else 60 for b in n] for a in n]
            def route(self,n):
                calls['route']+=1
                return {'geometry':[[s['lat'],s['lon']] for s in n],'distance_km':len(n)-1,'duration_h':(len(n)-1)/60}
        r=optimize(self.payload(routing_mode='valhalla',compare=True),solver=lambda *a:None,router_factory=Fake)
        self.assertEqual(calls['matrix'],1);self.assertEqual(calls['route'],len(r['trips']))
        self.assertEqual({c['priority_mode'] for c in r['comparison']},{'none','weighted','strict','global'})
    def test_invalid_strategy(self):
        with self.assertRaises(InputError): self.run_fallback(priority_mode='bogus')
    def test_simulation(self):
        class Fake:
            def __init__(self,truck): pass
            def matrix(self,n): return [[0]*len(n) for _ in n],[[0]*len(n) for _ in n]
            def route(self,n): return {'geometry':[[s['lat'],s['lon']] for s in n],'distance_km':0,'duration_h':0}
        with self.assertRaises(InputError): optimize(self.payload(routing_mode='valhalla',capacity=200),solver=lambda *a:None,router_factory=Fake)
        r=optimize(self.payload(routing_mode='valhalla',capacity=200,simulation=True),solver=lambda *a:None,router_factory=Fake)
        self.assertEqual(len(r['trips']),1);self.assertTrue(r['simulation'])
    def test_real_modes(self):
        try: import ortools
        except ImportError: self.skipTest('OR-Tools indisponible')
        r=optimize(self.payload(compare=True,priority_mode='global'))
        self.assertEqual(len(r['comparison']),4)
        p=[s['priorite'] for t in r['trips'] for s in t['steps'] if not s['depot']]
        self.assertEqual(p,sorted(p));self.assertEqual(len(p),12)
        self.assertTrue(all(t['load']<=8 for t in r['trips']))
