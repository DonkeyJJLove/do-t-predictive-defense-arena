/* Offline orthographic software-3D view. Geometry copied exactly from
 * specs/geometry_profile.json, profile truncated-octahedron-14.
 * Camera/layout transforms never mutate the project or grant semantic meaning.
 * Explicit object edits are committed through the host undo/draft callbacks. */

export const FACE_IDS = Object.freeze([
  'identity', 'contract', 'boundary', 'provenance', 'lifecycle', 'observability',
  'input', 'output', 'context', 'knowledge', 'cognition', 'composition', 'routing', 'evolution'
]);

const vertices = [
  [-2,-1,0],[-2,0,-1],[-2,0,1],[-2,1,0],[-1,-2,0],[-1,0,-2],
  [-1,0,2],[-1,2,0],[0,-2,-1],[0,-2,1],[0,-1,-2],[0,-1,2],
  [0,1,-2],[0,1,2],[0,2,-1],[0,2,1],[1,-2,0],[1,0,-2],
  [1,0,2],[1,2,0],[2,-1,0],[2,0,-1],[2,0,1],[2,1,0]
];
const faceData = [
  [[1,0,0],2,[22,20,21,23]], [[-1,0,0],2,[1,0,2,3]],
  [[0,1,0],2,[14,7,15,19]], [[0,-1,0],2,[9,4,8,16]],
  [[0,0,1],2,[13,6,11,18]], [[0,0,-1],2,[10,5,12,17]],
  [[-1,-1,-1],3,[8,4,0,1,5,10]], [[1,1,1],3,[19,15,13,18,22,23]],
  [[-1,-1,1],3,[6,2,0,4,9,11]], [[1,1,-1],3,[21,17,12,14,19,23]],
  [[-1,1,-1],3,[12,5,1,3,7,14]], [[1,-1,1],3,[18,11,9,16,20,22]],
  [[-1,1,1],3,[7,3,2,6,13,15]], [[1,-1,-1],3,[20,16,8,10,17,21]]
];
const faces = faceData.map(([normal, offset, ids], i) => Object.freeze({
  face_id: FACE_IDS[i], normal: Object.freeze(normal), offset,
  vertices: Object.freeze(ids), shape: i < 6 ? 'square' : 'hexagon',
  centroid: Object.freeze([0,1,2].map(k => ids.reduce((s,j) => s + vertices[j][k], 0) / ids.length))
}));
export const GEOMETRY = Object.freeze({
  profile: 'truncated-octahedron-14',
  vertices: Object.freeze(vertices.map(v => Object.freeze(v))), faces: Object.freeze(faces)
});

const FACE_LABELS = {
  identity:'Tożsamość', contract:'Kontrakt', boundary:'Granica', provenance:'Pochodzenie',
  lifecycle:'Cykl życia', observability:'Obserwowalność', input:'Wejście', output:'Wyjście',
  context:'Kontekst', knowledge:'Wiedza', cognition:'Poznanie', composition:'Kompozycja',
  routing:'Routing', evolution:'Ewolucja'
};
const COLORS = {
  application:'#5fd4ed', composition:'#6aa9ed', repository:'#6ba4db', role:'#a58ae8',
  component:'#5fbdb0', broker:'#e8b46d', factory:'#df9572', specification:'#9d9de5',
  candidate:'#d4a264', instance:'#6fbd91', evidence:'#93b8a2', hypothesis:'#c091bd',
  document:'#94a6c4', contract:'#8b9edf', code:'#6bbabf', model:'#c08be4'
};
const C = { background:'#0b1220', grid:'#26344a', text:'#e3edf9', muted:'#8c9cb3',
  selected:'#67e8f9', face:'#ffb469', edge:'#758aa6', aggregate:'#b5a0ef', context:'#8b9bb3', outline:'#101d30' };
const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
const finite = (n, fallback = 0) => typeof n === 'number' && Number.isFinite(n) ? n : fallback;
const add = (a,b) => a.map((n,i) => n + b[i]);
const sub = (a,b) => a.map((n,i) => n - b[i]);
const mul = (v,s) => v.map(n => n*s);
const dot = (a,b) => a.reduce((n,v,i) => n+v*b[i],0);
const length = v => Math.hypot(...v);
const normalized = v => mul(v,1/(length(v)||1));
const mean = vs => [0,1,2].map(k => vs.reduce((s,v) => s+v[k],0)/vs.length);
const validPosition = p => Array.isArray(p) && p.length === 3 && p.every(v => typeof v === 'number' && Number.isFinite(v));
const pointInPolygon = (x,y,points) => {
  let inside = false;
  for (let i=0,j=points.length-1;i<points.length;j=i++) {
    const a=points[i], b=points[j];
    if ((a.y>y)!==(b.y>y) && x < (b.x-a.x)*(y-a.y)/(b.y-a.y)+a.x) inside=!inside;
  }
  return inside;
};
const segmentDistance = (p,a,b) => {
  const dx=b.x-a.x,dy=b.y-a.y;
  const t=clamp(((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy||1),0,1);
  return Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy);
};
const shade = (hex, factor) => {
  const n=parseInt(hex.slice(1),16);
  return `rgb(${[n>>16,(n>>8)&255,n&255].map(v => Math.round(clamp(v*factor,0,255))).join(',')})`;
};
const sameSelection = (a,b) => !!a && !!b && a.type===b.type && a.id===b.id && a.face===b.face;
const selectedArtifact = (selection,id) => !!selection && ['artifact','face'].includes(selection.type) && selection.id===id;
const contextArtifact = artifact => !!artifact?.metadata?.navigation_context || ['ancestor','context_boundary'].includes(artifact?.metadata?.navigation_role);
const aggregateRelation = relation => !!relation?.metadata?.navigation_aggregate || relation?.metadata?.navigation_projection==='AGGREGATED_SOURCE_RELATIONS';
const relationCount = relation => Math.max(1, finite(relation?.metadata?.source_relation_count, relation?.metadata?.source_relation_ids?.length||1));
const relationLabel = relation => `${aggregateRelation(relation)?'Σ ':''}${String(relation?.name||relation?.kind||'Relacja')}`;
const childCount = (artifact, loaded) => Math.max(0, finite(artifact?.metadata?.navigation?.child_count, finite(artifact?.metadata?.navigation_child_count, loaded)));

// Object orientation is a view property; face IDs and contract identities remain
// stable. Euler angles are degrees, applied X -> Y -> Z in model coordinates.
export function rotateViewVector(vector, degrees=[0,0,0], inverse=false) {
  let v=vector.slice();
  for(const axis of inverse?[2,1,0]:[0,1,2]) {
    const a=finite(degrees?.[axis])*Math.PI/180*(inverse?-1:1),c=Math.cos(a),s=Math.sin(a);
    const [x,y,z]=v;
    v=axis===0?[x,y*c-z*s,y*s+z*c]:axis===1?[x*c+z*s,y,-x*s+z*c]:[x*c-y*s,x*s+y*c,z];
  }
  return v;
}
export const VIEW_PRESETS=Object.freeze({
  iso:[-.58,.48],front:[0,0],back:[Math.PI,0],left:[-Math.PI/2,0],
  right:[Math.PI/2,0],top:[0,Math.PI/2],bottom:[0,-Math.PI/2]
});

// Invert the actual orthographic projection. A camera-aligned axis has no
// usable screen displacement; guessing its depth caused unexpected jumps.
export function projectedAxisDelta(dx,dy,axis,basis,scale) {
  const index=['x','y','z'].indexOf(axis);
  if(index<0||!Number.isFinite(scale)||scale<=0)return null;
  const sx=basis.right[index],sy=-basis.up[index],den=sx*sx+sy*sy;
  return den>.01?(dx*sx+dy*sy)/den/scale:null;
}
export function projectedRotationAngle(dx,dy,axis,basis) {
  const index=['x','y','z'].indexOf(axis),u=(index+1)%3,v=(index+2)%3;
  if(index<0)return null;
  const a=basis.right[u],b=basis.right[v],c=-basis.up[u],d=-basis.up[v],det=a*d-b*c;
  if(Math.abs(det)<.08)return null;
  return Math.atan2((a*dy-c*dx)/det,(d*dx-b*dy)/det);
}


export class CanvasScene {
  constructor(canvas, callbacks = {}) {
    // Read the shared presentation palette once per renderer. Artifact/axis
    // colors remain domain data; no theme operation changes geometry.
    const doc=canvas?.ownerDocument,style=doc?.defaultView?.getComputedStyle?.(doc.documentElement);
    if(style)for(const [key,token] of Object.entries({background:'canvas',grid:'line',text:'text',muted:'muted',selected:'accent',outline:'inset'})){
      const value=style.getPropertyValue('--lion-'+token).trim();if(/^#[0-9a-f]{6}$/i.test(value))C[key]=value;
    }
    if (!canvas || typeof canvas.getContext !== 'function') throw new TypeError('CanvasScene wymaga canvas.');
    this.canvas=canvas;
    this.ctx=canvas.getContext('2d');
    if (!this.ctx) throw new Error('Przeglądarka nie udostępnia Canvas 2D.');
    this.callbacks=callbacks;
    this.project={artifacts:[],relations:[]}; this.scopeId=null; this.selection=null; this.filters={};
    this.artifacts=[]; this.relations=[]; this.nodes=new Map(); this.hits=[]; this.labelHits=[];
    this.yaw=-0.58; this.pitch=0.48; this.scale=42; this.target=[0,0,0];
    this.mode='orbit'; this.hover=null; this.pointer=null; this.preview=null;
    this.viewMode='model';this.isolatedRelationId=null;this.showGrid=true;this.showLabels=true;
    this.transformOptions={axis:'screen',snap:true,translationStep:1,rotationStep:15,scaleStep:.1};
    this.width=1; this.height=1; this.frame=null; this.disposed=false;
    this.fitted=false; this.viewport=null; this.roll=0; this.simulationCamera=null; this.simulationFollow=true;
    this.presentationProfile='SPATIAL';this.displayPositions=new Map();this.presentationInsets=null;this.annotationPresenter=null;
    this.events=[];
    canvas.style.touchAction='none'; canvas.style.userSelect='none';
    canvas.tabIndex=canvas.tabIndex >= 0 ? canvas.tabIndex : 0;
    canvas.setAttribute('role','img');
    canvas.setAttribute('aria-label','Przestrzeń artefaktów 3D. Przeciągnij tło, aby obrócić. Shift i przeciąganie przesuwa widok. Kółko zmienia skalę. Kliknij ścianę lub relację. Dwuklik otwiera wnętrze. Home dopasowuje zakres, F przybliża zaznaczenie. G przesuwa obiekt, R obraca, S zmienia rozmiar, O orbita, P przesuwanie kamery. X, Y i Z ograniczają oś. Escape anuluje przeciąganie.');
    this.listen(canvas,'pointerdown',e=>this.pointerDown(e));
    this.listen(canvas,'pointermove',e=>this.pointerMove(e));
    this.listen(canvas,'pointerup',e=>this.pointerUp(e));
    this.listen(canvas,'pointercancel',e=>this.pointerCancel(e));
    this.listen(canvas,'lostpointercapture',e=>{ if(this.pointer && this.pointer.id===e.pointerId) this.pointerCancel(e); });
    this.listen(canvas,'pointerleave',()=>{ if(!this.pointer){this.hover=null;this.requestDraw();} });
    this.listen(canvas,'dblclick',e=>this.doubleClick(e));
    this.listen(canvas,'wheel',e=>this.wheel(e),{passive:false});
    this.listen(canvas,'contextmenu',e=>{e.preventDefault();const p=this.pointerXY(e),hit=this.pick(p.x,p.y);this.callbacks.onContextMenu?.(hit?.type==='gizmo'?{type:'artifact',id:hit.id}:hit,e);});
    this.listen(canvas,'keydown',e=>this.keyDown(e));
    this.listen(window,'resize',()=>this.resize());
    this.observer=typeof ResizeObserver !== 'undefined' ? new ResizeObserver(()=>this.resize()) : null;
    this.observer?.observe(canvas);
    this.resize();
  }

  listen(target,type,fn,options) { target.addEventListener(type,fn,options); this.events.push([target,type,fn,options]); }
  basis() {
    const c=Math.cos(this.yaw),s=Math.sin(this.yaw),p=Math.sin(this.pitch),q=Math.cos(this.pitch);
    const right=[c,0,-s],up=[-s*p,q,-c*p],toward=[s*q,p,c*q];
    if(!this.roll)return {right,up,toward};
    const a=Math.cos(this.roll),b=Math.sin(this.roll);
    return {right:add(mul(right,a),mul(up,b)),up:sub(mul(up,a),mul(right,b)),toward};
  }
  projectPoint(world) {
    const b=this.basis(),v=sub(world,this.target);
    return {x:(this.viewport?.cx??this.width/2)+dot(v,b.right)*this.scale,y:(this.viewport?.cy??this.height/2)-dot(v,b.up)*this.scale,z:dot(v,b.toward)};
  }
  updateViewport() {
    if(this.simulationCamera?.follow){
      const width=this.width,height=this.height,top=Math.min(60,height*.27),bottom=Math.min(82,height*.38);
      this.viewport={left:0,right:0,top,bottom,width,height:Math.max(1,height-top-bottom),cx:width/2,cy:(height+top-bottom)/2};
      return;
    }
    if(this.callbacks.viewportProfile==='process'){
      const left=16,right=16,top=30,bottom=38,width=Math.max(20,this.width-left-right),height=Math.max(20,this.height-top-bottom);
      this.viewport={left,right,top,bottom,width,height,cx:left+width/2,cy:top+height/2,hudY:19};return;
    }
    // Leave the overlaid title/legend readable. This is a display inset only;
    // its asymmetric center is also used by zoom/picking, not model coordinates.
    const compact=this.width<500;
    const rect=this.canvas.getBoundingClientRect();
    const title=this.canvas.parentElement?.querySelector?.('.scene-title');
    const titleRect=title?.getBoundingClientRect?.();
    const titleBottom=titleRect && titleRect.height>0 ? Math.max(0,titleRect.bottom-rect.top) : compact?96:112;
    const top=Math.min(titleBottom+20,this.height*0.53);
    const focusTools=this.canvas.parentElement?.querySelector?.('#modeler-focus-tools');
    const focusHeight=focusTools&&!focusTools.hidden?focusTools.getBoundingClientRect().height+24:45;
    let bottom=Math.min(Math.max(45,focusHeight),this.height*0.3);
    let left=Math.min(compact?38:88,this.width*0.15);
    const controls=this.canvas.parentElement?.querySelector?.('.cad-panel');
    const dock=controls?.getBoundingClientRect?.();
    let right=compact?64:90;
    if(dock?.width>0){
      if(controls.dataset.floating==='true'){
        // Moving an overlay must not translate the camera's projection centre.
        const margin=Number(controls.dataset.dockMargin);
        right=Math.max(8,dock.width+(Number.isFinite(margin)?margin:12)+8);
      }else{
        const dockLeft=Math.max(0,dock.left-rect.left),dockRight=Math.min(this.width,dock.right-rect.left);
        if(dockLeft>=this.width-dockRight)right=Math.max(8,this.width-dockLeft+8);
        else left=Math.max(left,dockRight+8);
      }
    }
    if(this.presentationInsets){left=Math.max(left,this.presentationInsets.left||0);right=Math.max(right,this.presentationInsets.right||0);bottom=Math.max(bottom,Math.min(this.presentationInsets.bottom||0,this.height*.3));}
    const width=Math.max(20,this.width-left-right),height=Math.max(20,this.height-top-bottom);
    this.viewport={left,right,top,bottom,width,height,cx:left+width/2,cy:top+Math.max(16,height-30)/2,hudY:Math.min(titleBottom+14,top-6)};
  }
  resize() {
    if(this.disposed)return;
    const rect=this.canvas.getBoundingClientRect();
    const oldWidth=this.width,oldHeight=this.height;
    this.width=Math.max(1,rect.width || this.canvas.clientWidth || 640);
    this.height=Math.max(1,rect.height || this.canvas.clientHeight || 420);
    this.dpr=clamp(window.devicePixelRatio||1,1,3);
    const w=Math.round(this.width*this.dpr),h=Math.round(this.height*this.dpr);
    if(this.canvas.width!==w)this.canvas.width=w;
    if(this.canvas.height!==h)this.canvas.height=h;
    this.updateViewport();
    if(this.simulationCamera?.follow){
      if(this.width!==oldWidth||this.height!==oldHeight)this.simulationCamera.reframe(false);
      this.requestDraw();
    }else if(this.fitted)this.fit();else this.requestDraw();
  }
  followSimulationRelation(relation) {
    if(!relation?.source?.key||!relation?.target?.key)return false;
    this.simulationCamera??=new SimulationCamera(this);
    this.simulationCamera.show(relation);
    return true;
  }
  getSimulationFrame(){return this.simulationCamera?.frame()??null;}
  setSimulationFollow(enabled){
    this.simulationFollow=Boolean(enabled);
    this.simulationCamera?.setFollow(this.simulationFollow);
  }
  releaseSimulationCamera({restore=true}={}) {
    const active=this.simulationCamera;
    if(!active)return;
    this.simulationCamera=null;
    active.close(restore);
  }
  setSimulationMarker(marker) {
    if(!marker)this.releaseSimulationCamera();
    this.simulationMarker=marker;
    this.requestDraw();
  }
  drawSimulationMarker() {
    const marker=this.simulationMarker;
    if(!marker)return;
    const {ctx}=this;
    ctx.save();ctx.strokeStyle=C.selected;ctx.lineWidth=2.5;
    for(const id of new Set([marker.sourceId,marker.artifactId])){
      const node=this.nodes.get(id);if(!node)continue;
      const p=this.projectPoint(this.nodePosition(node));
      const r=Math.max(11,Math.min(90,node.size*this.scale*.9));
      ctx.beginPath();ctx.arc(p.x,p.y,r,0,Math.PI*2);ctx.stroke();
    }
    const edge=this.relations.find(r=>r.id===marker.relationId);
    if(edge){
      const curve=this.relationCurve(edge,0,1);
      ctx.beginPath();curve.forEach((p,i)=>{if(i)ctx.lineTo(p.x,p.y);else ctx.moveTo(p.x,p.y);});ctx.stroke();
    }
    ctx.restore();
  }
  setData(project,scopeId=null,selection=null,filters={}) {
    const priorProjectId=this.project?.project_id;
    if(priorProjectId!==project?.project_id||this.scopeId!==(scopeId??null))this.releaseSimulationCamera();
    this.project=project && typeof project==='object' ? project : {artifacts:[],relations:[]};
    if(priorProjectId!==this.project.project_id){this.viewMode='model';this.isolatedRelationId=null;}
    if(priorProjectId!==this.project.project_id||this.scopeId!==(scopeId??null))this.displayPositions=new Map();
    this.scopeId=scopeId ?? null; this.selection=selection; this.filters=filters || {};
    const all=Array.isArray(this.project.artifacts) ? this.project.artifacts.filter(a=>a && typeof a==='object') : [];
    const projectRelations=Array.isArray(this.project.relations)?this.project.relations:[];
    const isolated=projectRelations.find(r=>r?.id===this.isolatedRelationId);
    const completeIsolated=isolated&&[isolated.source?.artifact_id,isolated.target?.artifact_id].every(id=>all.some(a=>a.id===id));
    if(this.viewMode==='relation'&&!completeIsolated){this.viewMode='model';this.isolatedRelationId=null;}
    const endpoints=this.viewMode==='relation'?new Set([isolated.source?.artifact_id,isolated.target?.artifact_id]):null;
    const direct=all.filter(a=>endpoints?endpoints.has(a.id):(a.parent_id ?? null)===this.scopeId);
    const query=String(this.filters.query||'').trim().toLocaleLowerCase();
    const accept = (filter,value) => !filter || ['all','ALL','*'].includes(filter) || String(value||'')===String(filter);
    this.artifacts=direct.filter(a => endpoints || accept(this.filters.kind,a.kind) && accept(this.filters.evidence,a.axes?.evidence)
      && (!query || [a.name,a.id,a.kind,a.description,a.owner_ref].some(v=>String(v||'').toLocaleLowerCase().includes(query))));
    this.totalInScope=direct.length;
    const positions=new Map(),duplicates=new Map();
    for(const a of direct) {
      const p=validPosition(a.position) ? a.position.slice() : null;
      positions.set(a.id,p);
      if(p){const key=p.map(v=>Math.round(v*1000)).join(','); duplicates.set(key,(duplicates.get(key)||0)+1);}
    }
    const columns=Math.ceil(Math.sqrt(Math.max(1,direct.length)));
    const gap=Math.max(7,...direct.map(a=>clamp(finite(a.size,1),0.1,20)*5.3));
    this.nodes=new Map();
    for(const a of this.artifacts){
      const index=direct.indexOf(a);
      const stored=positions.get(a.id);
      const needsLayout=!stored || duplicates.get(stored.map(v=>Math.round(v*1000)).join(','))>1;
      const position=needsLayout ? [(index%columns-(columns-1)/2)*gap,0,(Math.floor(index/columns)-(Math.ceil(direct.length/columns)-1)/2)*gap] : stored;
      const loadedChildren=all.filter(child=>child.parent_id===a.id && !contextArtifact(child)).length;
      this.nodes.set(a.id,{artifact:a,position:position.slice(),size:clamp(finite(a.size,1),0.1,100),
        children:childCount(a,loadedChildren),loadedChildren,context:contextArtifact(a),layout:needsLayout});
    }
    const relations=projectRelations;
    this.relations=relations.filter(r=>r && (!endpoints||r.id===this.isolatedRelationId) && this.nodes.has(r.source?.artifact_id) && this.nodes.has(r.target?.artifact_id));
    this.externalCount=relations.filter(r=>r && (this.nodes.has(r.source?.artifact_id)!==this.nodes.has(r.target?.artifact_id))).length;
    this.contextCount=[...this.nodes.values()].filter(node=>node.context).length;
    this.aggregateCount=this.relations.filter(aggregateRelation).length;
    this.sourceRelationCount=this.relations.reduce((sum,relation)=>sum+relationCount(relation),0);
    this.relationMode=['selected','none'].includes(this.filters.relationMode)?this.filters.relationMode:'all';
    this.displayRelations=this.visibleRelations();
    this.preview=null; this.hover=null; this.requestDraw();
  }
  visibleRelations() {
    if(this.presentationProfile==='STRUCTURE')return this.relations.filter(r=>this.selection?.type==='relation'&&r.id===this.selection.id);
    if(this.viewMode==='relation')return this.relations;
    // An explicit relation selection stays visible, including when the other
    // connections were hidden. Selection does not change the stored filter.
    if(this.relationMode==='none')return this.relations.filter(r=>this.selection?.type==='relation'&&r.id===this.selection.id);
    if(this.relationMode!=='selected')return this.relations;
    if(this.selection?.type==='relation')return this.relations.filter(relation=>relation.id===this.selection.id);
    if(['artifact','face'].includes(this.selection?.type)&&this.nodes.has(this.selection.id))
      return this.relations.filter(relation=>relation.source.artifact_id===this.selection.id||relation.target.artifact_id===this.selection.id);
    return [];
  }
  selectedRelation(){return this.selection?.type==='relation'?this.relations.find(r=>r.id===this.selection.id):null;}
  endpointRole(id){const r=this.selectedRelation();return !r?'':r.source?.artifact_id===id?(r.target?.artifact_id===id?'OD / DO':'OD'):r.target?.artifact_id===id?'DO':'';}
  setMode(mode) {
    if(this.presentationProfile!=='SPATIAL'&&['move','rotate','scale','edit','translate'].includes(mode)){this.viewOnlyNotice();return false;}
    this.mode=['edit','translate'].includes(mode)?'move':['move','rotate','scale','pan'].includes(mode)?mode:'orbit';
    this.canvas.style.cursor=['move','rotate','scale'].includes(this.mode)?'crosshair':'grab';
    this.notifyView();this.requestDraw();
  }
  preset(name) {
    if(this.presentationProfile!=='SPATIAL'&&name!=='front'){this.viewOnlyNotice();return false;}
    [this.yaw,this.pitch]=VIEW_PRESETS[name]||VIEW_PRESETS.iso;
    this.fit();this.notifyView();
  }
  setTransformOptions(options={}) {
    if(['screen','x','y','z'].includes(options.axis))this.transformOptions.axis=options.axis;
    if(typeof options.snap==='boolean')this.transformOptions.snap=options.snap;
    for(const key of ['translationStep','rotationStep','scaleStep'])if(Number.isFinite(options[key])&&options[key]>0)this.transformOptions[key]=options[key];
    this.requestDraw();
  }
  setViewMode(mode,relationId=null) {
    if(!['model','relations','relation'].includes(mode))return false;
    if(mode==='relation'){
      const id=relationId||(this.selection?.type==='relation'?this.selection.id:null);
      const relation=this.project.relations?.find(r=>r.id===id);
      if(!relation||![relation.source?.artifact_id,relation.target?.artifact_id].every(endpoint=>this.project.artifacts?.some(a=>a.id===endpoint)))return false;
      this.isolatedRelationId=id;
    }else this.isolatedRelationId=null;
    this.viewMode=mode;this.setData(this.project,this.scopeId,this.selection,this.filters);this.fit();this.notifyView();return true;
  }
  viewOnlyNotice(){this.canvas.dispatchEvent(new CustomEvent('lion:sceneerror',{bubbles:true,detail:{message:'To układ diagramu. Geometrię artefaktu zmieniaj w perspektywie Przestrzeń.'}}));}
  setPresentationLayout(profile,positions=new Map(),{fit=true}={}){
    if(this.simulationCamera&&this.presentationProfile!==profile)this.releaseSimulationCamera();
    if(!['SPATIAL','STRUCTURE','RELATIONS','BOARD'].includes(profile))throw Error('SCENE_REPRESENTATION_UNKNOWN');
    if(this.pointer)this.pointerCancel({pointerId:this.pointer.id});
    const mapped=new Map();for(const [id,p]of positions)if(this.nodes.has(id)&&validPosition(p))mapped.set(id,p.slice());
    this.presentationProfile=profile;this.displayPositions=mapped;this.preview=null;
    if(this.simulationCamera?.follow){this.requestDraw();return;}
    if(profile!=='SPATIAL'){this.yaw=0;this.pitch=0;this.mode='pan';}
    if(fit)this.fit();else this.requestDraw();this.notifyView();
  }
  setAnnotationPresenter(presenter,insets=null){this.annotationPresenter=typeof presenter==='function'?presenter:null;this.presentationInsets=insets;this.updateViewport();this.requestDraw();}
  notifyView(){this.canvas.dispatchEvent(new CustomEvent('lion:sceneview',{bubbles:true,detail:{mode:this.mode,viewMode:this.viewMode,yaw:this.yaw,pitch:this.pitch}}));}
  zoom(factor){if(Number.isFinite(factor)&&factor>0){this.scale=clamp(this.scale*factor,1e-7,600);this.fitted=false;this.requestDraw();}}
  pan(dx,dy){const b=this.basis();this.target=sub(this.target,add(mul(b.right,dx/this.scale),mul(b.up,-dy/this.scale)));this.fitted=false;this.requestDraw();}
  fit() {
    if(this.simulationCamera?.follow){this.simulationCamera.reframe(false);this.requestDraw();return;}
    this.updateViewport();this.fitted=true;
    if(!this.nodes.size){this.target=[0,0,0];this.scale=42;this.requestDraw();return;}
    const bounds=[];
    for(const n of this.nodes.values())for(const v of GEOMETRY.vertices)bounds.push(this.nodePoint(n,v));
    const min=[0,1,2].map(i=>Math.min(...bounds.map(v=>v[i]))),max=[0,1,2].map(i=>Math.max(...bounds.map(v=>v[i])));
    this.target=min.map((value,i)=>value/2+max[i]/2);
    const basis=this.basis(),projected=bounds.map(v=>{const p=sub(v,this.target);return[dot(p,basis.right),dot(p,basis.up)];});
    const minX=Math.min(...projected.map(v=>v[0])),maxX=Math.max(...projected.map(v=>v[0]));
    const minY=Math.min(...projected.map(v=>v[1])),maxY=Math.max(...projected.map(v=>v[1]));
    const spanX=maxX-minX,spanY=maxY-minY;
    // Center the projected bounds as well as the world bounds. Uneven 3D
    // arrangements otherwise fit their width yet can remain outside the canvas.
    this.target=add(this.target,add(mul(basis.right,minX/2+maxX/2),mul(basis.up,minY/2+maxY/2)));
    // There is no artificial lower scale: distant source coordinates must still
    // fit. Tiny solids receive a pickable marker without changing their geometry.
    const scale=Math.min(Math.max(1,this.viewport.width-24)/(spanX||4),Math.max(16,this.viewport.height-54)/(spanY||4));
    this.scale=Number.isFinite(scale)&&scale>0?Math.min(scale,110):1;
    this.requestDraw();
  }
  focusSelection() {
    const node=['artifact','face'].includes(this.selection?.type)?this.nodes.get(this.selection.id):null;
    if(node){this.target=this.nodePosition(node).slice();this.scale=Math.min(80,Math.max(8,Math.min(this.viewport?.width||300,this.viewport?.height||200)/(node.size*7)));this.fitted=false;this.requestDraw();return true;}
    const relation=this.selection?.type==='relation'?this.relations.find(r=>r.id===this.selection.id):null;
    if(relation){const a=this.nodes.get(relation.source.artifact_id),b=this.nodes.get(relation.target.artifact_id);if(a&&b){this.target=mean([this.nodePosition(a),this.nodePosition(b)]);const span=length(sub(this.nodePosition(a),this.nodePosition(b)))+Math.max(a.size,b.size)*5;this.scale=Math.min(80,Math.max(1,Math.min(this.viewport?.width||300,this.viewport?.height||200)/span));this.fitted=false;this.requestDraw();return true;}}
    return false;
  }
  selectFromAnnotation(id){if(!this.nodes.has(id))return false;this.selection={type:'artifact',id};this.callbacks.onSelect?.(this.selection);this.requestDraw();return true;}
  enterArtifact(id) {
    const artifact=this.nodes.get(id)?.artifact;
    this.callbacks.onEnter?.(artifact?.metadata?.navigation_target_id||id);
  }
  requestDraw() {
    if(this.disposed||this.frame!==null)return;
    this.frame=requestAnimationFrame(()=>{this.frame=null;if(!this.disposed)this.draw();});
  }
  nodePosition(node) {if(this.presentationProfile!=='SPATIAL'&&this.displayPositions.has(node.artifact.id))return this.displayPositions.get(node.artifact.id);return this.preview?.id===node.artifact.id&&this.preview.position ? this.preview.position : node.position;}
  nodeSize(node){return this.preview?.id===node.artifact.id&&this.preview.size?this.preview.size:node.size;}
  nodeRotation(node){if(this.presentationProfile!=='SPATIAL')return [0,0,0];return this.preview?.id===node.artifact.id&&this.preview.rotation?this.preview.rotation:validPosition(node.artifact.metadata?.view_rotation)?node.artifact.metadata.view_rotation:[0,0,0];}
  nodeVector(node,vector){return rotateViewVector(vector,this.nodeRotation(node));}
  nodePoint(node,vector){return add(this.nodePosition(node),this.nodeVector(node,mul(vector,this.nodeSize(node))));}
  endpoint(node,endpoint,other) {
    const position=this.nodePosition(node);
    const tile=(Array.isArray(node.artifact.tiles)?node.artifact.tiles:[]).find(t=>t && t.id===endpoint?.tile_id);
    const face=GEOMETRY.faces.find(f=>f.face_id===tile?.face);
    if(face)return this.nodePoint(node,face.centroid);
    const direction=rotateViewVector(normalized(sub(other,position)),this.nodeRotation(node),true),size=this.nodeSize(node);
    if(length(direction)<0.0001)return add(position,[node.size*2,0,0]);
    let t=Infinity;
    for(const f of GEOMETRY.faces){const denominator=dot(f.normal,direction);if(denominator>0.0001)t=Math.min(t,f.offset*size/denominator);}
    return add(position,this.nodeVector(node,mul(direction,Number.isFinite(t)?t:size*2)));
  }
  relationCurve(relation,index,total) {
    const source=this.nodes.get(relation.source.artifact_id),target=this.nodes.get(relation.target.artifact_id);
    const sp=this.nodePosition(source),tp=this.nodePosition(target);
    const start=this.endpoint(source,relation.source,tp),end=this.endpoint(target,relation.target,sp);
    const points=[];
    if(source===target){
      const r=source.size*2.8,base=add(sp,[r,source.size*0.4,0]);
      for(let i=0;i<=32;i++){const a=-Math.PI*0.75+i/32*Math.PI*1.5;points.push(add(base,[Math.cos(a)*r*0.85,Math.sin(a)*r*0.85,0]));}
    } else {
      const offset=(index-(total-1)/2)*0.75;
      const control=add(mean([start,end]),add(mul(this.basis().up,offset),[0,Math.min(1.2,length(sub(end,start))*0.06),0]));
      for(let i=0;i<=28;i++){const t=i/28;points.push(add(add(mul(start,(1-t)*(1-t)),mul(control,2*(1-t)*t)),mul(end,t*t)));}
    }
    return points.map(p=>this.projectPoint(p));
  }
  drawGrid() {
    const ctx=this.ctx;
    let floor=-2.4,extent=20;
    if(this.nodes.size){
      floor=Math.min(...[...this.nodes.values()].map(n=>this.nodePosition(n)[1]-n.size*2))-0.4;
      extent=Math.max(12,...[...this.nodes.values()].map(n=>Math.max(Math.abs(this.nodePosition(n)[0]),Math.abs(this.nodePosition(n)[2]))+n.size*3));
    }
    extent=Math.min(extent+8,10000);
    const step=Math.pow(10,Math.floor(Math.log10(Math.max(1,extent/12))))*2;
    const bound=Math.ceil(extent/step)*step;
    ctx.save();ctx.strokeStyle=C.grid;ctx.lineWidth=0.65;ctx.globalAlpha=0.5;
    for(let i=-bound;i<=bound+step*0.01;i+=step){
      for(const [a,b] of [[[-bound,floor,i],[bound,floor,i]],[[i,floor,-bound],[i,floor,bound]]]){
        const p=this.projectPoint(a),q=this.projectPoint(b);ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(q.x,q.y);ctx.stroke();
      }
    }
    ctx.restore();
  }
  draw() {
    const ctx=this.ctx;
    ctx.setTransform(this.dpr,0,0,this.dpr,0,0);ctx.clearRect(0,0,this.width,this.height);
    ctx.fillStyle=C.background;ctx.fillRect(0,0,this.width,this.height);
    this.hits=[];this.labelHits=[];
    if(this.simulationCamera?.follow){this.gizmoHits=[];this.simulationCamera.draw();return;}
    if(this.showGrid&&this.presentationProfile==='SPATIAL')this.drawGrid();
    if(this.presentationProfile==='STRUCTURE')this.drawContainment();
    const primitives=[],labels=[],basis=this.basis();
    const pairs=new Map();
    this.displayRelations=this.visibleRelations();
    for(const relation of this.displayRelations){const key=[relation.source.artifact_id,relation.target.artifact_id].sort().join('\u0000');if(!pairs.has(key))pairs.set(key,[]);pairs.get(key).push(relation);}
    for(const list of pairs.values())for(const [index,relation] of list.entries()){
      const points=this.relationCurve(relation,index,list.length);
      const selected=this.selection?.type==='relation' && this.selection.id===relation.id;
      const hovered=this.hover?.type==='relation' && this.hover.id===relation.id;
      const incident=selectedArtifact(this.selection,relation.source.artifact_id)||selectedArtifact(this.selection,relation.target.artifact_id);
      let distance=0;
      for(let i=1;i<points.length;i++){
        primitives.push({type:'edge',a:points[i-1],b:points[i],z:(points[i-1].z+points[i].z)/2,relation,selected,hovered,incident,distance});
        distance+=Math.hypot(points[i].x-points[i-1].x,points[i].y-points[i-1].y);
      }
      const ai=Math.max(1,Math.floor(points.length*0.86));
      primitives.push({type:'arrow',a:points[ai-1],b:points[ai],z:points[ai].z+0.002,relation,selected,hovered,incident});
      if(selected || hovered || aggregateRelation(relation)){const p=points[Math.floor(points.length/2)];labels.push({type:'relation',relation,p,text:relationLabel(relation),selected:selected||hovered,aggregate:aggregateRelation(relation)});}
    }
    for(const node of this.nodes.values()){
      const world=GEOMETRY.vertices.map(v=>this.nodePoint(node,v));
      const projected=world.map(p=>this.projectPoint(p));
      const center=this.projectPoint(this.nodePosition(node));
      const selected=selectedArtifact(this.selection,node.artifact.id),endpointRole=this.endpointRole(node.artifact.id);
      for(const face of GEOMETRY.faces){
        const normal=this.nodeVector(node,normalized(face.normal)),facing=dot(normal,basis.toward);
        if(facing<=0.00001)continue;
        const polygon=face.vertices.map(i=>projected[i]);
        const hit={type:'face',id:node.artifact.id,face:face.face_id};
        const active=this.selection?.type==='face' && sameSelection(this.selection,hit);
        const hovered=sameSelection(this.hover,hit)||(this.hover?.type==='artifact'&&this.hover.id===node.artifact.id);
        const light=0.48+0.32*facing+0.16*Math.max(0,dot(normal,normalized([-0.5,1,0.7])));
        primitives.push({type:'face',points:polygon,z:polygon.reduce((s,p)=>s+p.z,0)/polygon.length,node,face,hit,selected,endpointRole,active,hovered,light});
      }
      const top=Math.min(...projected.map(p=>p.y)),bottom=Math.max(...projected.map(p=>p.y));
      if(bottom-top<5)primitives.push({type:'marker',node,p:center,z:center.z,selected,endpointRole});
      labels.push({type:'artifact',node,anchor:center,solidBounds:{x:Math.min(...projected.map(p=>p.x)),y:top,w:Math.max(...projected.map(p=>p.x))-Math.min(...projected.map(p=>p.x)),h:bottom-top},p:{x:center.x,y:bottom+16,z:center.z},top,bottom,selected:selected||!!endpointRole,endpointRole,text:String(node.artifact.name||node.artifact.id)});
    }
    primitives.sort((a,b)=>a.z-b.z || Number(a.type==='face')-Number(b.type==='face'));
    for(const item of primitives){
      if(item.type==='face')this.drawFace(item);
      else if(item.type==='marker')this.drawMarker(item);
      else this.drawEdge(item);
    }
    // Keep the chosen connection continuous above the solids. Its canonical
    // ID and its two endpoints are unchanged; this is a selection overlay.
    for(const item of primitives.filter(p=>p.selected&&['edge','arrow'].includes(p.type)))this.drawEdge(item,true);
    if(this.showLabels)this.drawLabels(this.annotationPresenter?labels.filter(l=>l.type==='relation'):labels);
    this.drawSimulationMarker();
    this.drawManipulator();
    const reserved=[...this.labelHits.map(h=>({x:h.x,y:h.y,w:h.w,h:h.h})),...this.gizmoHits.map(h=>{
      const points=h.points||[h.origin||h.p,h.p],xs=points.map(p=>p.x),ys=points.map(p=>p.y),r=(h.r||8)+5;
      return {x:Math.min(...xs)-r,y:Math.min(...ys)-r,w:Math.max(...xs)-Math.min(...xs)+r*2,h:Math.max(...ys)-Math.min(...ys)+r*2};
    })];
    this.annotationPresenter?.({scene:this,labels:labels.filter(l=>l.type==='artifact'),reserved,showLabels:this.showLabels,width:this.width,height:this.height});
    this.drawHud();
    this.simulationCamera?.draw();
  }
  drawContainment(){
    const ctx=this.ctx;ctx.save();ctx.strokeStyle=C.context;ctx.globalAlpha=.55;ctx.lineWidth=1;
    for(const node of this.nodes.values()){
      const parent=this.nodes.get(node.artifact.parent_id);if(!parent||parent===node)continue;
      const a=this.projectPoint(this.nodePosition(parent)),b=this.projectPoint(this.nodePosition(node));
      const x=(a.x+b.x)/2;ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(x,a.y);ctx.lineTo(x,b.y);ctx.lineTo(b.x,b.y);ctx.stroke();
    }ctx.restore();
  }
  drawFace(item) {
    const {ctx}=this;const {points,node,face,selected,endpointRole,active,hovered,light}=item;
    ctx.beginPath();points.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.closePath();
    ctx.fillStyle=shade(active?C.face:node.context?C.context:COLORS[node.artifact.kind]||'#7aa0c7',light+(hovered?0.15:0));
    ctx.globalAlpha=this.viewMode==='relations'?.12:node.context&&!selected?0.62:1;ctx.fill();ctx.globalAlpha=1;
    ctx.strokeStyle=active?C.face:selected||endpointRole?C.selected:hovered?'#d7e7f7':C.outline;
    ctx.lineWidth=active?2.5:selected||endpointRole?1.8:0.9;
    ctx.setLineDash(node.context&&!active?[4,3]:[]);ctx.stroke();ctx.setLineDash([]);
    const hit={...item.hit,points};this.hits.push(hit);
    const tiles=(Array.isArray(node.artifact.tiles)?node.artifact.tiles:[]).filter(t=>t?.face===face.face_id);
    if(tiles.length){
      const p=this.projectPoint(this.nodePoint(node,face.centroid));
      const r=clamp(node.size*this.scale*0.08,2.2,5);
      ctx.beginPath();ctx.arc(p.x,p.y,r,0,Math.PI*2);ctx.fillStyle=active?C.face:'#dcecf7';ctx.fill();
      if(selected && node.size*this.scale>28){ctx.font='10px system-ui, sans-serif';ctx.fillStyle=C.text;ctx.textAlign='left';ctx.fillText(String(tiles.length),p.x+r+3,p.y+3);}
    }
    if(active && node.size*this.scale>26){
      const p=this.projectPoint(this.nodePoint(node,face.centroid));
      ctx.font='600 11px system-ui, sans-serif';ctx.textAlign='center';
      const text=FACE_LABELS[face.face_id],w=ctx.measureText(text).width+10;
      ctx.fillStyle='rgba(11,18,32,0.9)';ctx.fillRect(p.x-w/2,p.y+8,w,19);ctx.fillStyle=C.face;ctx.fillText(text,p.x,p.y+21);
    }
  }
  drawMarker(item) {
    const {ctx}=this;const {node,p,selected,endpointRole}=item;
    ctx.beginPath();ctx.arc(p.x,p.y,selected||endpointRole?4.5:3,0,Math.PI*2);
    ctx.fillStyle=selected||endpointRole?C.selected:node.context?C.context:COLORS[node.artifact.kind]||C.text;ctx.fill();
    this.hits.push({type:'marker',id:node.artifact.id,p,r:7});
  }
  drawEdge(item,overlay=false) {
    const {ctx}=this;const {a,b,selected,hovered,incident,relation}=item;
    const aggregate=aggregateRelation(relation);
    ctx.strokeStyle=selected?C.selected:hovered?C.face:aggregate?C.aggregate:incident?'#aec6df':C.edge;
    ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=selected?2.8:hovered?2.5:aggregate?Math.min(3,1.4+Math.log2(relationCount(relation))*.2):incident?1.9:1.15;
    ctx.globalAlpha=selected||hovered?1:incident?0.9:0.65;
    if(item.type==='arrow'){
      const angle=Math.atan2(b.y-a.y,b.x-a.x),size=selected?9:7;
      ctx.beginPath();ctx.moveTo(b.x,b.y);ctx.lineTo(b.x-Math.cos(angle-0.48)*size,b.y-Math.sin(angle-0.48)*size);ctx.lineTo(b.x-Math.cos(angle+0.48)*size,b.y-Math.sin(angle+0.48)*size);ctx.closePath();ctx.fill();
    } else {
      const proposed=['CANDIDATE','TARGET','DECLARED','STATIC_CANDIDATE'].includes(relation.axes?.evidence) || relation.modality==='hypothetical';
      ctx.setLineDash(!selected?(aggregate?[9,4,2,4]:proposed?[5,4]:[]):[]);ctx.lineDashOffset=-(item.distance||0);
      ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);
      if(overlay){ctx.strokeStyle=C.background;ctx.lineWidth=6.5;ctx.stroke();ctx.strokeStyle=C.selected;ctx.lineWidth=2.8;}
      ctx.stroke();ctx.setLineDash([]);ctx.lineDashOffset=0;
      this.hits.push({type:'relation',id:relation.id,a,b});
    }
    ctx.globalAlpha=1;
  }
  drawLabels(labels) {
    const ctx=this.ctx,occupied=[];
    // Keep navigation addresses readable before optional aggregate labels.
    labels.sort((a,b)=>(b.selected?1:0)-(a.selected?1:0) || Number(b.type==='artifact')-Number(a.type==='artifact') || b.p.z-a.p.z);
    for(const label of labels){
      let text=label.text;
      ctx.font=`${label.selected?'600':'500'} 12px system-ui, sans-serif`;
      const maximum=label.selected?260:170;
      while(ctx.measureText(text).width>maximum && text.length>2)text=text.slice(0,-2);
      if(text!==label.text)text+='…';
      const subtext=label.type==='artifact' ? (label.endpointRole?`${label.endpointRole} · koniec wybranej relacji`:label.node.context
        ? `${label.node.artifact.metadata?.navigation?.scope_endpoint?'Port bieżącego zakresu':'Kontekst poza zakresem'}${label.node.children?` · ${label.node.children} wewnątrz`:''}`
        : `${label.node.artifact.kind||'artefakt'}${label.node.children?` · ${label.node.children} wewnątrz`:''}${label.node.artifact.metadata?.navigation?.internal_relation_count?` · ${label.node.artifact.metadata.navigation.internal_relation_count} rel. wewn.`:''}`)
        : label.aggregate?`${relationCount(label.relation)} relacji źródłowych`:'';
      const width=Math.max(ctx.measureText(text).width,subtext?Math.min(190,subtext.length*5.5):0)+16;
      const height=subtext?39:23;
      const box={x:clamp(label.p.x-width/2,6,Math.max(6,this.width-width-6)),y:label.p.y-10,w:width,h:height};
      if(box.x+box.w<0||box.x>this.width||box.y+box.h<0||box.y>this.height)continue;
      if(!label.selected && occupied.some(r=>box.x<r.x+r.w && box.x+box.w>r.x && box.y<r.y+r.h && box.y+box.h>r.y))continue;
      occupied.push(box);
      ctx.fillStyle='rgba(11,18,32,0.9)';ctx.fillRect(box.x,box.y,box.w,box.h);
      const textX=box.x+box.w/2;
      ctx.textAlign='center';ctx.fillStyle=label.selected?C.selected:C.text;ctx.fillText(text,textX,label.p.y+4);
      if(subtext){ctx.font='10px system-ui, sans-serif';ctx.fillStyle=label.aggregate?C.aggregate:C.muted;ctx.fillText(subtext,textX,label.p.y+19,Math.max(24,box.w-10));}
      this.labelHits.push({...box,selection:{type:label.type,id:label.type==='artifact'?label.node.artifact.id:label.relation.id}});
    }
  }
  drawHud() {
    const ctx=this.ctx;ctx.font='11px system-ui, sans-serif';ctx.textAlign='left';ctx.fillStyle=C.muted;
    if(!this.nodes.size){
      ctx.textAlign='center';ctx.font='500 17px system-ui, sans-serif';ctx.fillStyle=C.text;
      const navigation=this.project.metadata?.navigation;
      const leaf=navigation?.status==='EMPTY_LEAF';
      const unloaded=navigation?.status==='PAGE_OUT_OF_RANGE'||navigation?.total_children>0;
      ctx.fillText(this.totalInScope?'Brak artefaktów dla wybranego filtra':leaf?'Artefakt nie ma podobiektów':unloaded?'Na tej stronie brak podobiektów':'Ta przestrzeń jest jeszcze pusta',this.width/2,(this.viewport?.cy??this.height/2)-10);
      ctx.font='12px system-ui, sans-serif';ctx.fillStyle=C.muted;
      ctx.fillText(this.totalInScope?'Zmień wyszukiwanie lub filtry.':leaf?'Wróć do rodzica lub modeluj nowy podobiekt.':unloaded?'Przejdź do poprzedniej strony lub rodzica.':'Dodaj artefakt w tym wnętrzu.',this.width/2,(this.viewport?.cy??this.height/2)+17);
    }
    // The main scene owns a separate, measured DOM context strip. Do not draw
    // an unbounded yellow hover address underneath the camera controls.
    if(this.annotationPresenter)return;
    ctx.textAlign='left';ctx.font='11px system-ui, sans-serif';ctx.fillStyle=C.muted;
    const relationStatus=this.relationMode==='all'?`${this.relations.length} połączeń`
      :`${this.displayRelations.length} z ${this.relations.length} linii${this.relationMode==='none'?' · linie ukryte':this.displayRelations.length?' · relacje zaznaczenia':' · wybierz artefakt'}`;
    const status=`${this.viewMode==='relation'?'Relacja · ':this.viewMode==='relations'?'Sieć relacji · ':''}${this.nodes.size-this.contextCount} artefaktów${this.contextCount?` + ${this.contextCount} kontekstu`:''} · ${relationStatus}${this.aggregateCount?` (${this.sourceRelationCount} relacji źródłowych w zakresie)`:''}${this.externalCount?` · ${this.externalCount} poza widokiem`:''}`;
    if(this.height>=300)ctx.fillText(status,14,this.viewport?.hudY??23,Math.max(40,this.width-28));
    const compact=this.width<500;
    const help={move:'Ruch: strzałka osi / środek = ekran',rotate:'Obrót: pierścień osi / przeciągnij bryłę',scale:'Skala jednolita: przeciągnij kwadrat',pan:'Kamera: przeciągnij, aby przesunąć',orbit:compact?'Orbita: przeciągnij · kółko: zoom':'Orbita: przeciągnij · Shift: przesuń · kółko: zoom'};
    const preview=this.preview?this.preview.position?`XYZ ${this.preview.position.map(n=>n.toFixed(2)).join(' / ')}`:this.preview.rotation?`Obrót ${this.preview.rotation.map(n=>n.toFixed(1)).join(' / ')}°`:`Rozmiar ${this.preview.size.toFixed(2)}`:'';
    ctx.fillStyle=preview?C.selected:C.muted;
    ctx.fillText(preview?`${preview} · Esc anuluje`:help[this.mode]||help.orbit,14,this.height-15,Math.max(40,this.width-28));
    if(this.hover && !this.pointer){
      let text='';
      if(this.hover.type==='face'){const n=this.nodes.get(this.hover.id);text=`${n?.artifact.name||this.hover.id} / ${FACE_LABELS[this.hover.face]||this.hover.face}`;}
      else if(this.hover.type==='relation'){const r=this.relations.find(r=>r.id===this.hover.id);text=relationLabel(r)+(aggregateRelation(r)?` · podsumowanie ${relationCount(r)} relacji źródłowych`:'');}
      else if(this.hover.type==='artifact')text=String(this.nodes.get(this.hover.id)?.artifact.name||this.hover.id);
      if(text){ctx.textAlign='right';ctx.fillStyle=C.face;const maxWidth=Math.max(80,this.width-28);while(ctx.measureText(text).width>maxWidth&&text.length>2)text=text.slice(0,-2);ctx.fillText(text,this.width-14,(this.viewport?.hudY??23)+16);}
    }
  }
  referenceCaption(ref){
    if(['artifact','face'].includes(ref?.type)){const a=this.nodes.get(ref.id)?.artifact;return a?String(a.name||a.id)+(ref.type==='face'?' / '+(FACE_LABELS[ref.face]||ref.face):''):'';}
    if(ref?.type==='relation'){const r=this.relations.find(r=>r.id===ref.id);return r?relationLabel(r):'';}
    return '';
  }
  drawManipulator() {
    if(this.presentationProfile!=='SPATIAL'){this.gizmoHits=[];return;}
    this.gizmoHits=[];
    const node=['artifact','face'].includes(this.selection?.type)?this.nodes.get(this.selection.id):null;
    if(!node||node.context||!['move','rotate','scale'].includes(this.mode))return;
    const ctx=this.ctx,position=this.nodePosition(node),origin=this.projectPoint(position),span=clamp(this.nodeSize(node)*3.1*this.scale,48,84)/this.scale;
    if(this.mode==='scale'){
      const p={x:origin.x+48,y:origin.y-48};ctx.save();ctx.strokeStyle=C.selected;ctx.fillStyle=C.background;ctx.lineWidth=2;
      ctx.beginPath();ctx.moveTo(origin.x,origin.y);ctx.lineTo(p.x,p.y);ctx.stroke();ctx.fillRect(p.x-6,p.y-6,12,12);ctx.strokeRect(p.x-6,p.y-6,12,12);
      ctx.font='600 10px system-ui';ctx.fillStyle=C.selected;ctx.textAlign='center';ctx.fillText('SKALA',p.x,p.y-12);ctx.restore();
      this.gizmoHits.push({type:'gizmo',id:node.artifact.id,axis:'screen',p,origin,r:12});return;
    }
    for(const [i,axis,color] of [[0,'x','#ff8790'],[1,'y','#8ceaac'],[2,'z','#8bbdff']]){
      const active=this.transformOptions.axis===axis;ctx.save();ctx.lineWidth=active?3:2;ctx.strokeStyle=color;ctx.fillStyle=color;ctx.globalAlpha=active||this.transformOptions.axis==='screen'?1:.65;
      if(this.mode==='rotate'){
        const points=[],u=(i+1)%3,v=(i+2)%3;
        for(let j=0;j<=64;j++){const vector=[0,0,0],a=j/64*Math.PI*2;vector[u]=Math.cos(a)*span;vector[v]=Math.sin(a)*span;points.push(this.projectPoint(add(position,vector)));}
        const usable=projectedRotationAngle(1,1,axis,this.basis())!==null;
        if(!usable){ctx.globalAlpha=.25;ctx.setLineDash([3,4]);}
        ctx.beginPath();points.forEach((p,j)=>j?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.stroke();
        const p=points[8];ctx.font='600 11px system-ui';ctx.textAlign='center';ctx.fillText(axis.toUpperCase(),p.x,p.y-9);
        if(usable)this.gizmoHits.push({type:'gizmo',id:node.artifact.id,axis,points,origin,r:8});
      }else{
        const v=[0,0,0];v[i]=span;const p=this.projectPoint(add(position,v));
        if(Math.hypot(p.x-origin.x,p.y-origin.y)>=12){
          ctx.beginPath();ctx.moveTo(origin.x,origin.y);ctx.lineTo(p.x,p.y);ctx.stroke();
          const a=Math.atan2(p.y-origin.y,p.x-origin.x);ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x-Math.cos(a-.5)*10,p.y-Math.sin(a-.5)*10);ctx.lineTo(p.x-Math.cos(a+.5)*10,p.y-Math.sin(a+.5)*10);ctx.closePath();ctx.fill();
          ctx.font='600 11px system-ui';ctx.textAlign='center';ctx.fillText(axis.toUpperCase(),p.x,p.y-12);
          this.gizmoHits.push({type:'gizmo',id:node.artifact.id,axis,p,origin,r:12});
        }
      }
      ctx.restore();
    }
    if(this.mode==='move'){
      ctx.save();ctx.fillStyle=C.background;ctx.strokeStyle=C.selected;ctx.lineWidth=2;ctx.fillRect(origin.x-5,origin.y-5,10,10);ctx.strokeRect(origin.x-5,origin.y-5,10,10);ctx.restore();
      this.gizmoHits.push({type:'gizmo',id:node.artifact.id,axis:'screen',p:origin,r:9});
    }
  }
  commitTransform(id,patch){
    if(this.presentationProfile!=='SPATIAL'){this.viewOnlyNotice();return false;}
    const failed=error=>{this.canvas.dispatchEvent(new CustomEvent('lion:sceneerror',{bubbles:true,detail:{message:error.message||String(error)}}));this.requestDraw();};
    const accepted=result=>{if(result===false)failed(new Error('Ta perspektywa jest tylko do odczytu. Otwórz artefakt w projekcie, aby zmienić jego geometrię.'));};
    try{const result=patch.position?this.callbacks.onMove?.(id,patch.position):this.callbacks.onTransform?.(id,patch);if(result?.then)result.then(accepted,failed);else accepted(result);}
    catch(error){failed(error);}
  }
  pick(x,y) {
    let gizmo=null,gizmoDistance=Infinity;
    for(const h of this.gizmoHits||[]){
      const distance=h.points?Math.min(...h.points.slice(1).map((p,i)=>segmentDistance({x,y},h.points[i],p))):Math.hypot(x-h.p.x,y-h.p.y);
      if(distance<=h.r&&distance<gizmoDistance){gizmo=h;gizmoDistance=distance;}
    }
    if(gizmo)return gizmo;
    for(let i=this.labelHits.length-1;i>=0;i--){const h=this.labelHits[i];if(x>=h.x&&x<=h.x+h.w&&y>=h.y&&y<=h.y+h.h)return h.selection;}
    let nearest=null,best=7;
    for(let i=this.hits.length-1;i>=0;i--){const h=this.hits[i];
      if(h.type==='marker' && Math.hypot(x-h.p.x,y-h.p.y)<=h.r)return nearest||{type:'artifact',id:h.id};
      if(h.type==='face' && pointInPolygon(x,y,h.points))return nearest||{type:'face',id:h.id,face:h.face};
      if(h.type==='relation'){const distance=segmentDistance({x,y},h.a,h.b);if(distance<best){nearest={type:'relation',id:h.id};best=distance;}}
    }
    return nearest;
  }
  pointerXY(event){const r=this.canvas.getBoundingClientRect();return {x:event.clientX-r.left,y:event.clientY-r.top};}
  pointerDown(event) {
    if(this.simulationCamera?.follow||event.button>1)return;
    if(this.pointer)return;
    event.preventDefault();this.canvas.focus({preventScroll:true});
    const p=this.pointerXY(event),hit=this.pick(p.x,p.y);
    let action=event.shiftKey||event.button===1||this.mode==='pan'?'pan':'orbit';
    if(action!=='pan' && ['move','rotate','scale'].includes(this.mode) && hit && ['artifact','face','gizmo'].includes(hit.type) && !this.nodes.get(hit.id)?.context)action=this.mode;
    if(this.presentationProfile!=='SPATIAL')action='pan';
    const axis=hit?.axis||this.transformOptions.axis;
    if(action==='move'&&axis!=='screen'&&projectedAxisDelta(0,0,axis,this.basis(),this.scale)===null){
      this.canvas.dispatchEvent(new CustomEvent('lion:sceneerror',{bubbles:true,detail:{message:`Oś ${axis.toUpperCase()} jest prostopadła do ekranu. Obróć kamerę lub podaj współrzędną w nawigatorze.`}}));return;
    }
    if(['move','rotate','scale'].includes(action)){
      if(hit.type==='gizmo'){this.setTransformOptions({axis});this.notifyView();}
      if(!selectedArtifact(this.selection,hit.id)){this.selection={type:'artifact',id:hit.id};this.callbacks.onSelect?.(this.selection);}
    }
    const node=hit?this.nodes.get(hit.id):null;
    const origin=node?this.projectPoint(this.nodePosition(node)):null,basis=this.basis();
    this.pointer={id:event.pointerId,start:p,last:p,hit,action,moved:false,yaw:this.yaw,pitch:this.pitch,target:this.target.slice(),basis,scale:this.scale,position:node?node.position.slice():null,rotation:node?this.nodeRotation(node).slice():null,size:node?node.size:null,axis,origin,rotationAngle:hit?.points?projectedRotationAngle(p.x-origin.x,p.y-origin.y,axis,basis):null};
    this.canvas.setPointerCapture(event.pointerId);this.canvas.style.cursor=action==='orbit'?'grabbing':action==='pan'?'grabbing':'move';
  }
  pointerMove(event) {
    const p=this.pointerXY(event);
    if(!this.pointer){
      const hover=this.pick(p.x,p.y);
      if(!sameSelection(hover,this.hover) && (!!hover||!!this.hover)){this.hover=hover;this.requestDraw();}
      this.canvas.style.cursor=hover?(['move','rotate','scale'].includes(this.mode) && hover.type!=='relation' && !this.nodes.get(hover.id)?.context?'crosshair':'pointer'):'grab';return;
    }
    const state=this.pointer;if(state.id!==event.pointerId)return;
    const dx=p.x-state.start.x,dy=p.y-state.start.y;
    if(Math.hypot(dx,dy)>4)state.moved=true;
    if(!state.moved)return;
    this.fitted=false;
    if(state.action==='orbit'){
      this.yaw=state.yaw-dx*0.008;this.pitch=clamp(state.pitch+dy*0.008,-1.48,1.55);
      this.notifyView();
    } else if(state.action==='rotate'){
      const rotation=state.rotation.slice(),axis=state.axis==='screen'?'y':state.axis,index=['x','y','z'].indexOf(axis);
      const angle=state.rotationAngle!==null?projectedRotationAngle(p.x-state.origin.x,p.y-state.origin.y,axis,state.basis):null;
      const delta=angle!==null?Math.atan2(Math.sin(angle-state.rotationAngle),Math.cos(angle-state.rotationAngle))*180/Math.PI:(dx-dy)*.5,step=this.transformOptions.rotationStep;
      rotation[index]=state.rotation[index]+(this.transformOptions.snap?Math.round(delta/step)*step:delta);
      this.preview={id:state.hit.id,rotation};
    } else if(state.action==='scale'){
      const raw=state.size*Math.exp(clamp((dx-dy)*.007,-6,6)),step=this.transformOptions.scaleStep;
      this.preview={id:state.hit.id,size:clamp(this.transformOptions.snap?Math.round(raw/step)*step:raw,.1,100)};
    } else {
      const delta=add(mul(state.basis.right,dx/state.scale),mul(state.basis.up,-dy/state.scale));
      if(state.action==='pan')this.target=sub(state.target,delta);
      else if(state.position){
        let position=add(state.position,delta);
        if(state.axis!=='screen'){
          const index=['x','y','z'].indexOf(state.axis),amount=projectedAxisDelta(dx,dy,state.axis,state.basis,state.scale);
          position=state.position.slice();if(amount!==null)position[index]+=amount;
        }
        if(this.transformOptions.snap){const step=this.transformOptions.translationStep;position=position.map((n,i)=>state.axis==='screen'||i===['x','y','z'].indexOf(state.axis)?Math.round(n/step)*step:n);}
        this.preview={id:state.hit.id,position};
      }
    }
    state.last=p;this.requestDraw();
  }
  pointerUp(event) {
    const state=this.pointer;if(!state||state.id!==event.pointerId)return;
    this.pointer=null;
    if(this.canvas.hasPointerCapture(event.pointerId))this.canvas.releasePointerCapture(event.pointerId);
    this.canvas.style.cursor=this.mode==='move'?'move':'grab';
    if(state.moved){
      if(state.action==='move' && this.preview){const position=this.preview.position.map(n=>Math.round(n*1000)/1000);const id=this.preview.id;this.preview=null;this.commitTransform(id,{position});}
      else if(['rotate','scale'].includes(state.action)&&this.preview){const {id,...patch}=this.preview;this.preview=null;this.commitTransform(id,patch);}
    } else {
      const hit=state.hit?.type==='gizmo'?{type:'artifact',id:state.hit.id}:state.hit;
      this.selection=hit;this.callbacks.onSelect?.(hit);
      if(state.hit?.type==='face')this.callbacks.onFaceSelect?.(state.hit.id,state.hit.face);
    }
    this.requestDraw();
  }
  pointerCancel(event) {
    if(!this.pointer||this.pointer.id!==event.pointerId)return;
    this.pointer=null;this.preview=null;if(this.canvas.hasPointerCapture(event.pointerId))this.canvas.releasePointerCapture(event.pointerId);this.canvas.style.cursor=this.mode==='move'?'move':'grab';this.requestDraw();
  }
  doubleClick(event) {
    event.preventDefault();const p=this.pointerXY(event),hit=this.pick(p.x,p.y);
    if(hit && ['artifact','face'].includes(hit.type))this.enterArtifact(hit.id);
  }
  wheel(event) {
    event.preventDefault();
    if(this.simulationCamera?.follow||this.pointer)return;
    this.fitted=false;
    const p=this.pointerXY(event),basis=this.basis(),old=this.scale;
    const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?this.height:1);
    this.scale=Math.min(600,Math.max(Number.MIN_VALUE,old*Math.exp(clamp(-delta*0.0012,-0.7,0.7))));
    const offset=add(mul(basis.right,(p.x-(this.viewport?.cx??this.width/2))*(1/old-1/this.scale)),mul(basis.up,-(p.y-(this.viewport?.cy??this.height/2))*(1/old-1/this.scale)));
    this.target=add(this.target,offset);this.requestDraw();
  }
  keyDown(event) {
    if(this.simulationCamera?.follow)return;
    let handled=true;
    const node=['artifact','face'].includes(this.selection?.type)?this.nodes.get(this.selection.id):null;
    if(event.key==='Escape'&&this.pointer){this.pointerCancel({pointerId:this.pointer.id});}
    else if(['g','r','s','o','p'].includes(event.key.toLowerCase())&&!event.ctrlKey&&!event.metaKey)this.setMode({g:'move',r:'rotate',s:'scale',o:'orbit',p:'pan'}[event.key.toLowerCase()]);
    else if(['x','y','z'].includes(event.key.toLowerCase())&&!event.ctrlKey&&!event.metaKey){this.setTransformOptions({axis:event.key.toLowerCase()});this.notifyView();}
    else if(node&&!node.context&&['move','rotate','scale'].includes(this.mode)&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key)){
      const sign=['ArrowRight','ArrowUp'].includes(event.key)?1:-1,axis=['x','y','z'].indexOf(this.transformOptions.axis),index=axis<0?0:axis;
      if(this.mode==='move'){const position=this.nodePosition(node).slice();position[index]+=sign*this.transformOptions.translationStep;this.commitTransform(node.artifact.id,{position});}
      else if(this.mode==='rotate'){const rotation=this.nodeRotation(node).slice();rotation[axis<0?1:axis]+=sign*this.transformOptions.rotationStep;this.commitTransform(node.artifact.id,{rotation});}
      else this.commitTransform(node.artifact.id,{size:clamp(node.size+sign*this.transformOptions.scaleStep,.1,100)});
    }
    else if(event.key==='ArrowLeft')this.yaw-=0.12;
    else if(event.key==='ArrowRight')this.yaw+=0.12;
    else if(event.key==='ArrowUp')this.pitch=clamp(this.pitch+0.12,-1.48,1.55);
    else if(event.key==='ArrowDown')this.pitch=clamp(this.pitch-0.12,-1.48,1.55);
    else if(['+','='].includes(event.key))this.scale=Math.min(600,this.scale*1.15);
    else if(event.key==='-')this.scale=Math.max(Number.MIN_VALUE,this.scale/1.15);
    else if(event.key==='Home')this.fit();
    else if(event.key.toLowerCase()==='f')this.focusSelection();
    else if(event.key==='Escape'){this.selection=null;this.callbacks.onSelect?.(null);}
    else if(event.key==='Enter' && ['artifact','face'].includes(this.selection?.type))this.enterArtifact(this.selection.id);
    else handled=false;
    if(handled){if(event.key!=='Home'&&event.key!=='Escape'&&event.key!=='Enter')this.fitted=false;event.preventDefault();this.notifyView();this.requestDraw();}
  }
  dispose() {
    this.releaseSimulationCamera();
    this.annotationPresenter=null;this.displayPositions.clear();
    this.disposed=true;if(this.frame!==null)cancelAnimationFrame(this.frame);this.frame=null;
    this.observer?.disconnect();for(const [target,type,fn,options] of this.events)target.removeEventListener(type,fn,options);
    this.events=[];this.pointer=null;this.preview=null;
  }
}

// A simulation reference has a position only for presentation. Actual artifact
// endpoints always use their current scene geometry (including diagram layouts).
function simulationOffset(key){
  let h=2166136261;
  for(const char of key)h=Math.imul(h^char.charCodeAt(0),16777619)>>>0;
  const angle=(h%4093)/4093*Math.PI*2,radius=8+(h>>>16)%8;
  return [Math.cos(angle)*radius,((h>>>8)%9-4)*.7,Math.sin(angle)*radius];
}
const cameraState=s=>({target:s.target.slice(),yaw:s.yaw,pitch:s.pitch,roll:s.roll,scale:s.scale,fitted:s.fitted});
const angleDelta=(a,b)=>Math.atan2(Math.sin(b-a),Math.cos(b-a));
const withoutMotion=()=>!window.matchMedia||window.matchMedia('(prefers-reduced-motion: reduce)').matches;

class SimulationCamera {
  constructor(scene){
    this.scene=scene;this.saved=cameraState(scene);this.follow=scene.simulationFollow;
    this.originalLabel=scene.canvas.getAttribute?.('aria-label');
    this.pose=null;this.relation=null;this.signature=null;
  }
  syncMode(){
    const s=this.scene;
    s.canvas.parentElement?.classList?.toggle('simulation-camera-follow',this.follow);
    s.canvas.setAttribute('data-simulation-camera',this.follow?'follow':'free');
    s.updateViewport();
  }
  setFollow(enabled){
    if(this.follow===enabled)return;
    if(enabled)this.saved=cameraState(this.scene);
    this.follow=enabled;this.pose=null;this.syncMode();
    if(enabled)this.reframe(true);
    else Object.assign(this.scene,this.saved,{target:this.saved.target.slice()});
    this.scene.requestDraw();
  }
  close(restore){
    const s=this.scene;
    s.canvas.parentElement?.classList?.remove('simulation-camera-follow');
    s.canvas.removeAttribute?.('data-simulation-camera');
    if(this.originalLabel!=null)s.canvas.setAttribute('aria-label',this.originalLabel);
    if(restore&&this.follow)Object.assign(s,this.saved,{target:this.saved.target.slice()});
    s.updateViewport();s.requestDraw();
  }
  show(relation){
    const s=this.scene;
    const signature=JSON.stringify([relation.stepId,relation.source.key,relation.target.key,relation.anchorId,relation.relationId,relation.origin]);
    const changed=this.signature!==signature,first=!this.relation;
    this.signature=signature;this.relation=relation;
    if(first){
      if(s.pointer)s.pointerCancel({pointerId:s.pointer.id});
      s.hover=null;this.syncMode();
    }
    if(changed){
      this.start=performance.now();
      s.canvas.setAttribute('aria-label',`Relacja symulacji. Od: ${relation.source.label}. Do: ${relation.target.label}. ${relation.target.detail||''}`);
      if(this.follow)this.reframe(!first);
    }
    s.requestDraw();
  }
  geometry(){
    const s=this.scene,r=this.relation;
    const edge=r.relationId?s.relations.find(item=>item.id===r.relationId&&item.source?.artifact_id===r.source.artifactId&&item.target?.artifact_id===r.target.artifactId):null;
    const anchor=s.nodes.get(r.anchorId),base=anchor?s.nodePosition(anchor):[0,0,0];
    const endpoint=end=>{
      const node=s.nodes.get(end.artifactId);
      const world=node?s.nodePosition(node).slice():add(base,simulationOffset(end.key));
      return {...end,world,bound:Boolean(node)};
    };
    return {source:endpoint(r.source),target:endpoint(r.target),edge};
  }
  reframe(animate){
    const s=this.scene,{source,target,edge}=this.geometry(),delta=sub(target.world,source.world);
    const start=cameraState(s),d=length(delta);
    // Keep source on the left, even for an almost vertical world-space pair.
    const yaw=d?Math.atan2(-delta[2],delta[0])+.28:-.58,pitch=.38;
    const right=[Math.cos(yaw),0,-Math.sin(yaw)],up=[-Math.sin(yaw)*Math.sin(pitch),Math.cos(pitch),-Math.cos(yaw)*Math.sin(pitch)];
    const horizontal=dot(delta,right),vertical=dot(delta,up),span=Math.hypot(horizontal,vertical);
    const v=s.viewport,tilt=Math.min(.13,v.height/Math.max(1,v.width)*.25);
    const roll=span?Math.atan2(vertical,horizontal)-tilt:0;
    let center=mean([source.world,target.world]),fitWidth=span||8;
    if(edge&&source.artifactId===target.artifactId){
      const size=s.nodes.get(source.artifactId).size;
      fitWidth=size*8;
    }
    const scale=Math.min(v.width*.54/fitWidth,Math.max(1,v.height)*.72/Math.max(fitWidth*tilt,span?0:fitWidth*.7));
    const dest={target:center,yaw,pitch,roll,scale,fitted:false};
    if(animate&&!withoutMotion()){
      this.pose={start,dest,since:performance.now()};
      s.fitted=false;
    }else{this.pose=null;Object.assign(s,dest);}
  }
  advance(now){
    if(!this.pose)return;
    const s=this.scene,{start,dest,since}=this.pose;
    const t=withoutMotion()?1:clamp((now-since)/310,0,1);
    if(t===1){Object.assign(s,dest);this.pose=null;return;}
    const eased=t*t*(3-2*t);
    s.target=add(start.target,mul(sub(dest.target,start.target),eased));
    for(const axis of ['yaw','pitch','roll'])s[axis]=start[axis]+angleDelta(start[axis],dest[axis])*eased;
    s.scale=start.scale*Math.exp(Math.log(dest.scale/start.scale)*eased);
  }
  frame(){
    const s=this.scene,r=this.relation;
    const {source,target,edge}=this.geometry();
    const project=end=>{
      const point=s.projectPoint(end.world);
      return {...end,...point,projected:point.x>=0&&point.x<=s.width&&point.y>=0&&point.y<=s.height};
    };
    const a=project(source),b=project(target);
    let curve;
    if(a.key===b.key||length(sub(source.world,target.world))<1e-8){
      if(edge&&!this.follow)curve=s.relationCurve(edge,0,1);
      else{
        const radius=Math.min(48,s.width*.12,s.height*.17);
        curve=Array.from({length:29},(_,i)=>{const u=(i/28*1.7+.15)*Math.PI;return {x:a.x+Math.sin(u)*radius,y:a.y-Math.sin(u/2)*radius*1.6};});
      }
    }else if(edge){
      const pairs=s.relations.filter(e=>(e.source.artifact_id===source.artifactId&&e.target.artifact_id===target.artifactId)||(e.target.artifact_id===source.artifactId&&e.source.artifact_id===target.artifactId));
      curve=s.relationCurve(edge,pairs.indexOf(edge),pairs.length);
      if(this.follow)curve=this.glyphCurve(curve,a,b);
    }else{
      const dx=b.x-a.x,dy=b.y-a.y,dist=Math.hypot(dx,dy)||1;
      const bend=Math.min(28,dist*.13);
      curve=Array.from({length:29},(_,i)=>{const t=i/28,h=Math.sin(t*Math.PI)*bend;return {x:a.x+t*dx+h*dy/dist,y:a.y+t*dy-h*dx/dist};});
    }
    const i=Math.round((curve.length-1)*.68),p=curve[i],prev=curve[i-1];
    const n=Math.hypot(p.x-prev.x,p.y-prev.y)||1,arrow={x:p.x,y:p.y,dx:(p.x-prev.x)/n,dy:(p.y-prev.y)/n};
    return {source:a,target:b,arrow,curve,follow:this.follow,origin:r.origin,kind:r.kind,stepId:r.stepId,relationId:edge?.id??null,
      viewport:{x:0,y:0,width:s.width,height:s.height},direction:'source-to-target'};
  }
  glyphRadius(){return clamp(this.scene.width*.031,9,24);}
  glyphCurve(raw,a,b){
    // Project the original contract ports onto the smaller displayed solids.
    // Leaving ports at their full world radius reverses short, overlapping edges.
    const s=this.scene,first=raw[0],last=raw[raw.length-1];
    const port=(center,p)=>{
      const scale=this.glyphRadius()/(2.25*s.nodeSize(s.nodes.get(center.artifactId))*s.scale);
      return {x:center.x+(p.x-center.x)*scale,y:center.y+(p.y-center.y)*scale};
    };
    const start=port(a,first),end=port(b,last),dx=end.x-start.x,dy=end.y-start.y,d=Math.hypot(dx,dy)||1;
    const nx=-dy/d,ny=dx/d,limit=Math.min(40,d*.20);
    return raw.map((p,i)=>{
      const t=i/(raw.length-1),rx=p.x-first.x-(last.x-first.x)*t,ry=p.y-first.y-(last.y-first.y)*t;
      const bend=clamp(rx*nx+ry*ny,-limit,limit);
      return {x:start.x+dx*t+nx*bend,y:start.y+dy*t+ny*bend};
    });
  }
  draw(){
    const s=this.scene,ctx=s.ctx,now=performance.now();
    this.advance(now);
    const {source,target,arrow,curve}=this.frame();
    ctx.save();ctx.lineJoin='round';ctx.lineCap='round';
    ctx.strokeStyle=C.selected;ctx.lineWidth=2.3;ctx.beginPath();
    for(const [i,p] of curve.entries())if(i)ctx.lineTo(p.x,p.y);else ctx.moveTo(p.x,p.y);
    ctx.stroke();
    ctx.fillStyle=C.selected;ctx.beginPath();ctx.moveTo(arrow.x,arrow.y);
    for(const sign of [-1,1])ctx.lineTo(arrow.x-arrow.dx*12-sign*arrow.dy*5,arrow.y-arrow.dy*12+sign*arrow.dx*5);
    ctx.closePath();ctx.fill();
    const moving=this.relation.playing&&!withoutMotion();
    if(moving){
      const f=((now-this.start)%920)/920*(curve.length-1),i=Math.floor(f),p=curve[i],q=curve[Math.min(i+1,curve.length-1)],t=f-i;
      ctx.fillStyle=C.text;ctx.beginPath();ctx.arc(p.x+(q.x-p.x)*t,p.y+(q.y-p.y)*t,3,0,2*Math.PI);ctx.fill();
    }
    const same=length(sub(source.world,target.world))<1e-8;
    this.drawEndpoint(source,false,same);
    if(!same)this.drawEndpoint(target,true,false);
    ctx.restore();
    if(this.pose||moving)s.requestDraw();
  }
  drawEndpoint(end,destination,same){
    if(!end.projected)return;
    const s=this.scene,ctx=s.ctx,color=destination?'#f4b77a':'#63d8d1',basis=s.basis();
    const radius=this.glyphRadius(),factor=radius/(2.25*s.scale);
    // Glyph size is screen-stable at any zoom. Its projected facets use the
    // same camera, lighting and world anchor as the relationship.
    const points=GEOMETRY.vertices.map(v=>s.projectPoint(add(end.world,mul(v,factor))));
    for(const face of GEOMETRY.faces){
      const light=dot(normalized(face.normal),basis.toward);
      if(light<=0)continue;
      ctx.beginPath();face.vertices.forEach((v,i)=>{const p=points[v];if(i)ctx.lineTo(p.x,p.y);else ctx.moveTo(p.x,p.y);});
      ctx.closePath();ctx.fillStyle=shade(color,.40+.54*light);ctx.fill();ctx.strokeStyle=shade(color,.96);ctx.lineWidth=.85;ctx.stroke();
    }
    const compact=s.width<500,w=clamp(s.width*.43,50,310),x=clamp(end.x,w/2+3,s.width-w/2-3);
    const y=end.y+radius+7,fs=compact?12:15,lineH=fs+3;
    ctx.textAlign='center';ctx.textBaseline='top';
    ctx.font='600 10px system-ui';ctx.fillStyle=color;
    ctx.fillText(same?'ŹRÓDŁO I CEL':destination?'CEL':'ŹRÓDŁO',x,y);
    ctx.font=`600 ${fs}px system-ui`;
    const lines=simulationLabelLines(ctx,end.label||end.key,w);
    ctx.fillStyle=C.text;
    lines.forEach((line,i)=>ctx.fillText(line,x,y+14+i*lineH));
    ctx.font='11px system-ui';ctx.fillStyle=C.muted;
    const detail=end.artifactId&&!end.bound?'Poza bieżącym widokiem':end.detail;
    if(detail)simulationLabelLines(ctx,detail,w).slice(0,2).forEach((line,i)=>ctx.fillText(line,x,y+15+lines.length*lineH+i*13));
  }
}

// Prefer breaks after qualification separators. A single long identifier still
// wraps on a phone; keep its full spelling in the accessible scene description.
function simulationLabelLines(ctx,text,width){
  const chunks=String(text).match(/[^.\s/:_-]+[.\s/:_-]*|[.\s/:_-]+/g)||[];
  const lines=[];let current='';
  for(const chunk of chunks){
    if(current&&ctx.measureText(current+chunk).width>width){lines.push(current.trim());current='';}
    for(const c of chunk){
      if(current&&ctx.measureText(current+c).width>width){lines.push(current.trim());current='';}
      current+=c;
    }
    if(lines.length>=3)break;
  }
  if(current.trim())lines.push(current.trim());
  if(lines.length>3)return [...lines.slice(0,2),lines[2].slice(0,-1)+'…'];
  return lines;
}
