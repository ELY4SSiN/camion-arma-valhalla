'use strict';
const $ = id => document.getElementById(id);
const fields = ['nom','tonnage','priorite','lat','lon'];
const params = ['capacity','speed','depot_lat','depot_lon','routing_mode','objective','height','width','length','weight','axle_load','axle_count'];
const colors = ['#146b9b','#9238ad','#da6817','#007e69','#bc3449','#4755bc','#7d6316'];
let rows = [], result = null, map = null, busy = false, selectedTrip = null, markers = new Map(), bounds = [];
const paramEl = k => $(k==='weight'?'truck_weight':k);
function updateMode(){const road=$('routing_mode').value==='valhalla';$('truck_options').hidden=!road;$('speed_options').hidden=road;$('simulation_note').hidden=!road||numeric($('capacity').value)<numeric($('truck_weight').value);}
const numeric = v => String(v).trim() === '' ? NaN : Number(String(v).replace(',','.'));
const fmt = (v,n=2) => Number(v).toLocaleString('fr-FR',{maximumFractionDigits:n,minimumFractionDigits:n});
function notice(msg='',error=false){$('notice').textContent=msg;$('notice').classList.toggle('error',error);}
async function api(url,opts){const r=await fetch(url,opts); let body;try{body=await r.json();}catch{throw Error('Réponse serveur invalide.');}if(!r.ok)throw Error(body.error||`Erreur ${r.status}`);return body;}
function showView(view){const isResult=view==='result'&&!!result;$('data_view').hidden=isResult;$('results').hidden=!isResult;$('tab_result').disabled=!result;$('tab_data').toggleAttribute('aria-current',!isResult);$('tab_result').toggleAttribute('aria-current',isResult);(isResult?$('tab_result'):$('tab_data')).setAttribute('aria-current','page');if(isResult){requestAnimationFrame(()=>{if(map)map.invalidateSize();});}}
function invalidate(){result=null;selectedTrip=null;if(map){map.remove();map=null;}showView('data');}
function stats(){const valid=rows.filter(r=>String(r.nom).trim()&&Number.isFinite(numeric(r.tonnage))&&numeric(r.tonnage)>=0&&Number.isFinite(numeric(r.lat))&&Math.abs(numeric(r.lat))<=90&&Number.isFinite(numeric(r.lon))&&Math.abs(numeric(r.lon))<=180&&[1,2].includes(numeric(r.priorite)));const weight=valid.reduce((a,r)=>a+numeric(r.tonnage),0), cap=numeric($('capacity').value);$('count').textContent=valid.length;$('weight').textContent=fmt(weight)+' t';$('mintrips').textContent=valid.length&&cap>=1?Math.max(1,Math.ceil(weight/cap)):'—';}
function cell(tr,txt){const td=document.createElement('td');td.textContent=txt;tr.append(td);return td;}
function renderRows(){const tbody=$('bins').tBodies[0];tbody.replaceChildren();rows.forEach((row,i)=>{const tr=document.createElement('tr');cell(tr,i+1);fields.forEach(key=>{const td=cell(tr,'');const input=document.createElement(key==='priorite'?'select':'input');input.setAttribute('aria-label',`${key}, ligne ${i+1}`);if(key==='priorite'){[1,2].forEach(n=>{const opt=document.createElement('option');opt.value=n;opt.textContent=n;input.append(opt);});}else{input.type='text';if(key!=='nom')input.inputMode='decimal';}input.value=row[key]??'';input.disabled=busy;input.addEventListener('input',()=>{row[key]=input.value;invalidate();stats();});td.append(input);});const td=cell(tr,'');const del=document.createElement('button');del.className='delete';del.type='button';del.textContent='×';del.setAttribute('aria-label',`Supprimer ligne ${i+1}`);del.disabled=busy;del.onclick=()=>{rows.splice(i,1);invalidate();renderRows();};td.append(del);tbody.append(tr);});stats();}
function setBusy(v){busy=v;document.querySelectorAll('aside input, aside select, aside button, #bins input, #bins select, #bins button, #add, #fill, #calculate, #sample').forEach(el=>el.disabled=v);$('calculate').textContent=v?'Traitement en cours…':'Calculer les tournées →';}
function blank(){return {nom:'',tonnage:0,priorite:2,lat:$('depot_lat').value,lon:$('depot_lon').value};}
async function reset(){setBusy(true);try{const data=await api('/api/example');rows=data.rows;params.forEach(k=>paramEl(k).value=data[k]);updateMode();$('file').value='';invalidate();notice('Données d’exemple chargées.');renderRows();}catch(e){notice(e.message,true);}finally{setBusy(false);}}
function csvValue(value){let s=String(value??'');if(typeof value==='string'&&/^[\s]*[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';}
function download(name,data){const blob=new Blob(['\ufeff'+data.map(row=>row.map(csvValue).join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function renderResults(){
 const r=result,road=r.distance_type==='valhalla';
 $('distance_label').textContent=road?'Distance routière':'Distance à vol d’oiseau';
 $('duration_label').textContent=road?'Durée de conduite':'Durée théorique';
 $('map_note').textContent=road?'Valhalla · poids lourd · Restrictions selon OpenStreetMap. Durée hors collecte, déchargement et trafic réel.':'Estimation à vol d’oiseau, sans réseau routier.';
 $('rtrips').textContent=r.trips.length;$('rdistance').textContent=fmt(r.distance_km)+' km';$('rweight').textContent=fmt(r.total_tonnage)+' t';$('rduration').textContent=fmt(r.duration_h)+' h';
 $('method').textContent=(r.method==='ortools'?'OR-Tools · recherche bornée':'Solution de secours · heuristique')+` · Minimum théorique : ${r.lower_bound} · Optimalité globale non garantie.`;
 selectedTrip=null;showView('result');drawTripCards();drawRoutes();window.scrollTo({top:0,behavior:'smooth'});
}
function drawTripCards(){
 const host=$('legend');host.replaceChildren();$('trip_count').textContent=`${result.trips.length} au total`;
 const all=document.createElement('button');all.className='trip-card';all.textContent='Toutes les tournées';all.setAttribute('aria-pressed',String(selectedTrip===null));all.onclick=()=>selectTrip(null);host.append(all);
 result.trips.forEach((t,i)=>{const color=colors[i%colors.length],button=document.createElement('button');button.className='trip-card';button.setAttribute('aria-pressed',String(selectedTrip===t.number));
 const name=document.createElement('span');name.className='trip-name';const dot=document.createElement('i');dot.style.background=color;name.append(dot,document.createTextNode(`Voyage ${t.number}`));
 const stats=document.createElement('span');stats.className='trip-stats';stats.textContent=`${fmt(t.distance_km)} km · ${fmt(t.duration_h)} h · ${t.steps.filter(s=>!s.depot).length} arrêts`;
 const bar=document.createElement('span');bar.className='trip-progress';const fill=document.createElement('b');const pct=100*t.load/result.capacity;fill.style.width=`${Math.max(0,Math.min(100,pct))}%`;fill.style.background=color;bar.append(fill);
 const load=document.createElement('span');load.className='trip-load';load.textContent=`${fmt(t.load)} / ${fmt(result.capacity)} t · ${fmt(pct,0)} %`;button.append(name,stats,bar,load);button.onclick=()=>selectTrip(t.number);host.append(button);});
}
function selectTrip(n){selectedTrip=n;drawTripCards();drawRoutes();}
function fitMap(){if(map&&bounds.length){map.invalidateSize();map.fitBounds(bounds,{padding:[28,28],maxZoom:15});}}
function drawRoutes(){
 const r=result,visible=r.trips.filter(t=>selectedTrip===null||t.number===selectedTrip),tbody=$('routes').tBodies[0];tbody.replaceChildren();markers.clear();bounds=[];if(map){map.remove();map=null;}$('map').replaceChildren();
 const canMap=typeof L!=='undefined';$('fit_map').disabled=!canMap;if(canMap){map=L.map('map');L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);}
 visible.forEach(t=>{const i=r.trips.indexOf(t),color=colors[i%colors.length];if(canMap)L.polyline(t.geometry,{color,weight:4,opacity:.88}).addTo(map);bounds.push(...t.geometry);
 t.steps.forEach((s,j)=>{const tr=document.createElement('tr');tr.className=j===0?'tripstart route-row':'route-row';tr.tabIndex=0;tr.dataset.step=`${t.number}:${j}`;
 cell(tr,t.number);cell(tr,j);cell(tr,s.depot?(j===0?'Dépôt · départ':'Dépôt · retour'):s.nom);const pr=cell(tr,'');if(s.depot)pr.textContent='—';else{const badge=document.createElement('span');badge.className='priority'+(s.priorite===1?' high':'');badge.textContent=s.priorite===1?'P1 · Haute':'P2';pr.append(badge);}cell(tr,fmt(s.tonnage,3));cell(tr,fmt(s.charge,3));cell(tr,s.lat).className='coord';cell(tr,s.lon).className='coord';tbody.append(tr);
 const xy=[s.lat,s.lon];bounds.push(xy);if(canMap){let marker;if(s.depot&&j!==0){marker=markers.get(`${t.number}:0`);}else{const node=document.createElement('span');node.className='step-marker'+(s.depot?' depot':s.priorite===1?' high':'');node.style.setProperty('--marker',color);node.textContent=s.depot?'D':j;marker=L.marker(xy,{icon:L.divIcon({className:'step-icon',html:node,iconSize:[25,25],iconAnchor:[12,12]})}).addTo(map);const popup=document.createElement('div');popup.textContent=s.depot?`Dépôt · Voyage ${t.number}`:`Voyage ${t.number} · Étape ${j} · ${s.nom} · P${s.priorite} · ${fmt(s.tonnage)} t`;marker.bindPopup(popup);marker.on('click',()=>highlightRow(tr,true));}markers.set(tr.dataset.step,marker);}
 const activate=()=>{highlightRow(tr,false);const marker=markers.get(tr.dataset.step);if(marker&&map){map.panTo(xy);marker.openPopup();}};tr.onclick=activate;tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();activate();}};
 });});
 if(canMap)fitMap();else offlineMap({...r,trips:visible});
}
function highlightRow(row,scroll){$('routes').querySelectorAll('.selected').forEach(x=>x.classList.remove('selected'));row.classList.add('selected');if(scroll){const container=$('routes').parentElement;container.scrollTop+=row.getBoundingClientRect().top-container.getBoundingClientRect().top-container.clientHeight/2;}}
$('tab_data').onclick=()=>showView('data');$('tab_result').onclick=()=>showView('result');
$('settings_toggle').onclick=()=>{const hide=!$('settings').hidden;$('settings').hidden=hide;$('layout').classList.toggle('collapsed',hide);$('settings_toggle').setAttribute('aria-expanded',String(!hide));requestAnimationFrame(()=>{if(map)map.invalidateSize();});};
$('fit_map').onclick=fitMap;$('show_coords').onchange=()=> $('routes').classList.toggle('show-coords',$('show_coords').checked);
$('add').onclick=()=>{if(rows.length>=200){notice('Maximum 200 lignes.',true);return;}rows.push(blank());invalidate();renderRows();};
$('fill').onclick=()=>{while(rows.length<100)rows.push(blank());invalidate();renderRows();};
$('reset').onclick=()=>{if(confirm('Remplacer les données actuelles par les données d’exemple ?'))reset();};
$('sample').onclick=()=>download('modele_bacs.csv',[fields,['Maarif',2.5,1,33.5869,-7.632]]);
params.forEach(k=>paramEl(k).addEventListener('input',()=>{updateMode();invalidate();stats();}));
$('import').onclick=async()=>{const file=$('file').files[0];if(!file){notice('Sélectionnez un fichier.',true);return;}const fd=new FormData();fd.append('file',file);setBusy(true);try{const data=await api('/api/import',{method:'POST',body:fd});rows=data.rows;invalidate();renderRows();notice(`${rows.length} bacs importés.`);}catch(e){notice(e.message,true);}finally{setBusy(false);}};
$('calculate').onclick=async()=>{invalidate();setBusy(true);notice($('routing_mode').value==='valhalla'?'Calcul du réseau routier et des tournées poids lourd…':'Recherche de tournées estimatives…');try{const payload={rows};params.forEach(k=>payload[k]=paramEl(k).value);result=await api('/api/optimize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});renderResults();notice('Calcul terminé.');}catch(e){notice(e.message,true);}finally{setBusy(false);}};
$('export').onclick=()=>{if(!result)return;const data=[['Voyage','Ordre','Lieu','Priorité','Tonnage (T)','Charge T cumulée','Lat','Lon','Moteur','Distance voyage (km)','Durée voyage (h)']];result.trips.forEach(t=>t.steps.forEach((s,i)=>data.push([t.number,i,s.nom,s.depot?'':s.priorite,s.tonnage,s.charge,s.lat,s.lon,result.distance_type,t.distance_km,t.duration_h])));download('itineraires_multi_voyages.csv',data);};
function offlineMap(r){
 const host=$('map');host.replaceChildren();const ns='http://www.w3.org/2000/svg';const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 800 440');svg.setAttribute('width','100%');svg.setAttribute('height','100%');
 const all=r.trips.flatMap(t=>[...t.geometry,...t.steps.map(s=>[s.lat,s.lon])]);let minLat=90,maxLat=-90,minLon=180,maxLon=-180;for(const [lat,lon] of all){minLat=Math.min(minLat,lat);maxLat=Math.max(maxLat,lat);minLon=Math.min(minLon,lon);maxLon=Math.max(maxLon,lon);}
 const cos=Math.max(.01,Math.cos((minLat+maxLat)/2*Math.PI/180));const scale=Math.min(740/Math.max(.00001,(maxLon-minLon)*cos),360/Math.max(.00001,maxLat-minLat));const project=([lat,lon])=>[400+(lon-(minLon+maxLon)/2)*cos*scale,215-(lat-(minLat+maxLat)/2)*scale];
 for(const [i,t] of r.trips.entries()){const color=colors[(t.number-1)%colors.length];const line=document.createElementNS(ns,'polyline');line.setAttribute('points',t.geometry.map(p=>project(p).join(',')).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke',color);line.setAttribute('stroke-width','3');svg.append(line);for(const [j,s] of t.steps.entries()){if(s.depot&&j!==0)continue;const c=document.createElementNS(ns,'circle'),[x,y]=project([s.lat,s.lon]);c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',s.depot?10:9);c.setAttribute('fill',s.depot?'#b52222':color);const title=document.createElementNS(ns,'title');title.textContent=s.nom;c.append(title);svg.append(c);const label=document.createElementNS(ns,'text');label.setAttribute('x',x);label.setAttribute('y',y+3.5);label.setAttribute('text-anchor','middle');label.setAttribute('font-size','10');label.setAttribute('font-weight','700');label.setAttribute('fill','white');label.textContent=s.depot?'D':j;svg.append(label);}}
 const label=document.createElementNS(ns,'text');label.setAttribute('x','20');label.setAttribute('y','425');label.setAttribute('font-size','12');label.textContent='Géométrie locale · fond cartographique indisponible';svg.append(label);host.append(svg);
}
reset();
