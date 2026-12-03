"""Private Valhalla client; never silently substitutes geodesic distances."""
import json
import math
import os
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

class RoutingError(RuntimeError):
    pass

TRUCK_DEFAULTS = {'height': 3.6, 'width': 2.55, 'length': 9.5, 'weight': 26, 'axle_load': 10, 'axle_count': 3}
TRUCK_RANGES = {'height': (1, 10), 'width': (1, 6), 'length': (2, 40), 'weight': (1, 100), 'axle_load': (1, 40), 'axle_count': (2, 12)}

def decode_polyline6(shape):
    if not isinstance(shape, str) or not shape:
        raise RoutingError('Valhalla : géométrie manquante.')
    i = lat = lon = 0
    result = []
    while i < len(shape):
        values = []
        for _ in range(2):
            shift = value = 0
            while True:
                if i >= len(shape) or shift > 35:
                    raise RoutingError('Valhalla : géométrie invalide.')
                b = ord(shape[i]) - 63; i += 1
                if not 0 <= b <= 63:
                    raise RoutingError('Valhalla : géométrie invalide.')
                value |= (b & 31) << shift
                shift += 5
                if b < 32: break
            values.append(~(value >> 1) if value & 1 else value >> 1)
        lat += values[0]; lon += values[1]
        if abs(lat) > 90_000_000 or abs(lon) > 180_000_000:
            raise RoutingError('Valhalla : coordonnées de géométrie invalides.')
        result.append([lat / 1e6, lon / 1e6])
    return result

def nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value) or value < 0:
        raise RoutingError('Valhalla : trajet introuvable ou réponse de distance/durée invalide.')
    return value

class Valhalla:
    def __init__(self, truck, url=None, deadline_seconds=150):
        self.url = (url or os.environ.get('VALHALLA_URL', 'http://127.0.0.1:8002')).rstrip('/')
        self.truck = truck
        self.deadline = time.monotonic() + deadline_seconds

    def request(self, endpoint, payload):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise RoutingError('Valhalla : délai global dépassé. Réduisez le nombre de bacs.')
        req = Request(self.url + '/' + endpoint, data=json.dumps(payload, allow_nan=False).encode(), headers={'Content-Type':'application/json','Accept':'application/json'}, method='POST')
        try:
            with urlopen(req, timeout=min(30, remaining)) as response:
                raw = response.read(32*1024*1024 + 1)
            if len(raw) > 32*1024*1024:
                raise RoutingError('Valhalla : réponse trop volumineuse.')
            result = json.loads(raw)
        except HTTPError as e:
            try: detail = json.loads(e.read(8192)).get('error', '')
            except Exception: detail = ''
            raise RoutingError(f'Valhalla HTTP {e.code} : {str(detail)[:300] or "vérifiez la couverture et les limites du moteur."}') from None
        except (URLError, OSError, ValueError):
            raise RoutingError('Valhalla indisponible. Démarrez le service et attendez la fin de la construction du réseau routier.') from None
        if not isinstance(result, dict) or result.get('error'):
            raise RoutingError('Valhalla : réponse de routage invalide.')
        return result

    def base(self):
        return {'costing':'truck', 'costing_options':{'truck':self.truck}, 'units':'kilometers'}

    @staticmethod
    def locations(nodes):
        return [{'lat':n['lat'], 'lon':n['lon'], 'type':'break'} for n in nodes]

    def matrix(self, nodes, block=20):
        loc = self.locations(nodes); n = len(loc)
        meters = [[0]*n for _ in range(n)]
        seconds = [[0]*n for _ in range(n)]
        for a in range(0,n,block):
            for b in range(0,n,block):
                src, dst = loc[a:a+block], loc[b:b+block]
                response = self.request('sources_to_targets', {**self.base(), 'sources':src,'targets':dst,'verbose':True})
                try:
                    if response.get('units','kilometers') != 'kilometers': raise ValueError()
                    table = response['sources_to_targets']
                    if len(table) != len(src) or any(len(row)!=len(dst) for row in table): raise ValueError()
                    for i,row in enumerate(table):
                        for j,cell in enumerate(row):
                            if cell.get('from_index',i)!=i or cell.get('to_index',j)!=j: raise ValueError()
                            try:
                                meters[a+i][b+j] = round(nonnegative(cell['distance'])*1000)
                                seconds[a+i][b+j] = round(nonnegative(cell['time']))
                            except RoutingError:
                                raise RoutingError(f"Valhalla : trajet poids lourd introuvable entre {nodes[a+i]['nom']} et {nodes[b+j]['nom']}. Vérifiez les coordonnées et restrictions.") from None
                except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                    raise RoutingError('Valhalla : format de matrice inattendu.') from None
        return meters, seconds

    def route(self, nodes, block=15):
        loc = self.locations(nodes); geometry = []; km = duration = 0.0
        # Overlapping chunks preserve every stop while respecting server location limits.
        for a in range(0, len(loc)-1, block-1):
            chunk = loc[a:a+block]
            response = self.request('route',{**self.base(),'locations':chunk,'shape_format':'polyline6','directions_type':'none'})
            try:
                trip = response['trip']
                if trip.get('status',0) != 0 or trip.get('units','kilometers') != 'kilometers': raise ValueError()
                legs = trip['legs']
                if len(legs)!=len(chunk)-1: raise ValueError()
                km += nonnegative(trip['summary']['length']); duration += nonnegative(trip['summary']['time'])
                for leg in legs:
                    points = decode_polyline6(leg['shape'])
                    geometry.extend(points[1:] if geometry and geometry[-1]==points[0] else points)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError):
                raise RoutingError('Valhalla : format de tournée inattendu.') from None
        if not geometry: raise RoutingError('Valhalla : géométrie de tournée vide.')
        return {'geometry':geometry,'distance_km':round(km,3),'duration_h':round(duration/3600,4)}
