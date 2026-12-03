"""Capacity-constrained collection tours using Valhalla road costs or explicit estimates."""
import math
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from routing import Valhalla, TRUCK_DEFAULTS, TRUCK_RANGES

FIELDS = ('nom', 'tonnage', 'priorite', 'lat', 'lon')
MAX_BINS = 200
DEFAULTS = {'capacity': 14, 'speed': 25, 'depot_lat': 33.454679632627425, 'depot_lon': -7.5165075382799795, 'routing_mode': 'valhalla', 'objective': 'distance', **TRUCK_DEFAULTS}

class InputError(ValueError):
    pass

def number(value, label, low, high):
    try:
        if isinstance(value, bool): raise ValueError()
        n = float(str(value).strip().replace(',', '.'))
    except (ValueError, TypeError):
        raise InputError(f'{label} : nombre invalide.') from None
    if not math.isfinite(n) or not low <= n <= high:
        raise InputError(f'{label} : valeur attendue entre {low} et {high}.')
    return n

def kg(value, rounding):
    return int((Decimal(str(value)) * 1000).to_integral_value(rounding=rounding))

def validate_rows(rows):
    if not isinstance(rows, list) or len(rows) > MAX_BINS:
        raise InputError(f'Le tableau doit contenir au maximum {MAX_BINS} lignes.')
    clean = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict): raise InputError(f'Ligne {i} invalide.')
        name = str(row.get('nom') or '').strip()
        if not name:
            # Ignore only empty preparation rows; reject unnamed real loads.
            if str(row.get('tonnage') or '').strip() not in ('', '0', '0.0', '0,0', '0.00'):
                raise InputError(f'Ligne {i} : nom manquant.')
            continue
        if len(name) > 200: raise InputError(f'Ligne {i} : nom trop long.')
        p = number(row.get('priorite') if row.get('priorite') not in (None, '') else 2, f'Ligne {i}, priorité', 1, 2)
        if p not in (1, 2): raise InputError(f'Ligne {i} : priorité 1 ou 2 uniquement.')
        clean.append({'nom': name, 'tonnage': number(row.get('tonnage'), f'Ligne {i}, tonnage', 0, 200), 'priorite': int(p), 'lat': number(row.get('lat'), f'Ligne {i}, latitude', -90, 90), 'lon': number(row.get('lon'), f'Ligne {i}, longitude', -180, 180)})
    if not clean: raise InputError('Renseignez au moins un bac valide.')
    return clean

def example():
    return [dict(zip(FIELDS, row)) for row in [
        ('Maarif',2.5,1,33.5869,-7.6320),('Ain Diab',1.8,2,33.5917,-7.6780),('Sidi Moumen',3.2,1,33.6072,-7.5380),('Hay Hassani',2.1,2,33.5678,-7.6650),('Sidi Belyout',1.5,1,33.5950,-7.6180),('Anfa',2.8,2,33.6028,-7.6520),('Roches Noires',1.2,2,33.6055,-7.5980),('Mers Sultan',2.0,1,33.5886,-7.6230),('Derb Sultan',1.7,2,33.5805,-7.6350),('Oulfa',2.4,1,33.5462,-7.6520),('Sidi Maarouf',3.0,2,33.5350,-7.6410),('Californie',1.9,2,33.5450,-7.6210)]]

def distance(a, b):
    p, q = math.radians(a['lat']), math.radians(b['lat'])
    h = math.sin((q-p)/2)**2 + math.cos(p)*math.cos(q)*math.sin(math.radians(b['lon']-a['lon'])/2)**2
    return round(6371000 * 2 * math.asin(math.sqrt(max(0, min(1, h)))))

def initial_routes(nodes, demands, cap, matrix):
    bins, loads = [], []
    for i in sorted(range(1, len(nodes)), key=lambda i: -demands[i]):
        j = next((j for j, load in enumerate(loads) if load + demands[i] <= cap), None)
        if j is None:
            bins.append([i]); loads.append(demands[i])
        else:
            bins[j].append(i); loads[j] += demands[i]
    routes = []
    for group in bins:
        route, last = [], 0
        for priority in (1, 2):
            remaining = {i for i in group if nodes[i]['priorite'] == priority}
            while remaining:
                i = min(remaining, key=lambda i: (matrix[last][i], i))
                remaining.remove(i); route.append(i); last = i
        routes.append(route)
    return routes

def ortools_routes(nodes, demands, cap, matrix, seed, seconds=10):
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    n, vehicles = len(nodes), len(seed)
    manager = pywrapcp.RoutingIndexManager(n, vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)
    dist = routing.RegisterTransitCallback(lambda a,b: matrix[manager.IndexToNode(a)][manager.IndexToNode(b)])
    routing.SetArcCostEvaluatorOfAllVehicles(dist)
    # Lexicographic objective: fewer nonempty trips first, then distance.
    routing.SetFixedCostOfAllVehicles(1 + 2*n*max(map(max, matrix)))
    load = routing.RegisterUnaryTransitCallback(lambda a: demands[manager.IndexToNode(a)])
    routing.AddDimensionWithVehicleCapacity(load, 0, [cap]*vehicles, True, 'Load')
    # Once a secondary bin has been collected, no high-priority bin can follow on this trip.
    secondary = routing.RegisterUnaryTransitCallback(lambda a: int(nodes[manager.IndexToNode(a)]['priorite'] == 2))
    routing.AddDimension(secondary, 0, n, True, 'SecondaryCount')
    dimension = routing.GetDimensionOrDie('SecondaryCount')
    for i in range(1,n):
        if nodes[i]['priorite'] == 1:
            dimension.CumulVar(manager.NodeToIndex(i)).SetValue(0)
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromSeconds(seconds)
    routing.CloseModelWithParameters(params)
    assignment = routing.ReadAssignmentFromRoutes(seed, True)
    solution = routing.SolveFromAssignmentWithParameters(assignment, params) if assignment else routing.SolveWithParameters(params)
    if not solution: return None
    routes = []
    for v in range(vehicles):
        idx = routing.Start(v); route = []
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            if node: route.append(node)
            idx = solution.Value(routing.NextVar(idx))
        if route: routes.append(route)
    return routes

def optimize(payload, solver=ortools_routes, router_factory=Valhalla):
    if not isinstance(payload, dict): raise InputError('Objet JSON attendu.')
    rows = validate_rows(payload.get('rows'))
    capacity = number(payload.get('capacity'), 'Capacité', 1, 200)
    speed = number(payload.get('speed'), 'Vitesse', 10, 80)
    depot = {'nom':'Dépôt','tonnage':0.0,'priorite':1,'lat':number(payload.get('depot_lat'),'Latitude dépôt',-90,90),'lon':number(payload.get('depot_lon'),'Longitude dépôt',-180,180)}
    nodes = [depot] + rows
    # Round loads up and capacity down to kg so the numerical model cannot overload.
    demands = [kg(r['tonnage'], ROUND_CEILING) for r in nodes]
    cap = kg(capacity, ROUND_FLOOR)
    for i in range(1,len(nodes)):
        if demands[i] > cap: raise InputError(f"{nodes[i]['nom']} : charge supérieure à la capacité du camion (pas de collecte fractionnée).")
    mode = payload.get('routing_mode', 'valhalla')
    objective = payload.get('objective', 'distance')
    if mode not in ('valhalla','haversine') or objective not in ('distance','time'):
        raise InputError('Mode de routage ou objectif invalide.')
    router = None
    if mode == 'valhalla':
        truck = {key:number(payload.get(key, TRUCK_DEFAULTS[key]), key, *limits) for key,limits in TRUCK_RANGES.items()}
        if truck['axle_count'] != int(truck['axle_count']): raise InputError('Nombre d’essieux : entier attendu.')
        truck['axle_count'] = int(truck['axle_count'])
        #if truck['weight'] <= capacity: raise InputError('Le poids total en charge doit dépasser la charge utile.')
        router = router_factory(truck)
        matrix, time_matrix = router.matrix(nodes)
    else:
        matrix = [[distance(a,b) for b in nodes] for a in nodes]
        time_matrix = [[round(d * 3.6 / speed) for d in row] for row in matrix]
    cost_matrix = time_matrix if objective == 'time' else matrix
    seed = initial_routes(nodes, demands, cap, cost_matrix)
    found = solver(nodes, demands, cap, cost_matrix, seed)
    def valid(routes):
        return sorted(i for route in routes for i in route) == list(range(1,len(nodes))) and all(route and sum(demands[i] for i in route)<=cap and [nodes[i]['priorite'] for i in route] == sorted(nodes[i]['priorite'] for i in route) for route in routes)
    def score(routes):
        return len(routes), sum(cost_matrix[a][b] for route in routes for a,b in zip([0]+route,route+[0]))
    use_solver = bool(found and valid(found) and score(found)<=score(seed))
    routes = found if use_solver else seed
    # Trips with high priority work are executed first; priority is guaranteed within each trip only.
    routes = sorted(routes, key=lambda r: min(nodes[i]['priorite'] for i in r))
    output = []
    for v, route in enumerate(routes, 1):
        load = 0; steps = []; length = 0; last = 0
        for i in [0]+route+[0]:
            r = nodes[i]; length += matrix[last][i]; last = i
            load += demands[i]
            steps.append({**r,'depot':i==0,'charge':round(load/1000,3)})
        trip = {'number':v,'distance_km':length/1000,'load':round(sum(nodes[i]['tonnage'] for i in route),6),'steps':steps, 'duration_h':length/1000/speed, 'geometry':[[s['lat'],s['lon']] for s in steps]}
        if router:
            trip.update(router.route([nodes[i] for i in [0]+route+[0]]))
        output.append(trip)
    total_km = sum(r['distance_km'] for r in output)
    total_t = sum(r['tonnage'] for r in rows)
    return {'trips':output,'distance_km':round(total_km,3),'total_tonnage':round(total_t,6),'capacity':capacity,'duration_h':round(sum(r['duration_h'] for r in output),3),'lower_bound':max(1,math.ceil(sum(demands)/cap)), 'method':'ortools' if use_solver else 'heuristic', 'priority_scope':'per_trip','distance_type':mode, 'objective':objective, 'truck':truck if router else None}
