"""Capacity-constrained collection tours using Valhalla road costs or explicit estimates."""
import math
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from routing import Valhalla, TRUCK_DEFAULTS, TRUCK_RANGES

FIELDS = ('nom', 'tonnage', 'priorite', 'lat', 'lon')
MAX_BINS = 200
DEFAULTS = {'capacity': 14, 'speed': 25, 'depot_lat': 33.454679632627425, 'depot_lon': -7.5165075382799795, 'routing_mode': 'valhalla', 'objective': 'distance', 'priority_mode': 'weighted', 'priority_weight': 5, 'delay_percent': 10, 'collection_min': 5, 'unload_min': 15, 'simulation': False, **TRUCK_DEFAULTS}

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

PRIORITY_MODES = ('none', 'weighted', 'strict', 'global')


def initial_routes(nodes, demands, cap, matrix, mode='strict', weight=5):
    bins, loads = [], []
    if mode == 'global':
        # Ordered next-fit: a single boundary between P1 and P2, including across trips.
        order = sorted(range(1, len(nodes)), key=lambda i: (nodes[i]['priorite'], -demands[i], i))
        for i in order:
            if not bins or loads[-1] + demands[i] > cap:
                bins.append([]); loads.append(0)
            bins[-1].append(i); loads[-1] += demands[i]
    else:
        for i in sorted(range(1, len(nodes)), key=lambda i: -demands[i]):
            j = next((j for j, load in enumerate(loads) if load + demands[i] <= cap), None)
            if j is None:
                bins.append([i]); loads.append(demands[i])
            else:
                bins[j].append(i); loads[j] += demands[i]
    routes = []
    for group in bins:
        route, last = [], 0
        for priority in ((1, 2) if mode in ('strict','global') else (None,)):
            remaining = {i for i in group if priority is None or nodes[i]['priorite'] == priority}
            while remaining:
                i = min(remaining, key=lambda i: (matrix[last][i] / (weight if mode == 'weighted' and nodes[i]['priorite']==1 else 1), i))
                remaining.remove(i); route.append(i); last = i
        routes.append(route)
    if mode == 'strict': routes.sort(key=lambda r: min(nodes[i]['priorite'] for i in r))
    return routes


def ortools_routes(nodes, demands, cap, matrix, seed, seconds=10, *, mode='strict', times=None, service=0, unload=0, weight=5, delay_percent=10, objective='distance'):
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    n, vehicles = len(nodes), len(seed)
    manager = pywrapcp.RoutingIndexManager(n, vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)
    travel = objective_matrix(matrix, objective, mode, n)
    dist = routing.RegisterTransitCallback(lambda a,b: travel[manager.IndexToNode(a)][manager.IndexToNode(b)])
    routing.SetArcCostEvaluatorOfAllVehicles(dist)
    horizon = (2*n+1)*(max(map(max,times or matrix))+service+unload+1)
    # Larger than any feasible secondary objective; minimize nonempty trips first.
    routing.SetFixedCostOfAllVehicles(1 + 2*n*max(map(max, travel)) + n*weight*delay_percent*horizon)
    load = routing.RegisterUnaryTransitCallback(lambda a: demands[manager.IndexToNode(a)])
    routing.AddDimensionWithVehicleCapacity(load, 0, [cap]*vehicles, True, 'Load')
    if mode in ('strict','global'):
        secondary = routing.RegisterUnaryTransitCallback(lambda a: int(nodes[manager.IndexToNode(a)]['priorite'] == 2))
        routing.AddDimension(secondary, 0, n, True, 'SecondaryCount')
        dimension = routing.GetDimensionOrDie('SecondaryCount')
        for i in range(1,n):
            if nodes[i]['priorite'] == 1: dimension.CumulVar(manager.NodeToIndex(i)).SetValue(0)
    cp = routing.solver()
    if mode == 'global':
        pivot = cp.IntVar(0, vehicles-1, 'priority_boundary')
        for i in range(1,n):
            v = routing.VehicleVar(manager.NodeToIndex(i))
            cp.Add(v <= pivot if nodes[i]['priorite']==1 else v >= pivot)
    if mode == 'weighted':
        times = times or matrix
        def elapsed(a,b):
            i,j = manager.IndexToNode(a), manager.IndexToNode(b)
            return times[i][j] + (service if i else 0)
        transit = routing.RegisterTransitCallback(elapsed)
        routing.AddDimension(transit, 0, horizon, False, 'Elapsed')
        clock = routing.GetDimensionOrDie('Elapsed')
        clock.CumulVar(routing.Start(0)).SetValue(0)
        for v in range(1,vehicles):
            prev = v-1
            used = cp.IsDifferentCstVar(routing.NextVar(routing.Start(prev)), routing.End(prev))
            cp.Add(clock.CumulVar(routing.Start(v)) == clock.CumulVar(routing.End(prev)) + unload*used)
        for i in range(1,n):
            w = weight if nodes[i]['priorite']==1 else 1
            # Arrival time, measured from first departure across consecutive trips.
            clock.SetCumulVarSoftUpperBound(manager.NodeToIndex(i), 0, delay_percent*w)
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


def objective_matrix(matrix, objective, mode, n):
    if mode != 'weighted': return matrix
    # Distance objective uses a fixed 25 km/h equivalent, not a driving-time estimate.
    return [[(round(x*3.6/25) if objective=='distance' else x)*100*max(1,n-1) for x in row] for row in matrix]


def schedule(routes, nodes, matrix, times, service, unload):
    elapsed = driving = meters = 0
    arrivals = {}; by_trip = []
    for route in routes:
        start = elapsed; last=0; steps=[(0,elapsed,elapsed,0,0)]
        for i in route+[0]:
            leg_t=times[last][i]; leg_d=matrix[last][i]
            elapsed+=leg_t; driving+=leg_t; meters+=leg_d
            arrival=elapsed
            if i: arrivals[i]=arrival; elapsed+=service
            else: elapsed+=unload
            steps.append((i,arrival,elapsed,leg_t,leg_d));last=i
        by_trip.append((start,elapsed,steps))
    p1=[arrivals[i] for i in arrivals if nodes[i]['priorite']==1]
    return {'matrix_distance_km':round(meters/1000,3),'matrix_driving_h':round(driving/3600,4),'operation_h':round(elapsed/3600,4),'p1_mean_min':round(sum(p1)/len(p1)/60,2) if p1 else None,'p1_last_min':round(max(p1)/60,2) if p1 else None,'arrivals':arrivals,'by_trip':by_trip}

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
        if truck['weight'] <= capacity and payload.get('simulation') is not True: raise InputError('Le poids total en charge doit dépasser la charge utile.')
        router = router_factory(truck)
        matrix, time_matrix = router.matrix(nodes)
    else:
        matrix = [[distance(a,b) for b in nodes] for a in nodes]
        time_matrix = [[round(d * 3.6 / speed) for d in row] for row in matrix]
    priority = payload.get('priority_mode','strict')
    if priority not in PRIORITY_MODES: raise InputError('Stratégie de priorité invalide.')
    weight = int(number(payload.get('priority_weight',5),'Poids P1',1,10))
    delay = int(number(payload.get('delay_percent',10),'Pondération du délai (%)',0,100))
    service = round(number(payload.get('collection_min',5),'Collecte (min)',0,120)*60)
    unload = round(number(payload.get('unload_min',15),'Déchargement (min)',0,180)*60)
    compare = payload.get('compare') is True
    cost_matrix = time_matrix if objective == 'time' else matrix
    def solve_mode(p):
        seed = initial_routes(nodes, demands, cap, cost_matrix, p, weight)
        kwargs=dict(mode=p,times=time_matrix,service=service,unload=unload,weight=weight,delay_percent=delay,objective=objective,seconds=4 if compare else 10)
        found = solver(nodes, demands, cap, cost_matrix, seed, **kwargs) if solver is ortools_routes else solver(nodes,demands,cap,cost_matrix,seed)
        def valid(routes):
            if not routes or sorted(i for route in routes for i in route)!=list(range(1,len(nodes))): return False
            if not all(route and sum(demands[i] for i in route)<=cap for route in routes): return False
            groups=[[nodes[i]['priorite'] for i in route] for route in routes]
            if p in ('strict','global') and any(g!=sorted(g) for g in groups): return False
            flat=[x for g in groups for x in g]
            return p!='global' or flat==sorted(flat)
        costs=objective_matrix(cost_matrix,objective,p,len(nodes))
        def score(routes):
            cost=sum(costs[a][b] for route in routes for a,b in zip([0]+route,route+[0]))
            if p=='weighted':
                sc=schedule(routes,nodes,matrix,time_matrix,service,unload)
                cost+=delay*sum((weight if nodes[i]['priorite']==1 else 1)*t for i,t in sc['arrivals'].items())
            return len(routes),cost
        use_solver=bool(found and valid(found) and score(found)<=score(seed))
        routes=found if use_solver else seed
        if p=='strict': routes=sorted(routes,key=lambda r:min(nodes[i]['priorite'] for i in r))
        sc=schedule(routes,nodes,matrix,time_matrix,service,unload)
        metrics={k:v for k,v in sc.items() if k not in ('arrivals','by_trip')}
        return routes,sc,dict(metrics,priority_mode=p,trip_count=len(routes),method='ortools' if use_solver else 'heuristic')
    plans={p:solve_mode(p) for p in (PRIORITY_MODES if compare else (priority,))}
    routes,sc,metrics=plans[priority]
    output=[]
    for v,(route,(start,end,timing)) in enumerate(zip(routes,sc['by_trip']),1):
        load=0;steps=[];length=0;drive=0
        for i,arrival,departure,leg_t,leg_d in timing:
            load+=demands[i];length+=leg_d;drive+=leg_t
            steps.append({**nodes[i],'depot':i==0,'charge':round(load/1000,3),'arrival_min':round(arrival/60,2),'departure_min':round(departure/60,2),'leg_min':round(leg_t/60,2),'leg_km':round(leg_d/1000,3)})
        trip={'number':v,'distance_km':length/1000,'load':round(sum(nodes[i]['tonnage'] for i in route),6),'steps':steps,'duration_h':drive/3600,'operation_h':round((end-start)/3600,4),'geometry':[[s['lat'],s['lon']] for s in steps]}
        if router: trip.update(router.route([nodes[i] for i in [0]+route+[0]]))
        output.append(trip)
    return {'trips':output,'distance_km':round(sum(r['distance_km'] for r in output),3),'total_tonnage':round(sum(r['tonnage'] for r in rows),6),'capacity':capacity,'duration_h':round(sum(r['duration_h'] for r in output),3),'lower_bound':max(1,math.ceil(sum(demands)/cap)),'method':metrics['method'],'priority_scope':{'none':'none','weighted':'weighted','strict':'per_trip','global':'global'}[priority],'priority_mode':priority,'distance_type':mode,'objective':objective,'truck':truck if router else None,'simulation':payload.get('simulation') is True,'schedule':metrics,'comparison':[p[2] for p in plans.values()] if compare else [],'collection_min':service/60,'unload_min':unload/60,'priority_weight':weight,'delay_percent':delay}
