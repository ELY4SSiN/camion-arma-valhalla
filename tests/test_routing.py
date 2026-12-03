import unittest
from unittest.mock import patch
from routing import Valhalla, RoutingError, TRUCK_DEFAULTS, decode_polyline6
from optimizer import DEFAULTS, optimize

def encode(points):
    out=[]; prev=[0,0]
    for p in points:
        for i,coord in enumerate(p):
            value=round(coord*1e6); delta=value-prev[i]; prev[i]=value
            v=~(delta<<1) if delta<0 else delta<<1
            while v>=32:
                out.append(chr(((v&31)|32)+63)); v>>=5
            out.append(chr(v+63))
    return ''.join(out)

def node(name,lat,lon): return dict(nom=name,lat=lat,lon=lon,tonnage=1,priorite=2)

class RoutingTests(unittest.TestCase):
    def test_polyline(self):
        points=[[33.45,-7.51],[33.451234,-7.512345],[33.45,-7.51]]
        self.assertEqual(decode_polyline6(encode(points)),points)
        with self.assertRaises(RoutingError): decode_polyline6('_')
    def test_directed_matrix_and_chunks(self):
        v=Valhalla(TRUCK_DEFAULTS); nodes=[node('A',1,2),node('B',2,3),node('C',3,4)]
        def request(endpoint,p):
            self.assertEqual(endpoint,'sources_to_targets');self.assertEqual(p['costing'],'truck')
            return {'units':'kilometers','sources_to_targets':[[{'from_index':i,'to_index':j,'distance':a['lat']*10+b['lat'],'time':a['lat']*100+b['lat']} for j,b in enumerate(p['targets'])] for i,a in enumerate(p['sources'])]}
        with patch.object(v,'request',side_effect=request) as call:
            d,t=v.matrix(nodes,block=2);self.assertEqual(call.call_count,4)
        self.assertEqual(d[0][1],12000);self.assertEqual(d[1][0],21000);self.assertEqual(t[2][1],302)
    def test_unreachable(self):
        v=Valhalla(TRUCK_DEFAULTS)
        with patch.object(v,'request',return_value={'sources_to_targets':[[{'distance':None,'time':None}]]}):
            with self.assertRaises(RoutingError): v.matrix([node('A',1,2)])
    def test_route_chunk_geometry(self):
        v=Valhalla(TRUCK_DEFAULTS);nodes=[node('A',1,2),node('B',2,3),node('C',3,4),node('D',4,5)]
        def request(endpoint,p):
            self.assertEqual(endpoint,'route');loc=p['locations'];self.assertEqual(p['costing_options']['truck'],TRUCK_DEFAULTS)
            return {'trip':{'status':0,'units':'kilometers','summary':{'length':len(loc)-1,'time':60*(len(loc)-1)},'legs':[{'shape':encode([[a['lat'],a['lon']],[b['lat'],b['lon']]])} for a,b in zip(loc,loc[1:])]}}
        with patch.object(v,'request',side_effect=request): r=v.route(nodes,block=3)
        self.assertEqual(r['geometry'],[[1,2],[2,3],[3,4],[4,5]]);self.assertEqual(r['distance_km'],3)
    def test_optimizer_uses_road_cost_and_summary(self):
        class Fake:
            def __init__(self,truck): pass
            def matrix(self,n): return [[0,4000],[6000,0]],[[0,30],[50,0]]
            def route(self,n): return {'geometry':[[1,2],[1.5,2.5],[2,3],[1,2]],'distance_km':11,'duration_h':.5}
        def solver(nodes,demands,cap,matrix,seed):
            self.assertEqual(matrix,[[0,30],[50,0]]);return seed
        r=optimize({**DEFAULTS,'rows':[node('B',2,3)],'objective':'time'},solver=solver,router_factory=Fake)
        self.assertEqual(r['distance_type'],'valhalla');self.assertEqual(r['distance_km'],11);self.assertEqual(r['duration_h'],.5)
        self.assertEqual(len(r['trips'][0]['geometry']),4)
    def test_no_silent_fallback(self):
        class Bad:
            def __init__(self,truck): pass
            def matrix(self,n): raise RoutingError('offline')
        with self.assertRaises(RoutingError): optimize({**DEFAULTS,'rows':[node('B',2,3)]},router_factory=Bad)
