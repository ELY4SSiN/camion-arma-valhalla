import math
import unittest
from optimizer import DEFAULTS, InputError, example, optimize, distance

# Exercise the guaranteed feasible seed independently of optional runtime dependencies.
def fallback(*args): return None

def point(name, load, priority=2, lat=33.58, lon=-7.6):
    return dict(nom=name,tonnage=load,priorite=priority,lat=lat,lon=lon)

class OptimizerTests(unittest.TestCase):
    def run_case(self, rows, capacity=14, solver=fallback):
        return optimize({**DEFAULTS,'routing_mode':'haversine','capacity':capacity,'priority_mode':'strict','rows':rows}, solver=solver)
    def test_example(self):
        r=self.run_case(example()); self.assertAlmostEqual(r['total_tonnage'],26.1)
        self.assertEqual(sum(len(t['steps'])-2 for t in r['trips']),12)
        self.assertTrue(all(t['load']<=14 for t in r['trips']))
        self.assertAlmostEqual(r['distance_km'],sum(t['distance_km'] for t in r['trips']))
    def test_indivisible_loads(self):
        r=self.run_case([point(str(i),6) for i in range(3)],10)
        self.assertEqual(r['lower_bound'],2); self.assertEqual(len(r['trips']),3)
    def test_priority_and_depot(self):
        r=self.run_case([point('low',1),point('high',1,1)])
        s=r['trips'][0]['steps']; self.assertTrue(s[0]['depot'] and s[-1]['depot']); self.assertEqual([x['nom'] for x in s[1:-1]],['high','low'])
    def test_distance_without_penalty(self):
        p=point('secondary',1); r=self.run_case([p]); d=distance(p,{'lat':DEFAULTS['depot_lat'],'lon':DEFAULTS['depot_lon']}); self.assertAlmostEqual(r['distance_km'],2*d/1000)
    def test_invalid_input(self):
        for row in [point('x',-1),point('x',1,3),point('x',1,lat=100),point('x',float('nan')),point('x',15)]:
            with self.subTest(row=row), self.assertRaises(InputError): self.run_case([row])
    def test_blank_and_decimal(self):
        r=self.run_case([point('',0),point('a','2,5')]); self.assertEqual(r['total_tonnage'],2.5)
    def test_safe_rounding(self):
        r=self.run_case([point('a',0.5001),point('b',0.4999)],1); self.assertEqual(len(r['trips']),2)
    def test_bad_solver_falls_back(self):
        r=self.run_case([point('a',1),point('b',1)],solver=lambda *a:[[1,1]]); self.assertEqual(r['method'],'heuristic')
    def test_real_solver(self):
        try: import ortools
        except ImportError: self.skipTest('OR-Tools not installed in test environment')
        r=optimize({**DEFAULTS,'routing_mode':'haversine','rows':example()}); self.assertEqual(r['method'],'ortools'); self.assertEqual(len(r['trips']),2)
        self.assertTrue(all(t['load']<=14 for t in r['trips']))

if __name__=='__main__': unittest.main()
