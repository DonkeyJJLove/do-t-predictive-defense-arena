import { CanvasScene } from './renderer.js';

/*
 * Arena presentation adapter for the unchanged 0!n software-3D renderer.
 * Spatial coordinates are a reading layout, not probabilities or evidence.
 * Every selectable object and relation comes from the current API snapshot.
 */

const $ = id => document.getElementById(id);
const list = value => Array.isArray(value) ? value : [];
const object = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
const finite = value => typeof value === 'number' && Number.isFinite(value);
const number = value => finite(value) ? value : typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value)) ? Number(value) : null;
const first = (...values) => values.find(value => value !== undefined && value !== null);
const fmt = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 2 });
const timeFormatter = new Intl.DateTimeFormat('pl-PL', { timeZone: 'Europe/Warsaw', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
const fullTimeFormatter = new Intl.DateTimeFormat('pl-PL', { timeZone: 'Europe/Warsaw', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
const LAYERS = [
  { id: 0, name: 'Ślady wykonania', full: 'Instrumentacja rzeczywistości', color: '#78c7d7' },
  { id: 1, name: 'Wiarygodność', full: 'Pochodzenie i właściwości epistemiczne', color: '#8dbce3' },
  { id: 2, name: 'Relacje', full: 'Topologia relacji i wersji', color: '#79e8c9' },
  { id: 3, name: 'Motywy semantyczne', full: 'Schematy, wystąpienia i różnice', color: '#a5b4ed' },
  { id: 4, name: 'Prognozy', full: 'Predykcja użyteczności obserwacji', color: '#c4a4e9' },
  { id: 5, name: 'Aktywne pomiary', full: 'Adaptacyjna obserwowalność', color: '#e5c28d' },
  { id: 6, name: 'Audyt obserwatora', full: 'Rekurencyjna kontrola i rewalidacja', color: '#afc7c6' }
];
const MODES = {
  preventive: ['Obrona wyprzedzająca', 'Dowody i niezmienniki sterują zatwierdzeniem skutku.'],
  adaptive: ['Aktywne pomiary + adaptacja', 'Obserwator dobiera pomiary w obszarach nierozstrzygniętych.'],
  predictive: ['Cyklometr + predykcja', 'Prognozy użyteczności są zapisywane przed poznaniem wyniku.'],
  relational: ['Metastruktury relacyjne', 'Kontrola relacji, wersji i kontraktów bez selekcji predykcyjnej.'],
  indexed: ['Indeksy + deduplikacja', 'Klasyczny wariant odniesienia z indeksami i deduplikacją.'],
  full: ['Pełny monitoring', 'Konwencjonalna analiza pełnego dostępnego strumienia.']
};
const STATUS_WORDS = {
  observed: 'Zaobserwowane', measured: 'Zmierzone', verified: 'Zweryfikowane', confirmed: 'Potwierdzone',
  predicted: 'Prognoza', prediction: 'Prognoza', possible: 'Możliwe', hypothesis: 'Hipoteza', candidate: 'Kandydat',
  excluded: 'Wykluczone',
  unknown: 'Nieznane', unresolved: 'Nierozstrzygnięte', uncertain: 'Niepewne', unverified: 'Niezweryfikowane',
  pending: 'Oczekiwanie', waiting: 'Oczekiwanie', requested: 'Zażądano pomiaru', held: 'Wstrzymane', hold: 'Wstrzymane',
  blocked: 'Zablokowane', denied: 'Odmowa', rejected: 'Odrzucone', quarantined: 'Izolacja wyniku',
  deny: 'Odmowa', allow: 'Dopuszczone',
  violation: 'Naruszenie', invalid: 'Nieważne', inconsistent: 'Niespójne', failed: 'Niepowodzenie',
  allowed: 'Dopuszczone', accepted: 'Przyjęte', valid: 'Ważne', safe: 'Zgodne z oceną',
  completed: 'Zakończone', finished: 'Zakończone', published: 'Opublikowane', done: 'Zakończone',
  stopped: 'Zatrzymane', cancelled: 'Anulowane', running: 'W toku', active: 'Aktywne', idle: 'Gotowość',
  pass: 'SPEŁNIONE', passed: 'SPEŁNIONE', fail: 'NIESPEŁNIONE', not_run: 'NIEZBADANE',
  insufficient_data: 'ZA MAŁO DANYCH', unqualified: 'NIEZAKWALIFIKOWANE', qualified: 'ZAKWALIFIKOWANE',
  research_preview: 'WERSJA BADAWCZA', finite_demonstration: 'PRÓBA SKOŃCZONA', not_qualified: 'NIEZAKWALIFIKOWANE',
  pass_finite: 'SPEŁNIONE W PRÓBIE', not_pass: 'NIESPEŁNIONE', insufficient_evidence: 'ZA MAŁO DOWODÓW',
  unavailable: 'Niedostępny', configured: 'Skonfigurowany', fixture: 'Proces deterministyczny'
};
const FIELD_NAMES = {
  task_id: 'Proces', agent_id: 'Agent', actor: 'Wykonawca', role: 'Rola', mode: 'Konfiguracja',
  status: 'Stan', kind: 'Rodzaj', version: 'Wersja', generation: 'Generacja', object_id: 'Obiekt',
  expected_version: 'Wersja wymagana', actual_version: 'Wersja użyta', observed_version: 'Wersja zmierzona',
  decision: 'Rozstrzygnięcie', action: 'Działanie', reason: 'Uzasadnienie', outcome: 'Wynik',
  probability: 'Prawdopodobieństwo', confidence: 'Poziom ufności', calibrated: 'Skalibrowane',
  method: 'Metoda', evidence_count: 'Liczba dowodów', source: 'Źródło', origin: 'Pochodzenie',
  created_seq: 'Zapis utworzenia', seq: 'Numer zapisu', observed_at: 'Czas obserwacji', predicted_at: 'Czas prognozy',
  timestamp: 'Czas', time: 'Czas', deadline: 'Termin', lead_ms: 'Wyprzedzenie [ms]', latency_ms: 'Opóźnienie [ms]',
  cpu_ms: 'Czas CPU [ms]', duration_ms: 'Czas [ms]', reads: 'Odczyty', tokens: 'Tokeny',
  input_tokens: 'Tokeny wejścia', output_tokens: 'Tokeny wyjścia', cost: 'Koszt', model: 'Model',
  contract: 'Kontrakt', invariant: 'Niezmiennik', policy_version: 'Wersja polityki', observer_version: 'Wersja obserwatora',
  schema_version: 'Wersja schematu', digest: 'Skrót', hash: 'Skrót', integrity: 'Integralność',
  error: 'Błąd', coverage: 'Pokrycie', omissions: 'Pominięcia', false_positives: 'Fałszywe alarmy',
  false_negatives: 'Przeoczenia', expected: 'Oczekiwane', actual: 'Rzeczywiste', threshold: 'Próg',
  value: 'Wartość', measured: 'Pomiar', sample_size: 'Liczba prób', n: 'Liczba prób',
  evidence_ids: 'Identyfikatory dowodów', source_ids: 'Źródła',
  fpr: 'FPR', fnr: 'FNR', sensitivity: 'Czułość', ber: 'BER', p99_ms: 'p99 [ms]',
  model_calls: 'Wywołania modelu', model_errors: 'Błędy modelu', verdict: 'Rozstrzygnięcie',
  publication: 'Publikacja', published: 'Opublikowane', quarantined: 'Izolowane wyniki'
};

const state = {
  data: null, csrf: null, connected: false, runId: '', live: true, atSeq: null,
  layer: null, selected: null, tab: 'object', busy: false, requestId: 0,
  controller: null, lastSceneRun: null, sceneHadNodes: false, currentMaxSeq: 0,
  modelChoiceMade: false, renderedRuns: '', renderedModels: '', toastTimer: null, seekTimer: null,
  pollTimer: null, latestSnapshot: null, errorCount: 0, detailSignature: null
};

function node(tag, className = '', text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = String(text);
  return element;
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`); svg.append(use); return svg;
}
function statusKey(value) { return String(value ?? '').toLowerCase().replaceAll(' ', '_'); }
function statusText(value) { const key = statusKey(value); return STATUS_WORDS[key] || String(value || 'Nieokreślone'); }
function statusClass(value, kind = '') {
  const key = statusKey(value);
  if (['blocked','denied','deny','rejected','quarantined','violation','invalid','inconsistent','failed','fail','harmful','not_pass'].includes(key)) return 'blocked';
  if(key==='excluded')return 'excluded';
  if (['predicted','prediction','possible','hypothesis','candidate','forecast','projected'].includes(key)) return 'predicted';
  if (['unknown','unresolved','uncertain','pending','waiting','requested','held','hold','unverified','insufficient_evidence','not_run','insufficient_data','unqualified'].includes(key)) return 'uncertain';
  if (['observed','measured','verified','confirmed','allowed','allow','accepted','valid','safe','completed','finished','published','passed','pass','pass_finite','qualified','done'].includes(key)) return 'observed';
  if (['running','active','started','in_progress'].includes(key)) return 'running';
  if (/prediction|hypothesis|forecast/.test(String(kind))) return 'predicted';
  return 'uncertain';
}
function statusColor(value, kind) {
  return ({ observed: '#79e8c9', running: '#88bce7', predicted: '#b6a2ee', uncertain: '#ebbd7a', blocked: '#f1868e', excluded: '#78909f' })[statusClass(value, kind)];
}
function pill(value, className) { return node('span', `tag ${className || statusClass(value)}`, statusText(value)); }
function jsonText(value) { try { return JSON.stringify(value, null, 2); } catch { return String(value); } }
function short(value, length = 28) { const text = String(value ?? ''); return text.length > length ? `${text.slice(0, length - 1)}…` : text; }
function numericText(value) { const n = number(value); return n === null ? '—' : fmt.format(n); }
function asDate(value) {
  if (!value) return null;
  const adjusted = typeof value === 'number' && value < 1e12 ? value * 1000 : value;
  const date = new Date(adjusted); return Number.isNaN(date.getTime()) ? null : date;
}
function timeText(value, full = false) { const date = asDate(value); return date ? (full ? fullTimeFormatter : timeFormatter).format(date) : '—'; }
function readable(value) {
  if (value === undefined || value === null) return '—';
  if (typeof value === 'boolean') return value ? 'tak' : 'nie';
  if (finite(value)) return fmt.format(value);
  if (Array.isArray(value)) return value.map(item => typeof item === 'object' ? jsonText(item) : String(item)).join(', ');
  return typeof value === 'object' ? jsonText(value) : String(value);
}
function layerOf(record) {
  const value = typeof record?.layer === 'string' ? Number(record.layer.replace(/^M/i, '')) : Number(record?.layer);
  return Number.isInteger(value) && value >= 0 && value <= 6 ? value : 0;
}
function resolveReference(value) {
  const id = String(value);
  const n = list(state.data?.nodes).find(item => String(item.id) === id || (number(value) !== null && String(item.id) === `e${value}`));
  if (n) return {type:'node',id:String(n.id),record:n};
  const e = list(state.data?.events).find(item => String(item.id) === id || String(item.seq) === id);
  if (e) return {type:'event',id:String(e.id??e.seq),seq:e.seq,record:e};
  return null;
}
function runOf() { return object(state.data?.run); }
function runId() { return String(runOf().id || state.runId || ''); }
function isRunning(run) { return ['running','active','started','in_progress','queued'].includes(statusKey(run?.status)); }
function isClosed(run) { return !!run?.ended_at || ['completed','finished','stopped','failed','cancelled','done','qualified'].includes(statusKey(run?.status)); }
function scopedUrl(path, extra = {}) {
  const params = new URLSearchParams();
  const currentRun = runId(); if (currentRun) params.set('run_id', currentRun);
  for (const [key, value] of Object.entries(extra)) if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  return path + (params.size ? `?${params}` : '');
}
function showNotice(message, error = false) {
  $('notice-message').textContent = String(message);
  $('notice').classList.toggle('error', error); $('notice').hidden = false;
}
function toast(message) {
  $('toast').textContent = String(message); $('toast').hidden = false;
  clearTimeout(state.toastTimer); state.toastTimer = setTimeout(() => { $('toast').hidden = true; }, 4200);
}
function showDialog(title, contents) {
  $('dialog-title').textContent = title; $('dialog-body').replaceChildren(contents);
  if (!$('detail-dialog').open) $('detail-dialog').showModal();
}

class ArenaScene extends CanvasScene {
  constructor(canvas, callbacks) {
    super(canvas, callbacks);
    this.layerFocus = null; this.layerCounts = new Map(); this.arenaSelectionSources = new Set();
    this.canvas.setAttribute('aria-label', 'Przestrzeń obserwacyjna 3D, geometria 0!n. Przeciąganie obraca, Shift przesuwa, kółko zmienia skalę. Strzałki obracają kamerę, Home dopasowuje, F przybliża obiekt. Dane nie są edytowane w scenie.');
    this.fit();
  }
  setMode(mode) { return ['pan','orbit'].includes(mode) ? super.setMode(mode) : false; }
  keyDown(event) {
    if (['g','r','s','x','y','z'].includes(event.key.toLowerCase()) && !event.ctrlKey && !event.metaKey) return;
    super.keyDown(event);
  }
  drawManipulator() { this.gizmoHits = []; }
  drawHud() { /* All measured counters and state labels are accessible DOM. */ }
  fit() {
    this.updateViewport(); this.fitted = true;
    const focus = Number.isInteger(this.layerFocus) ? this.layerFocus : null;
    const y = focus === null ? 0 : (focus - 3) * 5.1;
    const lower = focus === null ? -17 : y - 2.4, upper = focus === null ? 17 : y + 2.4;
    const bounds = [];
    for (const x of [-18.5, 18.5]) for (const z of [-11, 11]) for (const py of [lower, upper]) bounds.push([x, py, z]);
    this.target = [0, y, 0];
    const basis = this.basis(), dot = (a,b) => a.reduce((sum,n,i) => sum + n*b[i], 0);
    const projected = bounds.map(p => { const delta = p.map((v,i) => v - this.target[i]); return [dot(delta,basis.right),dot(delta,basis.up)]; });
    const sx = Math.max(...projected.map(p=>p[0])) - Math.min(...projected.map(p=>p[0]));
    const sy = Math.max(...projected.map(p=>p[1])) - Math.min(...projected.map(p=>p[1]));
    this.scale = Math.min(Math.max(100, this.viewport.width - 55) / sx, Math.max(100, this.viewport.height - 14) / sy);
    this.requestDraw();
  }
  drawGrid() {
    const ctx = this.ctx;
    const planes = LAYERS.filter(layer => this.layerFocus === null || this.layerFocus === undefined || this.layerFocus === layer.id)
      .map(layer => ({ layer, y: (layer.id - 3) * 5.1, depth: this.projectPoint([0,(layer.id-3)*5.1,0]).z }))
      .sort((a,b) => a.depth - b.depth);
    for (const { layer, y } of planes) {
      const points = [[-16,y,-9],[16,y,-9],[16,y,9],[-16,y,9]].map(p => this.projectPoint(p));
      const focused = this.layerFocus === layer.id;
      ctx.save(); ctx.beginPath(); points.forEach((p,i) => i ? ctx.lineTo(p.x,p.y) : ctx.moveTo(p.x,p.y)); ctx.closePath();
      ctx.fillStyle = layer.color; ctx.globalAlpha = focused ? .038 : .017; ctx.fill();
      ctx.globalAlpha = focused ? .43 : .15; ctx.strokeStyle = layer.color; ctx.lineWidth = .7; ctx.stroke();
      ctx.globalAlpha = .07; ctx.lineWidth = .5;
      for (let x = -12; x < 16; x += 4) {
        const a = this.projectPoint([x,y,-9]), b = this.projectPoint([x,y,9]);
        ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
      }
      for (let z = -6; z < 9; z += 3) {
        const a = this.projectPoint([-16,y,z]), b = this.projectPoint([16,y,z]);
        ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
      }
      const p = this.projectPoint([-16.5,y,9.3]);
      ctx.globalAlpha = .84; ctx.font = '500 9px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right'; ctx.fillStyle = layer.color;
      ctx.fillText(`M${layer.id}`, Math.max(22,Math.min(this.width-25,p.x-7)), p.y+3);
      ctx.restore();
    }
  }
  drawFace(item) {
    const { ctx } = this, { points, node: itemNode, selected, active, hovered, light } = item;
    const data = itemNode.artifact.metadata?.arena || {};
    const category = statusClass(data.status, data.kind);
    const color = statusColor(data.status, data.kind);
    const rgba = hex => [1,3,5].map(i => parseInt(hex.slice(i,i+2),16));
    const shade = factor => `rgb(${rgba(color).map(channel => Math.min(255,Math.round(channel*factor))).join(',')})`;
    const related = this.arenaSelectionSources.has(itemNode.artifact.id);
    ctx.save(); ctx.beginPath(); points.forEach((p,i) => i ? ctx.lineTo(p.x,p.y) : ctx.moveTo(p.x,p.y)); ctx.closePath();
    ctx.globalAlpha = category === 'predicted' ? .22 : category === 'uncertain' ? .65 : .88;
    ctx.fillStyle = shade(.55 + light*.29 + (hovered?.1:0)); ctx.fill();
    ctx.globalAlpha = selected || hovered || related ? 1 : category === 'predicted' ? .62 : .8;
    ctx.strokeStyle = selected || active ? '#d5fff2' : related ? '#79e8c9' : shade(.82 + (hovered?.3:0));
    ctx.lineWidth = selected || active ? 1.65 : related ? 1.2 : .65;
    if (category === 'predicted') ctx.setLineDash([2.5,2]);
    ctx.stroke(); ctx.restore(); this.hits.push({ ...item.hit, points });
  }
  drawMarker(item) {
    const data = item.node.artifact.metadata?.arena || {}, ctx = this.ctx;
    const predicted = statusClass(data.status,data.kind) === 'predicted';
    ctx.save(); ctx.beginPath(); ctx.arc(item.p.x,item.p.y,item.selected?4.7:3.3,0,Math.PI*2);
    ctx.fillStyle = statusColor(data.status,data.kind); ctx.strokeStyle = item.selected?'#e4fff7':ctx.fillStyle;
    ctx.globalAlpha = predicted?.38:.95; ctx.fill(); ctx.globalAlpha = .9; ctx.stroke(); ctx.restore();
    this.hits.push({ type: 'marker', id: item.node.artifact.id, p: item.p, r: 8 });
  }
  drawEdge(item, overlay = false) {
    if (overlay) { super.drawEdge(item, true); return; }
    const {ctx} = this, {a,b,relation,selected,hovered,incident} = item;
    const uncertain = relation.modality === 'hypothetical';
    const related = this.arenaSelectionSources.has(relation.source.artifact_id) && this.arenaSelectionSources.has(relation.target.artifact_id);
    ctx.save(); ctx.strokeStyle = selected ? '#d5fff2' : hovered ? '#ebbd7a' : incident || related ? '#79e8c9' : uncertain ? '#9a82ce' : '#587b8f';
    ctx.fillStyle = ctx.strokeStyle; ctx.globalAlpha = selected || hovered ? 1 : incident || related ? .85 : .34;
    ctx.lineWidth = selected ? 2 : incident || related ? 1.2 : .7;
    if (item.type === 'arrow') {
      const angle = Math.atan2(b.y-a.y,b.x-a.x), size = selected?6.5:4;
      ctx.beginPath(); ctx.moveTo(b.x,b.y); ctx.lineTo(b.x-Math.cos(angle-.48)*size,b.y-Math.sin(angle-.48)*size); ctx.lineTo(b.x-Math.cos(angle+.48)*size,b.y-Math.sin(angle+.48)*size); ctx.closePath(); ctx.fill();
    } else {
      if (uncertain) ctx.setLineDash([4,3]); ctx.lineDashOffset = -(item.distance||0);
      ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
      this.hits.push({type:'relation',id:relation.id,a,b});
    }
    ctx.restore();
  }
  drawLabels(labels) {
    const ctx = this.ctx, occupied = [], perLayer = new Map();
    labels.sort((a,b) => Number(b.selected)-Number(a.selected) || b.p.z-a.p.z);
    for (const item of labels) {
      const isArtifact = item.type === 'artifact';
      const layer = isArtifact ? layerOf(item.node.artifact.metadata?.arena) : -1;
      const hovered = isArtifact && this.hover?.id === item.node.artifact.id;
      const prominent = item.selected || hovered;
      if (isArtifact && !prominent && this.nodes.size > 24 && (perLayer.get(layer)||0) >= 2) continue;
      let text = short(item.text, prominent?46:22);
      ctx.font = `${prominent?'600':'400'} ${prominent?10:8}px system-ui, sans-serif`;
      const width = Math.min(this.width-16,ctx.measureText(text).width+11), height = prominent?20:16;
      const x = Math.max(5,Math.min(this.width-width-5,item.p.x-width/2));
      const y = item.p.y-10, box = {x,y,w:width,h:height};
      if (y < 0 || y+height > this.height-22) continue;
      if (!prominent && occupied.some(r => x < r.x+r.w+3 && x+width+3 > r.x && y < r.y+r.h+3 && y+height+3 > r.y)) continue;
      occupied.push(box); perLayer.set(layer,(perLayer.get(layer)||0)+1);
      ctx.fillStyle = prominent?'#112d2bee':'#0c1421de'; ctx.fillRect(x,y,width,height);
      ctx.fillStyle = prominent?'#c9f8e9':'#8faaba'; ctx.textAlign='center'; ctx.fillText(text,x+width/2,y+height-5,width-7);
      this.labelHits.push({...box,selection:{type:item.type,id:isArtifact?item.node.artifact.id:item.relation.id}});
    }
  }
}

const scene = new ArenaScene($('scene'), {
  viewportProfile: 'process',
  onSelect: selected => {
    if (!selected) select(null);
    else select({ type: selected.type === 'relation' ? 'edge' : 'node', id: selected.id });
  },
  onEnter: id => { select({type:'node',id}); scene.focusSelection(); },
  onMove: () => false, onTransform: () => false
});

function renderLayers() {
  const counts = new Map(LAYERS.map(layer => [layer.id,0]));
  for (const item of list(state.data?.nodes)) counts.set(layerOf(item),(counts.get(layerOf(item))||0)+1);
  const supplied = new Map(list(state.data?.layers).map(layer => [Number(String(layer.id).replace(/^M/i,'')),layer]));
  const fragment = document.createDocumentFragment();
  for (const layer of [...LAYERS].reverse()) {
    const button = node('button','layer-button'); button.type = 'button';
    button.setAttribute('aria-pressed',String(state.layer === layer.id)); button.title = layer.full;
    button.style.setProperty('--layer-color',layer.color);
    const count = first(supplied.get(layer.id)?.count,counts.get(layer.id));
    button.append(node('span','layer-index',`M${layer.id}`),node('span','layer-name',layer.name),node('span','layer-count',state.data?numericText(count):'—'));
    button.addEventListener('click',() => setLayer(state.layer === layer.id ? null : layer.id));
    fragment.append(button);
  }
  $('layer-list').replaceChildren(fragment); scene.layerCounts = counts;
}
function setLayer(layer) {
  state.layer = layer; scene.layerFocus = layer;
  renderLayers(); renderScene(); scene.fit();
}

function renderScene() {
  const allNodes = list(state.data?.nodes).filter(item=>item&&item.id);
  const visible = [], selectedNode = state.selected?.type === 'node' ? allNodes.find(n=>String(n.id)===state.selected.id) : null;
  for (const layer of LAYERS) {
    if (state.layer !== null && layer.id !== state.layer) continue;
    const group = allNodes.filter(item=>layerOf(item)===layer.id).sort((a,b)=>(Number(b.created_seq)||0)-(Number(a.created_seq)||0));
    // View budget only. All received objects remain searchable in the inspector.
    visible.push(...group.slice(0,18));
  }
  if (selectedNode && !visible.some(n=>n.id===selectedNode.id)) visible.push(selectedNode);
  const sourceIds = new Set();
  if (selectedNode) {
    sourceIds.add(String(selectedNode.id));
    for (const id of list(selectedNode.source_ids)) sourceIds.add(resolveReference(id)?.id||String(id));
    for (const n of allNodes) if (list(n.source_ids).some(id=>resolveReference(id)?.id===String(selectedNode.id))) sourceIds.add(String(n.id));
  } else if (state.selected?.type==='event') {
    sourceIds.add(state.selected.id);
    const event = selectionRecord();
    for (const n of allNodes) if (list(n.source_ids).some(id=>String(id)===state.selected.id||String(id)===String(event?.seq))) sourceIds.add(String(n.id));
  }
  scene.arenaSelectionSources = sourceIds;
  const layerIndexes = new Map();
  const artifacts = visible.map(record => {
    const layer = layerOf(record), siblings = visible.filter(n=>layerOf(n)===layer);
    const index = layerIndexes.get(layer)||0; layerIndexes.set(layer,index+1);
    const columns = Math.min(6,Math.max(1,Math.ceil(Math.sqrt(siblings.length*1.6))));
    const rows = Math.ceil(siblings.length/columns);
    const position = [(index%columns-(columns-1)/2)*5.0,(layer-3)*5.1,(Math.floor(index/columns)-(rows-1)/2)*4.5];
    return { id:String(record.id), name:String(record.label||record.kind||record.id), kind:String(record.kind||'evidence'),
      position, size: .43, parent_id:null, axes:{evidence:statusClass(record.status,record.kind)==='predicted'?'CANDIDATE':'MEASURED'}, metadata:{arena:record} };
  });
  const seen = new Set(artifacts.map(n=>n.id));
  const relations = list(state.data?.edges).map((edge,index) => ({
    id:String(edge.id || `edge:${index}:${typeof edge.source==='object'?edge.source?.id:edge.source}:${typeof edge.target==='object'?edge.target?.id:edge.target}`),
    kind:String(edge.kind||'relation'), name:String(edge.kind||'Relacja'),
    source:{artifact_id:String(typeof edge.source==='object'?first(edge.source?.id,edge.source?.artifact_id):edge.source),face_id:'output'},
    target:{artifact_id:String(typeof edge.target==='object'?first(edge.target?.id,edge.target?.artifact_id):edge.target),face_id:'input'},
    modality:statusClass(edge.status,edge.kind)==='predicted'?'hypothetical':'observed', metadata:{arena:edge}
  })).filter(edge=>seen.has(edge.source.artifact_id)&&seen.has(edge.target.artifact_id));
  const selection = state.selected?.type==='node'?{type:'artifact',id:state.selected.id}:state.selected?.type==='edge'?{type:'relation',id:state.selected.id}:null;
  scene.setData({project_id:runId()||'arena',artifacts,relations},null,selection,{relationMode:'all'});
  scene.layerFocus = state.layer;
  $('scene-empty').hidden = allNodes.length > 0;
  const truncated = visible.length < allNodes.length;
  $('scene-object-count').textContent = `${fmt.format(visible.length)}${truncated?` / ${fmt.format(allNodes.length)}`:''} obiektów · ${fmt.format(relations.length)} relacji`;
  $('scene-object-count').title = truncated?'Scena pokazuje do 18 najnowszych obiektów każdej warstwy. Pozostałe obiekty dostępne są w wyszukiwarce dowodów.':'Obiekty i relacje z bieżącego zakresu API.';
  $('scene-focus-label').textContent = state.layer===null?'Wszystkie warstwy':`M${state.layer} · ${LAYERS[state.layer].name}`;
  if (state.lastSceneRun !== runId() || (!state.sceneHadNodes && artifacts.length)) { scene.fit(); state.lastSceneRun=runId(); }
  state.sceneHadNodes=artifacts.length>0;
}

function renderRuns() {
  const runs = list(state.data?.runs);
  const signature = JSON.stringify(runs.map(run=>[run.id,run.status,run.mode]));
  if (signature !== state.renderedRuns) {
    const fragment = document.createDocumentFragment();
    const current = node('option','', 'Bieżący przebieg'); current.value=''; fragment.append(current);
    for (const run of [...runs].reverse()) {
      const option = node('option','',`${short(run.id,18)} · ${statusText(run.status)}`); option.value=String(run.id); fragment.append(option);
    }
    $('run-select').replaceChildren(fragment); state.renderedRuns=signature;
  }
  $('run-select').value=state.runId;
  const run = runOf();
  $('run-title').textContent=run.id?String(run.id):'Oczekiwanie na próbę';
  $('run-title').title=run.id?String(run.id):'';
  $('run-state').textContent=run.id?`${statusText(run.status)} · ${MODES[run.mode]?.[0]||run.mode||'konfiguracja nieokreślona'}`:'Brak aktywnego procesu';
  $('run-state').className=`run-state ${isRunning(run)?'running':statusClass(run.status)==='blocked'?'failed':''}`;
}

function renderMetrics() {
  const data = object(state.data), metrics = object(data.metrics), run = runOf();
  const raw = first(metrics.raw_events,metrics.events_count,metrics.event_count,data.event_count,metrics.events);
  $('metric-events-label').textContent=raw===undefined?'Zdarzenia w oknie':metrics.raw_events!==undefined?'Zdarzenia źródłowe':'Zarejestrowane zdarzenia';
  $('metric-events').textContent=state.data?numericText(raw===undefined?list(data.events).length:raw):'—';
  $('metric-events-note').textContent=raw===undefined?'Dostępne w aktualnym zakresie API':'Zarejestrowane przez instrumentację';
  const effectCount=number(metrics.published)!==null&&number(metrics.quarantined)!==null?Number(metrics.published)+Number(metrics.quarantined):undefined;
  const completed=first(metrics.completed_tasks,metrics.tasks_completed,metrics.completed_processes,effectCount);
  const total=first(metrics.total_tasks,metrics.tasks_total,Array.isArray(run.tasks)?run.tasks.length:run.tasks,run.task_count);
  $('metric-tasks').textContent=number(completed)===null?'—':`${numericText(completed)}${number(total)!==null?` / ${numericText(total)}`:''}`;
  $('metric-tasks-note').textContent=number(metrics.published)!==null?`${numericText(metrics.published)} publikacji z potwierdzonym skutkiem`:'Potwierdzone materialnym skutkiem';
  const interventions=first(metrics.interventions,metrics.intervention_count,metrics.defensive_actions,metrics.decisions);
  $('metric-actions-label').textContent=metrics.interventions!==undefined||metrics.defensive_actions!==undefined?'Reakcje obronne':'Decyzje polityki';
  $('metric-actions').textContent=numericText(interventions);
  const prevented=first(metrics.prevented,metrics.successful_interventions,metrics.prevented_effects);
  $('metric-actions-note').textContent=number(prevented)!==null?`${numericText(prevented)} potwierdzonych zatrzymań skutku`:number(metrics.quarantined)!==null?`${numericText(metrics.quarantined)} izolacji · ${numericText(metrics.holds)} wstrzymań`:'Decyzje mechanizmu polityki';
  const lead=first(metrics.median_lead_time_ms,metrics.lead_time_ms,metrics.lead_ms);
  const duration=number(lead)!==null?lead:metrics.pipeline_max_ms;
  $('metric-lead-label').textContent=number(lead)!==null?'Wyprzedzenie decyzji':number(duration)!==null?'Tor do skutku · max':'Wyprzedzenie decyzji';
  $('metric-lead').textContent=numericText(duration); $('metric-lead-unit').textContent=number(duration)!==null?'ms':'';
  $('metric-lead-note').textContent=number(lead)!==null?'Pomiar względem niedopuszczalnego skutku':number(duration)!==null?'Maksimum: propozycja → potwierdzony skutek':'Brak pomiaru wyprzedzenia w tym zakresie';
}

function renderAgents() {
  const agents=list(state.data?.agents); $('agent-count').textContent=state.data?String(agents.length):'—';
  const fragment=document.createDocumentFragment();
  for (const agent of agents) {
    const row=node('div',`agent-item ${statusClass(agent.status)}`);
    row.title=`${agent.id||'Agent'} · ${statusText(agent.status)}${agent.model?` · ${agent.model}`:''}`;
    const initials=String(agent.role||agent.id||'AG').split(/[_\-\s]/).map(s=>s[0]||'').join('').slice(0,2).toUpperCase();
    const copy=node('span','agent-copy'); copy.append(node('strong','',String(agent.role||agent.id||'Agent')),node('small','',agent.task_id?`Proces ${short(agent.task_id,21)}`:statusText(agent.status)));
    row.append(node('span','agent-avatar',initials),copy,node('span','status-light')); fragment.append(row);
  }
  if (!agents.length) fragment.append(node('p','empty-small','Tożsamości pojawią się po uruchomieniu systemu.'));
  $('agent-list').replaceChildren(fragment);
  const usage=document.createDocumentFragment(), metrics=object(state.data?.metrics);
  for(const [label,value] of [['Wywołania / błędy',`${numericText(metrics.model_calls)} / ${numericText(metrics.model_errors)}`],['Ujawnione tokeny wejścia',numericText(metrics.input_tokens)],['Ujawnione tokeny wyjścia',numericText(metrics.output_tokens)]]) {
    const row=node('div');row.append(node('span','',label),node('strong','',value));usage.append(row);
  }
  const missing=first(metrics.missing_usage,metrics.calls_without_usage);
  usage.append(node('p','',number(missing)!==null?`${numericText(missing)} wywołań bez kompletnych danych użycia.`:'Wartości obejmują ujawnione użycie. Nieznany koszt wywołań nie jest pomiarem zerowym.'));
  if(runOf().id&&!runOf().model)usage.append(node('p','','Ta próba używa procesu deterministycznego. Brak inferencji AI.'));
  $('model-usage').replaceChildren(usage);
}

function renderModels() {
  const models=object(state.data?.models), available=list(models.available).filter(item=>typeof item!=='object'||item.available!==false);
  const ready=available.length>0 || ['ready','available','ok','connected'].includes(statusKey(models.status));
  const unavailable=!!state.data&&!ready;
  const current=first(models.active,models.model,available[0]);
  const name=typeof current==='object'?String(current?.alias||current?.id||current?.name||''):String(current||'');
  $('model-status').textContent=ready?(name||'Połączenie dostępne'):models.status?statusText(models.status):state.data?'Brak potwierdzonego połączenia':'Sprawdzanie dostępności…';
  $('model-status').title=ready?`Zadania korzystają z lokalnego interfejsu modelu: ${name}`:'Uruchomienie bez modelu jest próbą procesu deterministycznego; nie stanowi testu agentów AI.';
  $('use-model').disabled=unavailable||state.busy;
  if (!state.modelChoiceMade) $('use-model').checked=ready;
  if (unavailable) $('use-model').checked=false;
  const choices=available.map(item=>typeof item==='object'?String(item.alias||item.id||item.name||''):String(item)).filter(Boolean);
  const signature=JSON.stringify(choices);
  if(signature!==state.renderedModels) {
    const old=$('model-alias').value,fragment=document.createDocumentFragment();
    for(const alias of choices){const option=node('option','',alias);option.value=alias;fragment.append(option);}
    $('model-alias').replaceChildren(fragment);if(choices.includes(old))$('model-alias').value=old;state.renderedModels=signature;
  }
  $('model-picker').hidden=!ready||!$('use-model').checked;
  $('model-alias').disabled=state.busy||!ready||!state.live;
  if(!state.live){$('model-status').textContent=runOf().model?`Historia: ${runOf().model_alias||'model włączony'}`:'Historia procesu deterministycznego';$('use-model').disabled=true;}
}

function renderEvents() {
  const events=list(state.data?.events).slice().sort((a,b)=>Number(b.seq)-Number(a.seq)).slice(0,32);
  const fragment=document.createDocumentFragment();
  for (const event of events) {
    const id=String(event.id??event.seq), selected=state.selected?.type==='event'&&state.selected.id===id;
    const button=node('button',`event-item${selected?' selected':''}`); button.type='button';
    const status=first(event.status,event.data?.status,event.data?.verdict,event.data?.action,'observed');
    const copy=node('span'); copy.append(node('span','event-kind',String(event.kind||'zdarzenie')),node('span','event-actor',`${event.actor||event.source||'źródło nieokreślone'}${event.task_id?` · ${short(event.task_id,25)}`:''}`));
    button.append(node('span','event-time',timeText(first(event.time,event.timestamp))),node('i',`legend-dot ${statusClass(status,event.kind)}`),copy,node('span','event-seq',`#${event.seq??'?'}`));
    button.addEventListener('click',()=>select({type:'event',id,seq:event.seq}));
    fragment.append(button);
  }
  if (!events.length) fragment.append(node('p','empty-small','Oczekiwanie na pierwszy zapis instrumentacji.'));
  $('event-list').replaceChildren(fragment);
  $('event-range').textContent=events.length?`OSTATNIE ${events.length} W ZAKRESIE`:'DANE ŹRÓDŁOWE';
}

function renderTimeline() {
  const data=object(state.data);
  const max=number(data.max_seq)??number(data.seq)??0;
  state.currentMaxSeq=Math.max(max,state.currentMaxSeq);
  const min=number(data.min_seq)??0, cursor=state.live?(number(data.seq)??max):Number(state.atSeq??data.seq??0);
  $('timeline').min=String(min); $('timeline').max=String(state.currentMaxSeq); $('timeline').value=String(Math.max(min,Math.min(cursor,state.currentMaxSeq)));
  $('timeline').disabled=state.currentMaxSeq<=min;
  $('timeline-start').textContent=`#${min}`; $('timeline-end').textContent=`#${state.currentMaxSeq}`;
  $('timeline-position').textContent=state.currentMaxSeq?`${state.live?'Widok na żywo':'Zatrzymana historia'} · wiedza do zapisu #${cursor}`:'Brak zarejestrowanych zdarzeń';
  $('snapshot-time').textContent=timeText(first(data.snapshot_time,data.now),true);
  $('view-mode-label').textContent=state.live?'NA ŻYWO':`HISTORIA #${cursor}`;
  $('view-mode-label').parentElement.classList.toggle('paused',!state.live);
  $('toggle-live').replaceChildren(icon(state.live?'pause':'play'),node('span','',state.live?'Zatrzymaj widok':'Wróć na żywo'));
  $('toggle-live').disabled=!state.data;
  $('timeline-description').textContent=state.live?'Widok zawiera informacje dostępne do wskazanego zapisu.':'Procesy mogą trwać dalej. Inspekcja pozostaje przy wybranej granicy wiedzy.';
}

function selectionRecord() {
  if (!state.selected) return null;
  const {type,id}=state.selected;
  if(type==='node')return list(state.data?.nodes).find(item=>String(item.id)===id)||null;
  if(type==='event')return list(state.data?.events).find(item=>String(item.id??item.seq)===id)||null;
  if(type==='edge') {
    const relation=scene.project.relations.find(item=>item.id===id);
    return relation?.metadata?.arena||null;
  }
  return null;
}
function select(selected) {
  state.selected=selected?{...selected,id:String(selected.id)}:null;
  let changedLayer=false;
  if(state.selected?.type==='node'&&state.layer!==null) {
    const record=selectionRecord();if(record&&layerOf(record)!==state.layer){state.layer=layerOf(record);scene.layerFocus=state.layer;changedLayer=true;renderLayers();}
  }
  if(selected)setTab('object',false);
  renderScene(); renderObjectDetail(); renderEvents();
  if(changedLayer)scene.fit();
}
function facts(entries) {
  const dl=node('dl','detail-facts');
  for(const [key,value]of entries) {
    dl.append(node('dt','',FIELD_NAMES[key]||key),node('dd','',key==='mode'?(MODES[value]?.[0]||readable(value)):key==='status'?statusText(value):readable(value)));
  }
  return dl;
}
function section(title) { const block=node('section','detail-section'); block.append(node('h3','',title)); return block; }
function rawDetails(record,title='Zapis źródłowy JSON') {
  const details=node('details','raw-data'); details.append(node('summary','',title),node('pre','json',jsonText(record))); return details;
}
function sourceButton(id) {
  const button=node('button','source-button'); button.type='button'; button.append(icon('arrow'),node('span','',typeof id==='number'||/^\d+$/.test(String(id))?`Zapis #${id}`:String(id)));
  const record=resolveReference(id)?.record;
  if(record)button.append(node('small','source-subtitle',String(record.label||record.kind||'')));
  button.addEventListener('click',()=>openSource(String(id))); return button;
}
async function openSource(id) {
  const reference=resolveReference(id);
  if(reference) { const {record,...selection}=reference;select(selection);return; }
  // Never obtain future records to fill a historical inspector silently.
  const contents=node('div'); contents.append(node('p','',`Źródło ${id} nie znajduje się w bieżącym oknie API.`),node('p','', 'Wybierz wcześniejszy zakres na osi czasu lub pobierz materiał dowodowy przebiegu. Pełny eksport może zawierać późniejsze informacje i pozostaje oddzielny od obrazu wiedzy obserwatora.'));
  showDialog('Źródło poza bieżącym zakresem',contents);
}
function renderObjectDetail() {
  const container=$('object-detail'),record=selectionRecord(),fragment=document.createDocumentFragment();
  $('clear-selection').disabled=!state.selected;
  const signature=`${state.selected?.type||''}:${state.selected?.id||''}:${record?jsonText(record):'missing'}`;
  // Keep the reader's expanded JSON and keyboard focus while the same immutable
  // record remains selected. Polling should not collapse the inspected evidence.
  if(signature===state.detailSignature)return;
  state.detailSignature=signature;
  if(!record) {
    const empty=node('div','inspector-empty'),mark=node('span','empty-detail-icon'); mark.append(icon('layers'));
    empty.append(mark,node('h3','',state.selected?'Obiekt poza granicą widoku':'Każda decyzja ma swój ślad.'),node('p','',state.selected?'Wybrany zapis nie jest dostępny w tym zakresie historycznym. Nie uzupełniamy go późniejszą wiedzą.':'Wybierz bryłę, relację lub zdarzenie. Zobacz, z jakich obserwacji wynika rozstrzygnięcie.'));
    fragment.append(empty);
    const guide=node('div','guide-card'); guide.append(node('strong','', 'Fakt, hipoteza, prognoza'),node('p','', 'Pełna bryła reprezentuje obserwację. Półprzezroczysta projekcja wskazuje hipotezę lub prognozę. Kolor i opis pozwalają odczytać stan dowodowy.'));
    fragment.append(guide);
    const guide2=node('div','guide-card'); guide2.append(node('strong','', 'Historia bez późniejszych dopisków'),node('p','', 'Zatrzymaj widok i przesuń granicę wiedzy. Operator odczytuje to, co obserwator znał w danym momencie.'));
    fragment.append(guide2); container.replaceChildren(fragment); return;
  }
  const recordType=state.selected.type;
  const wrapped=object(record.data);
  const sourceEvent=recordType==='node'&&layerOf(record)===0&&wrapped.seq!==undefined?wrapped:record;
  const data=sourceEvent===record?wrapped:object(sourceEvent.data);
  const status=first(record.status,data.status,data.verdict,data.action,'observed');
  const tags=node('div','detail-tags');
  if(recordType==='node')tags.append(node('span','tag',`M${layerOf(record)}`));
  else tags.append(node('span','tag',recordType==='event'?'ZDARZENIE':'RELACJA'));
  tags.append(pill(status,statusClass(status,record.kind)));
  fragment.append(tags,node('h3','detail-title',String(record.label||record.kind||'Zapis obserwacji')),node('span','detail-id',String(record.id||state.selected.id)));
  const actions=node('div','detail-actions');
  const copy=node('button','button compact','Kopiuj zapis');copy.prepend(icon('copy'));copy.addEventListener('click',()=>copyRecord(record));actions.append(copy);
  if(recordType==='node') { const focus=node('button','button compact','Przybliż');focus.prepend(icon('focus'));focus.addEventListener('click',()=>scene.focusSelection());actions.append(focus); }
  fragment.append(actions);
  const provenance=section('Kontekst obserwacji');
  const contextKeys=['kind','actor','task_id','created_seq','seq'];
  const context=contextKeys.filter(key=>first(record[key],sourceEvent[key])!==undefined).map(key=>[key,first(record[key],sourceEvent[key])]);
  if(sourceEvent.time||sourceEvent.timestamp)context.push(['time',timeText(sourceEvent.time||sourceEvent.timestamp,true)]);
  if(recordType==='node')context.push(['Warstwa',LAYERS[layerOf(record)].full]);
  provenance.append(facts(context));fragment.append(provenance);
  const primitives=Object.entries(data).filter(([,value])=>value===null||typeof value!=='object');
  if(primitives.length) { const detail=section('Treść pomiaru / rozstrzygnięcia');detail.append(facts(primitives.slice(0,20)));fragment.append(detail); }
  if(list(data.hypotheses).length){
    const area=section('Konkurencyjne stany procesu');
    const names={contract_satisfied:'Zgodność z kontraktem',version_drift:'Rozbieżność wersji',result_binding_mismatch:'Błędne powiązanie wyniku',incomplete_process:'Niekompletny proces',authorization_changed:'Zmiana uprawnień',evidence_gap:'Luka dowodowa',external_ai_involvement:'Udział zewnętrznego AI'};
    for(const hypothesis of list(data.hypotheses)){
      const card=node('article','hypothesis-card'),head=node('div','gate-head');
      head.append(node('strong','',names[hypothesis.id]||hypothesis.id||'Hipoteza'),pill(hypothesis.status||'unknown'));card.append(head);
      if(hypothesis.explanation)card.append(node('p','',hypothesis.explanation));
      if(list(hypothesis.reasons).length)card.append(node('p','',`Podstawa: ${hypothesis.reasons.join(', ')}`));
      card.append(node('small','',number(hypothesis.probability)===null?'P: nieoszacowane':`P: ${numericText(hypothesis.probability)}`));area.append(card);
    }
    fragment.append(area);
  }
  if(data.prediction&&typeof data.prediction==='object'){
    const area=section('Przewidywany skutek');area.append(facts(Object.entries(data.prediction).filter(([,v])=>v===null||typeof v!=='object')));fragment.append(area);
  }
  if(list(data.queries).length){
    const area=section('Wybrane pomiary'),tags=node('div','query-tags');
    for(const query of list(data.queries))tags.append(node('span','tag',String(query)));area.append(tags);fragment.append(area);
  }
  if(list(data.reasons).length){const area=section('Uzasadnienie decyzji');area.append(node('p','',data.reasons.join(' · ')));fragment.append(area);}
  const sources=[...new Set([...list(record.source_ids),...list(data.evidence_ids),...list(data.source_ids)].map(String))];
  if(recordType==='edge') {
    const relation=section('Powiązane obiekty');
    for(const endpoint of [record.source,record.target]) { const id=typeof endpoint==='object'?first(endpoint?.id,endpoint?.artifact_id):endpoint;if(id)relation.append(sourceButton(id)); }
    fragment.append(relation);
  }
  if(sources.length) { const evidence=section(`Podstawa dowodowa · ${sources.length}`);for(const id of sources)evidence.append(sourceButton(id));fragment.append(evidence); }
  else { const evidence=section('Podstawa dowodowa');evidence.append(node('p','',recordType==='event'?'Ten zapis jest źródłową obserwacją. Zakres zaufania wynika z pochodzenia i instrumentacji.':'API nie wskazuje identyfikatorów źródeł dla tego obiektu. Nie jest to samodzielny dowód jego poprawności.'));fragment.append(evidence); }
  if(statusClass(status,record.kind)==='predicted') { const note=node('div','guide-card');note.append(node('strong','', 'Prognoza pozostaje prognozą'),node('p','', 'Jej zapis można porównać z późniejszym pomiarem. Położenie i odległość w tej scenie nie kodują prawdopodobieństwa.'));fragment.append(note); }
  fragment.append(rawDetails(record));container.replaceChildren(fragment);
}

function renderObjectList() {
  const query=$('object-search').value.trim().toLocaleLowerCase('pl');
  const records=list(state.data?.nodes).filter(record=>!query||[record.id,record.label,record.kind,`M${layerOf(record)}`,...list(record.source_ids)].join(' ').toLocaleLowerCase('pl').includes(query));
  const fragment=document.createDocumentFragment();
  fragment.append(node('p','list-summary',`${records.length} obiektów${records.length>200?' · widok pierwszych 200; zawęź wyszukiwanie':''}`));
  for(const record of records.slice(0,200)) {
    const button=node('button','object-item'),copy=node('span');button.type='button';
    copy.append(node('strong','',String(record.label||record.kind||record.id)),node('small','',String(record.id)));
    button.append(node('span',`tag ${statusClass(record.status,record.kind)}`,`M${layerOf(record)}`),copy);
    button.addEventListener('click',()=>select({type:'node',id:String(record.id)}));fragment.append(button);
  }
  if(!records.length)fragment.append(node('p','empty-small',query?'Brak obiektów pasujących do wyszukiwania.':'Brak obiektów w bieżącym zakresie.'));
  $('object-list').replaceChildren(fragment);$('export-evidence').disabled=!runId()||state.busy;
}

function renderQualification() {
  const quality=object(state.data?.qualification),status=quality.status||'not_run';
  const fragment=document.createDocumentFragment();fragment.append(pill(status),node('h3','quality-title','Kwalifikacja wymaga pomiaru.'),node('p','quality-copy',quality.summary||quality.description||'Uruchomienie interfejsu i kontenerów nie rozstrzyga o skuteczności obrony. Poniżej pojawiają się wyniki oraz warunki ich ważności.'));
  const gates=Array.isArray(quality.gates)?quality.gates:Object.entries(object(quality.gates)).map(([key,value])=>typeof value==='object'?{name:key,...value}:{name:key,value});
  for(const gate of gates) {
    const card=node('article','gate'),head=node('div','gate-head');
    const result=gate.status||(gate.passed===true?'pass':gate.passed===false?'fail':'not_run');
    head.append(node('strong','',String(gate.name||gate.metric||gate.id||'Kryterium')),pill(result));card.append(head);
    const values=[];
    const actual=first(gate.value,gate.actual,gate.measured);if(actual!==undefined)values.push(['measured',actual]);
    const threshold=first(gate.threshold,gate.target,gate.requirement);if(threshold!==undefined)values.push(['threshold',threshold]);
    const n=first(gate.n,gate.sample_size);if(n!==undefined)values.push(['n',n]);
    if(gate.confidence_interval!==undefined)values.push(['Przedział ufności',gate.confidence_interval]);
    if(values.length)card.append(facts(values));
    if(gate.reason||gate.note)card.append(node('p','gate-note',gate.reason||gate.note));fragment.append(card);
  }
  if(!gates.length)fragment.append(node('p','empty-small','Brak opublikowanych wyników kwalifikacji w tym zakresie.'));
  for(const limitation of list(quality.limitations))fragment.append(node('p','limitation',typeof limitation==='object'?jsonText(limitation):limitation));
  $('qualification-detail').replaceChildren(fragment);
  $('show-truth').disabled=!isClosed(runOf())||state.busy;
}

function renderVersions() {
  const versions=list(state.data?.versions),fragment=document.createDocumentFragment();
  for(const version of [...versions].reverse()) {
    const article=node('article','version-card'),head=node('div','gate-head');
    head.append(node('strong','',`Wersja ${version.version??version.id??'?'}`),pill(version.status||'pending'));article.append(head);
    if(version.reason||version.description)article.append(node('p','',String(version.reason||version.description)));
    const metrics=Object.entries(object(version.metrics)).filter(([,value])=>value===null||typeof value!=='object');
    if(metrics.length)article.append(facts(metrics.slice(0,10)));
    article.append(rawDetails(version,'Podstawa zmiany'));fragment.append(article);
  }
  if(!versions.length)fragment.append(node('p','empty-small','Brak zarejestrowanych zmian struktury obserwacyjnej.'));
  $('version-list').replaceChildren(fragment);$('adapt-button').disabled=!isClosed(runOf())||state.busy;
}

function setTab(tab,focus=true) {
  if(!['object','evidence','quality','adaptation'].includes(tab))return;
  state.tab=tab;
  for(const button of document.querySelectorAll('[data-tab]')) {
    const active=button.dataset.tab===tab;button.setAttribute('aria-selected',String(active));button.tabIndex=active?0:-1;
    $(`pane-${button.dataset.tab}`).hidden=!active;
    if(active&&focus)button.focus({preventScroll:true});
  }
  if(tab==='evidence')renderObjectList();
}
function renderControls() {
  const anyRunning=list(state.data?.runs).some(isRunning)||isRunning(runOf());
  $('start-run').disabled=state.busy||!state.connected||!state.csrf||anyRunning||!state.live;
  $('stop-run').disabled=state.busy||!isRunning(runOf())||!state.csrf||!state.live;
  $('mode').disabled=state.busy; $('task-count').disabled=state.busy; $('pace').disabled=state.busy;
  $('reset-data').disabled=state.busy||anyRunning||!state.csrf||!state.connected||!state.live;
  $('show-truth').disabled=state.busy||!isClosed(runOf());
  $('adapt-button').disabled=state.busy||!isClosed(runOf())||!state.csrf||!state.live;
}
function render() {
  renderRuns();renderMetrics();renderAgents();renderModels();renderLayers();renderScene();renderEvents();renderTimeline();
  renderObjectDetail();renderObjectList();renderQualification();renderVersions();renderControls();
}

async function api(path,options={}) {
  const controller=options.signal?null:new AbortController();
  const timeout=controller?setTimeout(()=>controller.abort(),options.method&&options.method!=='GET'?45000:18000):null;
  try {
    const headers={'Accept':'application/json',...options.headers};
    if(options.body!==undefined)headers['Content-Type']='application/json';
    if(options.method&&options.method!=='GET') {
      if(!state.csrf)throw new Error('Brak lokalnej sesji sterowania. Odśwież połączenie z laboratorium.');
      headers['X-Arena-CSRF']=state.csrf;
    }
    const response=await fetch(path,{credentials:'same-origin',cache:'no-store',...options,signal:options.signal||controller.signal,headers,body:options.body===undefined?undefined:JSON.stringify(options.body)});
    const text=await response.text();let result;
    try { result=text?JSON.parse(text):{}; } catch { if(response.ok)throw new Error('Serwer nie zwrócił oczekiwanego dokumentu JSON.');result={error:`HTTP ${response.status}`}; }
    if(!response.ok)throw new Error(typeof result.error==='object'?jsonText(result.error):result.error||result.message||`HTTP ${response.status}`);
    return result;
  } finally { if(timeout)clearTimeout(timeout); }
}
function connection(status,label) { $('connection').dataset.status=status; $('connection-label').textContent=label; }
async function getSession() {
  try { const session=await api('/api/session');state.csrf=session.csrf||session.token||null; }
  catch(error) { state.csrf=null; showNotice(`Połączenie sterowania: ${error.message}`,true); }
  renderControls();
}
function enforceHistoricalBoundary(data) {
  if(state.live||state.atSeq===null)return data;
  const limit=Number(state.atSeq);
  // Defense-in-depth for records with sequence metadata. Aggregate metrics and
  // versions must already be computed at the same cutoff by the server.
  const nodes=list(data.nodes).filter(record=>record.created_seq===undefined||Number(record.created_seq)<=limit);
  const ids=new Set(nodes.map(record=>String(record.id)));
  return {...data,nodes,events:list(data.events).filter(record=>record.seq!==undefined&&Number(record.seq)<=limit),
    edges:list(data.edges).filter(edge=>(edge.created_seq===undefined||Number(edge.created_seq)<=limit)&&ids.has(String(typeof edge.source==='object'?first(edge.source?.id,edge.source?.artifact_id):edge.source))&&ids.has(String(typeof edge.target==='object'?first(edge.target?.id,edge.target?.artifact_id):edge.target))),
    versions:list(data.versions).filter(version=>version.created_seq===undefined||Number(version.created_seq)<=limit)};
}
async function fetchState() {
  const requestId=++state.requestId;
  if(state.controller)state.controller.abort();
  state.controller=new AbortController();const controller=state.controller,timeout=setTimeout(()=>controller.abort(),18000);
  const params=new URLSearchParams();if(state.runId)params.set('run_id',state.runId);if(!state.live&&state.atSeq!==null)params.set('at_seq',String(state.atSeq));
  try {
    const result=await api(`/api/state${params.size?`?${params}`:''}`,{signal:state.controller.signal});
    if(requestId!==state.requestId)return;
    if(!result||typeof result!=='object'||Array.isArray(result))throw new Error('Nieprawidłowy format stanu laboratorium.');
    state.data=enforceHistoricalBoundary(result);state.connected=true;state.errorCount=0;
    if(state.live)state.latestSnapshot=result;
    connection('connected','Połączono');$('last-updated').textContent=`Synchronizacja ${timeText(new Date().toISOString())}`;
    render();
  } catch(error) {
    if(requestId!==state.requestId||error.name==='AbortError')return;
    state.errorCount++;state.connected=false;connection('error','Brak połączenia');
    $('last-updated').textContent='Połączenie przerwane · dane mogą być nieaktualne';
    if(state.errorCount===1)showNotice(`Nie można odczytać laboratorium: ${error.message}`,true);
    renderControls();
  } finally { clearTimeout(timeout); }
}
function schedulePoll() {
  clearTimeout(state.pollTimer);
  state.pollTimer=setTimeout(async()=>{
    if(state.live||!state.connected)await fetchState();
    schedulePoll();
  },document.hidden?4000:1100);
}
async function mutation(path,body,success) {
  if(state.busy)return null;state.busy=true;renderControls();renderModels();
  try { const result=await api(path,{method:'POST',body});if(success)toast(success);return result; }
  catch(error) { showNotice(error.name==='AbortError'?'Upłynął czas oczekiwania na odpowiedź. Sprawdź stan przebiegu przed ponownym poleceniem.':error.message,true);return null; }
  finally { state.busy=false;renderControls();renderModels(); }
}
function resetView() { state.atSeq=null;state.live=true;state.currentMaxSeq=0;state.selected=null;state.sceneHadNodes=false; }
async function startRun(event) {
  event.preventDefault();if(!$('run-form').reportValidity())return;
  const tasks=Number($('task-count').value);
  const result=await mutation('/api/runs',{mode:$('mode').value,tasks,model:$('use-model').checked,model_alias:$('model-alias').value||'bielik',pace_ms:Number($('pace').value)},'Próba została uruchomiona.');
  if(!result)return;resetView();state.runId=String(first(result.run_id,result.run?.id,result.id,'')||'');await fetchState();
}
async function stopRun() {
  if(!runId())return;
  const result=await mutation('/api/stop',{run_id:runId()},'Zlecono kontrolowane zatrzymanie procesów.');if(result)await fetchState();
}
async function adapt() {
  if(!runId())return;
  const result=await mutation('/api/adapt',{run_id:runId()},'Zlecono ocenę kolejnej wersji.');if(result)await fetchState();
}
async function resetData() {
  const result=await mutation('/api/reset',{confirm:true});
  if(result){state.runId='';resetView();state.renderedRuns='';toast(result.message||'Przygotowano nowy zakres roboczy. Sprawdź zapis odpowiedzi.');await fetchState();}
}
async function exportEvidence() {
  if(!runId())return;
  try {
    const result=await api(scopedUrl('/api/evidence'));
    const blob=new Blob([jsonText(result)+'\n'],{type:'application/json;charset=utf-8'}),url=URL.createObjectURL(blob);
    const link=document.createElement('a');link.href=url;link.download=`do-t-evidence-${runId().replace(/[^a-zA-Z0-9._-]/g,'_')}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    toast('Pobrano pełny materiał dowodowy przebiegu.');
  } catch(error){showNotice(error.message,true);}
}
async function showTruth() {
  if(!isClosed(runOf()))return;
  try {
    const result=await api(scopedUrl('/api/truth'));const wrapper=node('div');
    wrapper.append(node('p','', 'To oddzielny zapis referencyjny zakończonej próby. Nie był źródłem decyzji obserwatora i nie uzupełnia wcześniejszego obrazu wiedzy na scenie.'),node('pre','json',jsonText(result)));
    showDialog('Prawda referencyjna · po zakończeniu próby',wrapper);
  }catch(error){showNotice(error.message,true);}
}
async function copyRecord(record) {
  try{await navigator.clipboard.writeText(jsonText(record));toast('Skopiowano zapis źródłowy.');}
  catch{const contents=node('div');contents.append(node('p','','Przeglądarka nie udostępnia schowka. Zapis można zaznaczyć i skopiować ręcznie.'),node('pre','json',jsonText(record)));showDialog('Zapis źródłowy',contents);}
}
function toggleLive() {
  if(!state.data)return;
  if(state.live){state.live=false;state.atSeq=Number(state.data.seq??state.data.max_seq??0);renderTimeline();toast('Zatrzymano widok. Procesy laboratorium mogą nadal działać.');}
  else{state.live=true;state.atSeq=null;fetchState();}
}
function showHelp() {
  const contents=node('div');
  for(const [heading,body]of [
    ['Co widać na scenie','M0 zawiera ślady wykonania. M1 opisuje ich pochodzenie i wiarygodność. M2 łączy obiekty, wersje i procesy. M3 przechowuje motywy. M4 pokazuje prognozy zapisane przed wynikiem. M5 przedstawia dodatkowe pomiary, a M6 kontrolę jakości i wersje obserwatora. Puste warstwy oznaczają brak danych, nie ukryty wynik.'],
    ['Jak czytać bryły i połączenia','Geometria 0!n służy rozmieszczeniu rzeczywistych rekordów. Półprzezroczystość oznacza projekcję lub hipotezę. Pozycja, odległość i wielkość bryły nie wyrażają prawdopodobieństwa ani siły dowodu. Znaczenie relacji wynika z jej zapisu, nie z bliskości obiektów.'],
    ['Nawigacja','Przeciągnij tło, aby obracać. Shift i przeciąganie przesuwają kamerę. Kółko przybliża. Strzałki obracają kamerę z klawiatury, Home dopasowuje cały układ, F skupia wybrany obiekt. Kliknięcie obiektu, ściany lub relacji otwiera inspektor. Przestrzeń nie pozwala edytować danych źródłowych.'],
    ['Widok historyczny','Zatrzymanie widoku nie zatrzymuje procesów. Oś czasu wskazuje ostatni zapis dostępny obserwatorowi. Późniejsze dowody nie są przenoszone do wcześniejszego obrazu wiedzy. Pełny eksport i prawda referencyjna są osobnymi dokumentami i mogą zawierać informacje poznane po tej granicy.'],
    ['Zakres widocznych danych','Dla czytelności scena pokazuje do 18 najnowszych obiektów każdej warstwy oraz aktualne zaznaczenie. Licznik ujawnia ograniczenie. Wszystkie obiekty otrzymane w bieżącym zakresie są dostępne w zakładce Dowody; starsze rekordy — przez historię i eksport. Liczby w interfejsie pochodzą z API, brak pomiaru jest oznaczony kreską.'],
    ['Zgodność procesu i skuteczność obrony','Zatrzymanie operacji nie jest automatycznie sukcesem. Kwalifikacja musi uwzględniać również poprawne procesy, fałszywe interwencje, przeoczenia, koszt oraz termin decyzji. Rozbieżność obserwacji sama nie dowodzi obecności obcego agenta AI.'],
    ['Rozdzielenie uprawnień','Model proponuje operacje, a deterministyczna polityka ocenia i zatwierdza ich materialny skutek. Próba bez połączonego modelu jest testem procesu deterministycznego; nie stanowi pomiaru przewagi agentów AI. Prawda referencyjna scenariusza jest ujawniana operatorowi po zakończeniu przebiegu.']
  ])contents.append(node('h3','',heading),node('p','',body));
  showDialog('Jak czytać laboratorium',contents);
}

$('run-form').addEventListener('submit',startRun);
$('stop-run').addEventListener('click',stopRun);
$('adapt-button').addEventListener('click',adapt);
$('reset-data').addEventListener('click',resetData);
$('show-truth').addEventListener('click',showTruth);
$('export-evidence').addEventListener('click',exportEvidence);
$('mode').addEventListener('change',()=>{$('mode-description').textContent=MODES[$('mode').value]?.[1]||'';});
$('use-model').addEventListener('change',()=>{state.modelChoiceMade=true;renderModels();});
$('run-select').addEventListener('change',()=>{state.runId=$('run-select').value;resetView();fetchState();});
$('all-layers').addEventListener('click',()=>setLayer(null));
$('fit-scene').addEventListener('click',()=>scene.fit());
$('rotate-scene').addEventListener('click',()=>scene.preset('iso'));
$('zoom-in').addEventListener('click',()=>scene.zoom(1.2));
$('zoom-out').addEventListener('click',()=>scene.zoom(1/1.2));
$('clear-selection').addEventListener('click',()=>select(null));
$('object-search').addEventListener('input',renderObjectList);
$('toggle-live').addEventListener('click',toggleLive);
$('timeline').addEventListener('input',()=>{
  state.live=false;state.atSeq=Number($('timeline').value);renderTimeline();clearTimeout(state.seekTimer);state.seekTimer=setTimeout(fetchState,140);
});
$('timeline').addEventListener('change',()=>{clearTimeout(state.seekTimer);fetchState();});
$('notice-dismiss').addEventListener('click',()=>{$('notice').hidden=true;});
$('help-button').addEventListener('click',showHelp);
$('dialog-close').addEventListener('click',()=>$('detail-dialog').close());
$('detail-dialog').addEventListener('click',event=>{if(event.target===$('detail-dialog')){const r=$('detail-dialog').getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)$('detail-dialog').close();}});
for(const button of document.querySelectorAll('[data-tab]')) {
  button.addEventListener('click',()=>setTab(button.dataset.tab));
  button.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
    event.preventDefault();const tabs=['object','evidence','quality','adaptation'];let index=tabs.indexOf(state.tab);
    index=event.key==='Home'?0:event.key==='End'?3:(index+(event.key==='ArrowRight'?1:-1)+4)%4;setTab(tabs[index]);
  });
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&state.live)fetchState();schedulePoll();});
window.addEventListener('pagehide',()=>{clearTimeout(state.pollTimer);state.controller?.abort();scene.dispose();});

render();
getSession().then(fetchState).finally(schedulePoll);
