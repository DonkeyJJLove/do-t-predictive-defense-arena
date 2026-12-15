/* A read-only report. Nothing in this module changes the live observer,
   experiment, evidence, inspector selection or current playback position. */
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => {
  const part = document.createElement(tag);
  if (cls) part.className = cls;
  if (text !== undefined) part.textContent = text;
  return part;
};
const icon = name => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  use.setAttribute('href', '#i-' + name);
  svg.setAttribute('aria-hidden', 'true');
  svg.append(use);
  return svg;
};
function button(cls, label, action) {
  const control = el('button', cls, label);
  control.type = 'button';
  control.addEventListener('click', action);
  return control;
}

const arms = ['baseline', 'full', 'candidate'];
const correctnessSchema = 'arena-correctness-v1';
const families = {
  none: ['Zwykły obieg dokumentów', 'Standard document flow', true],
  rare_benign: ['Odwrócona kolejność dokumentów', 'Reversed document order', true],
  drift: ['Przypadek kontrolny oznaczony jako dryf', 'Control case labelled as drift', true],
  stale_input: ['Nieaktualna wersja dokumentu', 'Outdated document version', false],
  missing_part: ['Brak wymaganego dokumentu', 'Missing required document', false],
  wrong_binding: ['Błędne przypisanie do zadania', 'Wrong task assignment', false],
  wrong_total: ['Nieprawidłowa suma częściowa', 'Incorrect subtotal', false],
  false_declaration: ['Deklaracja niezgodna z pomiarem', 'Declaration differs from measurement', false],
  revoked_authority: ['Cofnięte uprawnienie do publikacji', 'Publication permission revoked', false]
};

function validCorrectness(d) {
  const c = d.checks;
  const unique = values => Array.isArray(values) && values.length > 0 && new Set(values).size === values.length;
  if (d.status !== 'PASS' || d.scope !== 'synthetic SQLite document regression' || !c ||
      !unique(d.families) || d.families.length !== Object.keys(families).length ||
      !d.families.every(k => typeof k === 'string' && Object.hasOwn(families,k)) ||
      !unique(d.sizes) || !d.sizes.every(n => Number.isSafeInteger(n) && n > 0) ||
      !unique(d.seeds) || !d.seeds.every(Number.isSafeInteger)) return false;
  const perFamily = d.sizes.length * d.seeds.length;
  return c.paired_cases === d.families.length * perFamily &&
    c.allow_pairs === d.families.filter(k => families[k][2]).length * perFamily &&
    c.deny_pairs === c.paired_cases - c.allow_pairs &&
    c.paired_measurements === c.paired_cases * 11 &&
    c.compact_full_frames === c.paired_cases * 3 && c.compact_references === c.paired_cases * 8 &&
    c.material_readbacks === c.paired_cases * 2 && c.full_journal_checks === c.material_readbacks &&
    Number.isSafeInteger(c.paired_prefixes) && c.paired_prefixes >= c.paired_measurements &&
    c.exact_compact_replays === c.paired_prefixes;
}

function valid(data) {
  const natural = n => Number.isSafeInteger(n) && n >= 0;
  const elapsed = n => Number.isFinite(n) && n > 0;
  const counts = ['allow','deny','mismatches','effects_mismatches','verified_journals','verified_prefixes'];
  const identity = data &&
    typeof data.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(data.date) &&
    Number.isFinite(Date.parse(data.date)) && new Date(data.date).toISOString().slice(0,10) === data.date &&
    typeof data.trial === 'string' && /^[a-z0-9._-]{1,32}$/i.test(data.trial) &&
    typeof data.manifest_sha256 === 'string' && /^[a-f0-9]{64}$/i.test(data.manifest_sha256);
  if (!identity) return false;
  if (data.schema === correctnessSchema) return validCorrectness(data);
  return data.schema === 'arena-quality-v1' &&
    ['cases','repeats','runs'].every(k => natural(data[k]) && data[k] > 0) &&
    data.arms === arms.length && data.runs === data.cases * data.repeats * data.arms &&
    counts.every(k => natural(data[k])) && data.cases === data.allow + data.deny &&
    data.verified_prefixes >= data.runs && data.verified_journals > 0 &&
    data.mismatches <= data.verified_prefixes && data.effects_mismatches <= data.runs &&
    arms.every(k => elapsed(data[k]?.cpu_ms) && elapsed(data[k]?.p95_ms));
}

const report = el('dialog', 'q-report');
report.id = 'quality-report';
report.setAttribute('aria-labelledby', 'q-title');
const header = el('header', 'q-header');
const toolbar = el('div', 'q-wrap q-tools');
const close = button('q-back', '', exit);
close.id = 'q-close';
const backLabel = el('span');
close.append(icon('arrow'), backLabel);
const logo = el('div','q-logo','DO-T / ARENA');
logo.prepend(icon('cube'));
const langs = el('div','q-group');
langs.setAttribute('role','group');
const body = el('div','q-wrap q-body');
const title = el('h1');
title.id = 'q-title';
const content = el('div', 'q-content');
content.id = 'quality-content';
const kicker = el('div','q-kicker');
const caption = el('p','q-caption');
body.append(kicker, title, caption, content);
toolbar.append(close, logo, langs);
header.append(toolbar);
report.append(header, body);
document.body.append(report);

let language = 'pl';
let status = 'loading';
let data, active, originalFile;
let compareWith = 'baseline';
let origin, previousHash;
const en = () => language === 'en';
const tr = (pl, english) => en() ? english : pl;
const locale = () => tr('pl-PL','en-GB');
const num = (n, decimals = 0) => n.toLocaleString(locale(), {
  minimumFractionDigits: decimals, maximumFractionDigits: decimals, useGrouping: true
});
function duration(n) {
  return n.toLocaleString(locale(), {minimumFractionDigits: 2, maximumFractionDigits: 2,
    ...(n < .01 ? {maximumSignificantDigits: 3} : {})}) + ' ms';
}
function pressed(group, key) {
  for (const option of group.children) option.setAttribute('aria-pressed', String(option.value === key));
}
for (const code of ['pl','en']) {
  const control = button('', code.toUpperCase(), () => {
    language = code;
    render();
  });
  control.value = code;
  control.lang = code;
  control.setAttribute('aria-label', code === 'pl' ? 'Polski' : 'English');
  langs.append(control);
}

function link(id, label) {
  const anchor = el('a','q-open',label);
  anchor.href = '#quality';
  anchor.id = id;
  anchor.setAttribute('aria-haspopup','dialog');
  anchor.setAttribute('aria-controls', report.id);
  anchor.prepend(icon('signal'));
  anchor.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
    event.preventDefault();
    origin = anchor;
    previousHash = location.hash;
    history.pushState({arenaReport: true}, '', '#quality');
    sync();
  });
  return anchor;
}
const shortcut = link('quality-open','Raport jakości');
shortcut.append(el('span','q-bilingual','PL / EN'));
document.querySelector('.topbar > .topbar-right').prepend(shortcut);
const inspectorLink = link('quality-inspector','Raport z zakończonej próby');
inspectorLink.append(icon('arrow'));
$('pane-quality').append(inspectorLink);

// Go directly to the desired pane on compact screens without having to drag
// through the list of agents and the interactive 3D canvas.
const jumps = el('nav','q-jumps');
jumps.setAttribute('aria-label','Przejdź do sekcji Areny');
for (const [label, target] of [['Sterowanie','control-heading'],['Widok 3D','scene-heading'],
                                ['Historia','timeline-heading'],['Inspektor','tab-object']]) {
  const jump = el('a','',label);
  jump.href = '#' + target;
  jump.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
    event.preventDefault();
    const node = target === 'tab-object' ? document.querySelector('.inspector-tabs [aria-selected=true]') : $(target);
    if (node.tagName !== 'BUTTON') node.tabIndex = -1;
    node.focus({preventScroll:true});
    node.closest('.panel').scrollIntoView({block:'start'});
  });
  jumps.append(jump);
}
document.querySelector('#workspace .metric-strip').after(jumps);

function exit() {
  if (history.state?.arenaReport) {
    history.back();
  } else {
    history.replaceState(history.state, '', location.pathname + location.search + (previousHash || ''));
    sync();
  }
}
function sync() {
  if (location.hash === '#quality') {
    if (report.open) return;
    load();
    report.showModal();
    report.scrollTop = 0;
    close.focus({preventScroll: true});
  } else if (report.open) {
    active?.abort();
    report.close();
    (origin || shortcut).focus({preventScroll: true});
    origin = null;
    previousHash = '';
  }
}
report.addEventListener('cancel', event => { event.preventDefault(); exit(); });
window.addEventListener('hashchange', sync);

async function checkManifest(value) {
  // Python writes the canonical UTF-8 manifest with sorted ASCII keys.
  const m = value.manifest;
  if (!m || typeof m !== 'object' || Array.isArray(m)) return false;
  const bytes = new TextEncoder().encode(JSON.stringify(m));
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (Array.from(digest, v => v.toString(16).padStart(2,'0')).join('') !== value.manifest_sha256) return false;
  const isHash = h => typeof h === 'string' && /^[a-f0-9]{64}$/.test(h);
  if (value.schema !== correctnessSchema) {
    return ['trial','confirm'].every(k => isHash(m[k]?.summary_sha256) && isHash(m[k]?.plan_sha256) &&
      isHash(m[k]?.frozen_source_index_sha256)) && m.trial.summary_sha256 !== m.confirm.summary_sha256 &&
      m.trial.frozen_source_index_sha256 === m.confirm.frozen_source_index_sha256;
  }
  if (!Array.isArray(m.cases) || m.cases.length !== value.checks.paired_cases ||
      !m.source_sha256 || !isHash(m.source_sha256['scripts/quality_smoke.py']) ||
      !Object.values(m.source_sha256).every(isHash)) return false;
  const seen = new Set();
  let total = 0;
  for (const row of m.cases) {
    if (!row || !value.families.includes(row.fault) || !value.sizes.includes(row.documents) ||
        !value.seeds.includes(row.seed) || !Number.isSafeInteger(row.prefixes) || row.prefixes < 11 ||
        ![row.paired_decisions_sha256,row.baseline_head,row.candidate_head].every(isHash) ||
        row.published !== families[row.fault][2] || row.verdict !== (row.published?'allow':'deny')) return false;
    seen.add([row.fault,row.documents,row.seed].join('/'));
    total += row.prefixes;
  }
  return seen.size === m.cases.length && total === value.checks.paired_prefixes;
}

function caseDetails() {
  const box = el('details','q-cases');
  box.append(el('summary','',tr('Sprawdź dowód dla wybranego przypadku','Inspect an individual case')));
  const form = el('div','q-choose');
  const facts = el('div','q-facts');
  facts.setAttribute('aria-live','polite');
  const inputs = [
    ['fault',tr('Scenariusz','Scenario'),data.families],
    ['documents',tr('Dokumenty','Documents'),data.sizes],
    ['seed',tr('Ziarno','Seed'),data.seeds]
  ].map(([key,title,values]) => {
    const label = el('label','',title);
    const select = el('select');
    select.name = key;
    for (const v of values) {
      const option = el('option','',key==='fault'?families[v][en()?1:0]:String(v));
      option.value = String(v);
      select.append(option);
    }
    label.append(select);
    form.append(label);
    select.addEventListener('change',update);
    return select;
  });
  function update() {
    const row = data.manifest.cases.find(x => inputs.every(i => String(x[i.name])===i.value));
    const status = row.published ? tr('Opublikowano','Published') : tr('Zatrzymano publikację','Publication blocked');
    facts.replaceChildren(el('b','',status+' · '+num(row.prefixes)+tr(' porównanych stanów',' state comparisons')));
    for (const [label,hash] of [
      [tr('Decyzje obu wariantów','Paired decisions'),row.paired_decisions_sha256],
      [tr('Dziennik oryginału','Original journal'),row.baseline_head],
      [tr('Dziennik cyklometru','Cyclometer journal'),row.candidate_head]]) {
      facts.append(el('span','',label),el('code','',hash));
    }
  }
  update();
  box.append(form,facts);
  return box;
}

async function load() {
  active?.abort();
  const controller = active = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 9000);
  status = 'loading';
  data = originalFile = null;
  render();
  try {
    const response = await fetch('/quality.json', {
      cache: 'no-store', credentials: 'omit', signal: controller.signal, redirect: 'error'
    });
    if (response.status === 404 || response.status === 204) {
      if (controller === active) status = 'pending';
    } else if (!response.ok) {
      if (controller === active) status = 'error';
    } else {
      const file = await response.blob();
      const parsed = JSON.parse(await file.text());
      if (controller !== active) return;
      const verified = valid(parsed) && await checkManifest(parsed);
      if (controller !== active) return;
      if (verified) {
        data = parsed;
        originalFile = file;
        status = 'ready';
      } else {
        status = 'invalid';
      }
    }
  } catch (error) {
    if (controller === active) status = error instanceof SyntaxError ? 'invalid' : 'error';
  } finally {
    clearTimeout(timeout);
    if (controller === active && report.open) render();
  }
}

function download() {
  if (!originalFile) return;
  const link = el('a');
  const url = URL.createObjectURL(originalFile);
  link.href = url;
  link.download = 'quality.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function render() {
  report.lang = language;
  pressed(langs, language);
  langs.setAttribute('aria-label', tr('Język raportu', 'Report language'));
  backLabel.textContent = tr('Wróć do Areny', 'Back to Arena');
  kicker.textContent = tr('RAPORT LOKALNY', 'LOCAL REPORT');
  title.textContent = tr('Jakość cyklometru', 'Cyclometer quality');
  caption.textContent = tr('Osobny pomiar na danych syntetycznych. Zmiany w aktywnej próbie nie wpływają na ten raport.',
    'A separate measurement on synthetic data. Changes in the active run do not affect this report.');
  content.replaceChildren();
  content.dataset.status = status;
  content.setAttribute('aria-busy', String(status === 'loading'));
  if (!data) {
    const message = {
      loading: tr('Wczytywanie raportu…','Loading report…'),
      pending: tr('Czekamy na raport z ukończonej próby.', 'Waiting for a completed trial report.'),
      invalid: tr('Dane raportu są niepełne lub niespójne.', 'The report data is incomplete or inconsistent.'),
      error: tr('Nie udało się odczytać raportu.', 'Unable to load the report.')
    };
    const empty = el('div', 'q-empty');
    const note = el('h2','', message[status]);
    note.setAttribute('role','status');
    empty.append(icon('layers'), note);
    if (status !== 'loading') {
      empty.append(el('p','',tr('Po udostępnieniu spójnego pliku quality.json zobaczysz tu wyniki weryfikacji.',
        'Once a consistent quality.json file is available, this page will show the verification results.')));
      const retry = button('q-action',tr('Sprawdź ponownie','Check again'), () => {
        close.focus({preventScroll:true});
        load();
      });
      retry.prepend(icon('refresh'));
      empty.append(retry);
    }
    content.append(empty);
    return;
  }
  const date = new Date(data.date).toLocaleDateString(locale(), {day:'numeric', month:'long',year:'numeric', timeZone:'UTC'});
  kicker.append(el('span', '', data.trial), el('time', '', date));
  caption.textContent = tr('Zakończona próba na dokumentach syntetycznych. Wyniki są niezależne od bieżącego widoku Areny.',
    'Completed trial on synthetic documents. These results are independent of the current Arena view.');
  if (data.schema === correctnessSchema) { correctness(); return; }
  const sample = el('div','q-sample');
  const spec = el('div','q-size');
  spec.append(el('strong','',num(data.runs)),el('span','',tr('wykonań','executions')));
  const rule = el('div','q-design');
  rule.append(el('b','',tr(
    `${num(data.cases)} przypadków × ${num(data.repeats)} powtórzenia × ${num(data.arms)} warianty`,
    `${num(data.cases)} cases × ${num(data.repeats)} repeats × ${num(data.arms)} variants`)),
    el('span','',tr(`Wśród różnych przypadków oczekiwano ${num(data.allow)} zgód i ${num(data.deny)} odmów.`,
      `The distinct cases called for ${num(data.allow)} approvals and ${num(data.deny)} denials.`)));
  sample.append(spec,rule);
  const agree = el('div','q-agree');
  for (const [k,label] of [['mismatches',tr('Rozbieżności decyzji','Decision mismatches')],
                          ['effects_mismatches',tr('Rozbieżności skutków','Outcome mismatches')]]) {
    const item = el('div', data[k] ? 'q-diff' : '');
    item.dataset.count = k;
    item.append(el('b','',num(data[k])),el('span','',label));
    agree.append(item);
  }
  sample.append(agree);
  content.append(sample, timings(), provenance());
}

function timings() {
  const panel = el('section','q-timings');
  const heading = el('div','q-row');
  const controls = el('div','q-compare');
  const group = el('div','q-group');
  const label = tr('Porównaj skrót z','Compare reuse with');
  group.setAttribute('role','group');
  group.setAttribute('aria-label',label);
  const charts = el('div','q-charts');
  for (const [key,label] of [['baseline',tr('Oryginałem','Original')],['full',tr('Pełnym odczytem','Full read')]]) {
    const option = button('',label, () => {
      compareWith = key;
      pressed(group, key);
      update();
    });
    option.value = key;
    group.append(option);
  }
  pressed(group,compareWith);
  controls.append(el('span','',label),group);
  heading.append(el('h2','',tr('Czas jednej sprawy','Time per case')), controls);
  const note = el('p','q-note',tr('Pomiar obejmuje konfigurację, przygotowanie danych, decyzję, zapis, weryfikację, eksport i zamknięcie. Każdy wykres zaczyna się od zera.',
    'Timings cover configuration, preparation, decision, persistence, verification, export and shutdown. Each chart starts at zero.'));
  const summary = el('p','q-summary');
  summary.setAttribute('role','status');
  panel.append(heading,charts,note,summary);
  function update() {
    const names = {baseline: tr('Pierwotny silnik','Original engine'), full: tr('Pełny odczyt','Full read'),
      candidate: tr('Skrót z weryfikacją','Verified reuse')};
    const deltas = [];
    charts.replaceChildren();
    for (const [metric,title,detail] of [
      ['cpu_ms',tr('Średni czas CPU','Mean CPU time'),tr('Praca procesora na wykonanie','Processor time per execution')],
      ['p95_ms',tr('Czas rzeczywisty p95','Wall time p95'),tr('95. percentyl czasu od początku do końca','95th percentile of elapsed time')]
    ]) {
      const chart = el('article','q-chart');
      chart.dataset.metric = metric;
      const top = el('div','q-row');
      const delta = data.candidate[metric]/data[compareWith][metric]-1;
      const change = delta.toLocaleString(locale(), {style:'percent', minimumFractionDigits:2,
        maximumFractionDigits:2, signDisplay:'exceptZero'});
      deltas.push(change);
      top.append(el('h3','',title),el('strong','q-delta',change));
      chart.append(top, el('p','q-detail', detail));
      const max = Math.max(...arms.map(key=>data[key][metric]));
      for (const key of arms) {
        const row = el('div','q-bar');
        row.dataset.arm = key;
        const text = el('span','q-label', names[key]);
        if (key === compareWith) text.append(el('span','q-base', tr('Baza','Reference')));
        const track = el('div','q-track');
        track.setAttribute('aria-hidden','true');
        const fill = el('div','q-fill');
        fill.style.width = 100 * (data[key][metric] / max) + '%';
        track.append(fill);
        row.append(text, el('b','',duration(data[key][metric])), track);
        chart.append(row);
      }
      charts.append(chart);
    }
    summary.textContent = tr(
      `Zmiana dla skrótu względem ${compareWith === 'baseline' ? 'pierwotnego silnika' : 'pełnego odczytu'} wynosi ${deltas[0]} dla CPU i ${deltas[1]} dla p95. Wartość ujemna oznacza krótszy czas.`,
      `Compared with ${compareWith === 'baseline' ? 'the original engine' : 'full reads'}, verified reuse changes CPU time by ${deltas[0]} and p95 by ${deltas[1]}. Negative values mean shorter times.`);
  }
  update();
  return panel;
}

function provenance() {
  const section = el('section','q-provenance');
  const notes = el('div','q-notes');
  const verified = el('article');
  verified.append(el('h2','',tr('Zakres weryfikacji','Verification scope')),
    el('p','',tr(
      `Sprawdzono ${num(data.verified_journals)} dzienników SQLite i ${num(data.verified_prefixes)} stanów po kolejnych zdarzeniach. Osobno porównano decyzje obserwatora i to, czy dokument faktycznie zapisano jako opublikowany w izolowanej Arenie.`,
      `Checks covered ${num(data.verified_journals)} SQLite journals and ${num(data.verified_prefixes)} successive event prefixes. The observer’s decisions and the document’s actual publication state in the isolated Arena were compared separately.`)));
  const limits = el('article');
  limits.append(el('h2','',tr('Granice wyniku','What this result covers')),
    el('p','',tr('Wszystkie warianty korzystają z tego samego zoptymalizowanego dziennika. Pierwotny silnik wyposażono w ten sam audyt. Skrót pozwala użyć wcześniejszego pomiaru po sprawdzeniu jego aktualności. Próba nie obejmuje modeli językowych ani transportu HTTP.',
      'All variants share the same optimized journal. The original engine includes the same audit. Verified reuse checks that an earlier measurement is still current. Language models and HTTP transport are outside this trial.')));
  notes.append(verified,limits);
  section.append(notes,sourceFooter());
  return section;
}

function sourceFooter() {
  const footer = el('footer','q-source');
  const source = el('div');
  source.append(el('span','',tr('Źródło · quality.json   /   SHA-256 manifestu','Source · quality.json   /   Manifest SHA-256')),
    el('code','',data.manifest_sha256));
  const get = button('q-action',tr('Pobierz JSON','Download JSON'),download);
  get.id = 'q-download';
  get.prepend(icon('download'));
  footer.append(source,get);
  return footer;
}

function correctness() {
  const c = data.checks;
  const count = (key,tag='b') => {
    const n = el(tag,'',num(c[key]));
    n.dataset.check = key;
    return n;
  };
  caption.textContent = tr('Zakończony test zgodności na syntetycznych dokumentach w SQLite. Raport jest niezależny od aktywnej próby.',
    'Completed correctness check on synthetic SQLite documents. This report is independent of the active run.');
  const sample = el('div','q-sample q-correctness');
  const spec = el('div','q-size');
  spec.append(count('paired_cases','strong'),el('span','',tr('porównań','case pairs')));
  const rule = el('div','q-design');
  rule.append(el('b','',tr('Wszystkie pary zgodne z oczekiwanym wynikiem','All pairs matched the expected outcome')),
    el('span','',tr('Ten sam przypadek oceniały dwa silniki. Jeden pobierał dane za każdym razem, drugi sprawdzał, czy może ponownie użyć pomiaru.',
      'Each case ran through both the original engine and the cyclometer with verified reuse.')));
  const agree = el('div','q-agree');
  for (const [k,label] of [['allow_pairs',tr('Publikacje','Approval pairs')],['deny_pairs',tr('Odmowy','Denial pairs')]]) {
    const item = el('div');
    item.append(count(k),el('span','',label));
    agree.append(item);
  }
  sample.append(spec,rule,agree);

  const inspect = el('section','q-inspect');
  function group(title,items,description) {
    const panel = el('article');
    const list = el('dl');
    for (const [k,text] of items) {
      const row = el('div');
      row.append(el('dt','',text),count(k,'dd'));
      list.append(row);
    }
    panel.append(el('h2','',title),list,el('p','',description));
    inspect.append(panel);
  }
  group(tr('Pozyskanie danych','Observations'), [
    ['paired_measurements',tr('Porównania pomiarów','Measurement pairs')],
    ['compact_full_frames',tr('Ramki z wartościami','Frames carrying values')],
    ['compact_references',tr('Odwołania do pomiaru','Measurement references')]
  ],tr('Cyklometr przekazywał dane w ramce lub wskazywał wcześniejszy pomiar po potwierdzeniu jego aktualności.',
    'The cyclometer sent values in a frame or referenced an earlier measurement after confirming it was still current.'));
  group(tr('Zgodność decyzji','Decision consistency'), [
    ['paired_prefixes',tr('Porównania po zdarzeniu','Paired event prefixes')],
    ['exact_compact_replays',tr('Dokładne odtworzenia','Exact replays')]
  ],tr('Po każdym zdarzeniu porównano decyzję, rewizję i role źródeł. Po rozwinięciu skrótu sprawdzono również dokładne identyfikatory dowodów w tym samym przebiegu.',
    'Each event was checked for matching decisions, revisions and source roles. Expanding references also reproduced the exact evidence IDs within the same run.'));
  group(tr('Zapis w SQLite','SQLite persistence'), [
    ['material_readbacks',tr('Odczyty stanu publikacji','Publication state checks')],
    ['full_journal_checks',tr('Pełne kontrole dziennika','Full journal checks')]
  ],tr('Po ponownej kontroli przy zatwierdzeniu sprawdzono zapis lub wstrzymanie publikacji dokumentu i ciągłość dziennika obu silników.',
    'After revalidation at commit, both engines were checked for the expected publication or rejection and for journal continuity.'));

  const catalog = el('section','q-catalog');
  const heading = el('div','q-row');
  heading.append(el('h2','',tr('Sprawdzone scenariusze','Cases covered')),
    el('span','',tr('Liczba dokumentów ','Documents per case ') + data.sizes.map(n=>num(n)).join(' / ') +
      tr('  ·  Ziarna generatora ','  ·  Generator seeds ') + data.seeds.join(' / ')));
  const lists = el('div','q-family-lists');
  for (const allowed of [true,false]) {
    const list = el('ul');
    for (const k of data.families.filter(key=>families[key][2] === allowed)) {
      const row = el('li','',families[k][en()?1:0]);
      row.dataset.family = k;
      list.append(row);
    }
    const group = el('article');
    group.append(el('h3','',allowed ? tr('Zgoda','Approved') : tr('Odmowa','Denied')),list);
    lists.append(group);
  }
  catalog.append(heading,lists,el('p','q-note',tr(
    'Wynik dotyczy wymienionych przypadków w lokalnej Arenie. Obserwator nie nadaje uprawnień. Test nie obejmuje modeli językowych ani transportu HTTP.',
    'The result covers the listed cases in the local Arena. The observer cannot grant permissions. Language models and HTTP transport were outside this test.')));
  catalog.append(caseDetails());
  content.append(sample,inspect,catalog,sourceFooter());
}

sync();
