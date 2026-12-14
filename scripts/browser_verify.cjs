#!/usr/bin/env node
/* Read-only UI verification against the local Arena. Uses an owned Chromium
 * process and temporary profile; never attaches to an existing browser. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {spawn} = require('node:child_process');
let outputDir = null, selectedRun = null, arenaURL = null;
const errors = [], httpErrors = [], checks = [];
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const count = value => {
  const text = String(value ?? '').replace(/[\s\u00a0\u202f]/g, '');
  return /^\d+$/.test(text) ? Number(text) : null;
};

const help = `DO-T Arena: verify the actual operator UI in a fresh local browser.

Usage:
  node scripts/browser_verify.cjs --browser CHROMIUM_EXECUTABLE [options]

Options:
  --browser PATH    Installed Chrome/Chromium executable (required).
  --url URL         Loopback Arena URL (default: http://127.0.0.1:18990/).
  --run ID          Completed preventive run to inspect (recommended).
  --output DIR      Result directory (default: evidence/private/browser).
  --help            Print this help without starting a browser.

Requires Node.js 22+ and an installed Chrome/Chromium. Starts a separate
headless browser with a new temporary profile and an ephemeral loopback CDP
port. Keeps the browser sandbox enabled. Does not start or stop Arena runs.
An existing completed preventive run with M4 hypotheses is required.
Writes browser-verification.json and desktop/mobile PNG screenshots.
A failed check or browser error sets a nonzero exit code.
`;

function parseArgs(args) {
  const options = {url: 'http://127.0.0.1:18990/', output: 'evidence/private/browser'};
  for (let i=0; i<args.length; i++) {
    const arg = args[i];
    if (arg === '--help') {options.help=true; continue;}
    if (!['--browser','--url','--run','--output'].includes(arg)) throw new Error('Unknown argument: '+arg);
    if (!args[i+1] || args[i+1].startsWith('--')) throw new Error('Missing value for '+arg);
    options[arg.slice(2)] = args[++i];
  }
  return options;
}

function localURL(raw) {
  const url = new URL(raw);
  if (url.protocol !== 'http:' || !['127.0.0.1','localhost','[::1]'].includes(url.hostname)
      || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
    throw new Error('--url must be a loopback HTTP origin, without credentials, path or query.');
  }
  return url.href;
}

async function waitForDebugPort(profile, child, launchError) {
  const deadline=Date.now()+20000;
  const portFile=path.join(profile,'DevToolsActivePort');
  while (Date.now()<deadline) {
    if (launchError()) throw launchError();
    if (child.exitCode !== null || child.signalCode !== null) throw new Error('Dedicated browser exited before CDP was ready.');
    try {
      const port=fs.readFileSync(portFile,'utf8').split(/\r?\n/)[0];
      if (/^\d+$/.test(port) && Number(port)>0 && Number(port)<=65535) return 'http://127.0.0.1:'+port;
    } catch (error) {if (error.code !== 'ENOENT') throw error;}
    await delay(100);
  }
  throw new Error('Dedicated browser did not expose its loopback debugging port within 20 seconds.');
}

async function stopOwnedBrowser(child) {
  if (!child || !child.pid || child.exitCode !== null || child.signalCode !== null) return;
  // Browser.close normally finishes first. Fallback only addresses our child.
  for (let i=0; i<15 && child.exitCode===null && child.signalCode===null; i++) await delay(100);
  if (child.exitCode===null && child.signalCode===null) child.kill('SIGTERM');
  for (let i=0; i<20 && child.exitCode===null && child.signalCode===null; i++) await delay(100);
  if (child.exitCode===null && child.signalCode===null) child.kill('SIGKILL');
}

async function verify(cdpBase) {
  const targets = await (await fetch(cdpBase+'/json/list',{signal:AbortSignal.timeout(10000)})).json();
  const target = targets.find(t => t.type === 'page' && t.url === 'about:blank');
  if (!target) throw new Error('Fresh test browser has no page');
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.addEventListener('open', resolve, {once:true}); ws.addEventListener('error', reject, {once:true}); });
  let serial = 0;
  const pending = new Map();
  ws.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const p = pending.get(message.id); if (!p) return;
      pending.delete(message.id); clearTimeout(p.timer);
      message.error ? p.reject(new Error(JSON.stringify(message.error))) : p.resolve(message.result);
    }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails);
    if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') errors.push(message.params.entry);
    if (message.method === 'Network.responseReceived' && message.params.response.status >= 400) httpErrors.push({url:message.params.response.url,status:message.params.response.status});
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++serial;
    const timer = setTimeout(() => { pending.delete(id); reject(new Error('CDP timeout: '+method)); }, 15000);
    pending.set(id, {resolve,reject,timer}); ws.send(JSON.stringify({id,method,params}));
  });
  const evaluate = async expression => {
    const result = await call('Runtime.evaluate', {expression,returnByValue:true,awaitPromise:true});
    if (result.exceptionDetails) throw new Error('Browser evaluation failed: '+JSON.stringify(result.exceptionDetails));
    return result.result.value;
  };
  const waitFor = async (expression, label, timeout=15000) => {
    const end=Date.now()+timeout;
    while(Date.now()<end) { if(await evaluate(expression)) {checks.push({name:label,pass:true});return;} await delay(250); }
    checks.push({name:label,pass:false});throw new Error('UI timeout: '+label);
  };
  const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  try {
    await call('Page.enable'); await call('Runtime.enable'); await call('Log.enable'); await call('Network.enable');
    await call('Network.setCacheDisabled', {cacheDisabled:true});
    await call('Emulation.setDeviceMetricsOverride', {width:1600,height:1100,deviceScaleFactor:1,mobile:false});
    await call('Page.navigate', {url:arenaURL});
    await waitFor("document.getElementById('connection')?.dataset.status === 'connected'", 'live_data_connected');
    if(selectedRun){
      await waitFor(`Array.from(document.getElementById('run-select').options).some(o=>o.value===${JSON.stringify(selectedRun)})`, 'selected_run_available');
      await evaluate(`const r=document.getElementById('run-select');r.value=${JSON.stringify(selectedRun)};r.dispatchEvent(new Event('change',{bubbles:true}));`);
      await waitFor(`document.getElementById('run-title').textContent===${JSON.stringify(selectedRun)}`, 'selected_run_loaded');
    }
    await waitFor("document.querySelectorAll('#layer-list button').length===7 && Number((document.getElementById('scene-object-count').textContent.match(/^[\\d\\s]+/)||['0'])[0].replace(/\\s/g,''))>0", 'seven_layers_and_source_objects');
    const initial = await evaluate(`({title:document.title,connection:document.getElementById('connection-label').textContent,run:document.getElementById('run-title').textContent,runState:document.getElementById('run-state').textContent,events:document.getElementById('metric-events').textContent,tasks:document.getElementById('metric-tasks').textContent,objects:document.getElementById('scene-object-count').textContent,canvas:{width:document.getElementById('scene').width,height:document.getElementById('scene').height},agentCount:document.getElementById('agent-count').textContent,models:document.getElementById('model-status').textContent})`);
    const snapshot = await evaluate(`fetch('/api/state?run_id='+encodeURIComponent(${JSON.stringify(initial.run)}),{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('state_'+r.status);return r.json()})`);
    const taskParts = initial.tasks.split('/').map(count);
    const actualCompleted = snapshot.metrics.published + snapshot.metrics.quarantined;
    const actualTotal = Array.isArray(snapshot.run?.tasks) ? snapshot.run.tasks.length : snapshot.metrics.tasks_total ?? snapshot.metrics.total_tasks ?? snapshot.run?.task_count;
    checks.push({name:'completed_task_metric',pass:taskParts.length===2&&taskParts.every(n=>n!==null)&&taskParts[0]===actualCompleted&&taskParts[1]===actualTotal,expected:{completed:actualCompleted,total:actualTotal},actual:initial.tasks});
    await evaluate("Array.from(document.querySelectorAll('#layer-list button')).find(b=>b.querySelector('.layer-index').textContent==='M4').click()");
    await waitFor("document.getElementById('scene-focus-label').textContent.includes('Prognozy') || document.getElementById('scene-focus-label').textContent.includes('M4')", 'layer_selection');
    await click('#all-layers');
    await click('#tab-evidence');
    await waitFor("document.querySelectorAll('#object-list button').length>0", 'evidence_inspector_populated');
    await click('#object-list button');
    await waitFor("document.getElementById('object-detail').textContent.length>100", 'source_object_inspection');

    // Choose an actual M4 record with hypotheses and a currently inspectable
    // numeric evidence reference, rather than relying on whichever node is first.
    const allNodes = snapshot.nodes || [], allEvents = snapshot.events || [];
    const resolved = source => {
      const n = allNodes.find(n=>String(n.id)===String(source)||String(n.id)==='e'+String(source));
      if(n)return {id:String(n.id),type:'node'};
      const e = allEvents.find(e=>String(e.id)===String(source)||String(e.seq)===String(source));
      return e?{id:String(e.id??e.seq),type:'event'}:null;
    };
    const hypothesisRecord = [...allNodes].reverse().find(n=>Number(n.layer)===4&&Array.isArray(n.data?.hypotheses)&&n.data.hypotheses.length&&n.source_ids?.some(source=>resolved(source)));
    if(!hypothesisRecord)throw new Error('No M4 hypothesis record with visible source evidence in selected completed run');
    await click('#tab-evidence');
    await evaluate(`const search=document.getElementById('object-search');search.value=${JSON.stringify(hypothesisRecord.id)};search.dispatchEvent(new Event('input',{bubbles:true}));`);
    await waitFor(`Array.from(document.querySelectorAll('#object-list .object-item')).some(b=>b.querySelector('small')?.textContent===${JSON.stringify(hypothesisRecord.id)})`, 'hypothesis_evidence_search');
    await evaluate(`Array.from(document.querySelectorAll('#object-list .object-item')).find(b=>b.querySelector('small')?.textContent===${JSON.stringify(hypothesisRecord.id)}).click()`);
    await waitFor(`document.querySelector('#object-detail .detail-id')?.textContent===${JSON.stringify(hypothesisRecord.id)} && document.querySelectorAll('#object-detail .hypothesis-card').length===${hypothesisRecord.data.hypotheses.length}`, 'm4_hypotheses_have_real_records');
    if(hypothesisRecord.data.hypotheses.every(h=>h.probability===null||h.probability===undefined)){
      await waitFor("Array.from(document.querySelectorAll('#object-detail .hypothesis-card small')).every(s=>s.textContent==='P: nieoszacowane')", 'unestimated_probabilities_not_fabricated');
    }
    const evidenceRef = hypothesisRecord.source_ids.find(source=>resolved(source));
    const sourceTarget = resolved(evidenceRef);
    const sourceLabel = /^\d+$/.test(String(evidenceRef)) ? 'Zapis #'+evidenceRef : String(evidenceRef);
    await evaluate(`Array.from(document.querySelectorAll('#object-detail .source-button')).find(b=>b.querySelector('span')?.textContent===${JSON.stringify(sourceLabel)}).click()`);
    await waitFor(`document.querySelector('#object-detail .detail-id')?.textContent===${JSON.stringify(sourceTarget.id)} && !document.getElementById('detail-dialog').open`, 'numeric_source_reference_resolves_to_observed_record');
    await evaluate("document.querySelector('#object-detail details.raw-data').open=true");
    await delay(1500);
    checks.push({name:'expanded_evidence_survives_live_poll',pass:await evaluate("document.querySelector('#object-detail details.raw-data')?.open===true")});

    // A global maximum can include older/other runs. Select a cutoff inside the
    // selected run's observed prefix, and compare with its exact historical API.
    const observedSeqs = allEvents.map(e=>Number(e.seq)).filter(Number.isFinite).sort((a,b)=>a-b);
    const cutoff = observedSeqs[Math.floor(observedSeqs.length/2)];
    if(!Number.isFinite(cutoff))throw new Error('Selected run has no sequence-bearing events for replay');
    const expectedHistory = await evaluate(`fetch('/api/state?run_id='+encodeURIComponent(${JSON.stringify(initial.run)})+'&at_seq='+${cutoff},{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('history_'+r.status);return r.json()})`);
    await click('#toggle-live');
    await evaluate(`const slider=document.getElementById('timeline');slider.value=${JSON.stringify(String(cutoff))};slider.dispatchEvent(new Event('input',{bubbles:true}));slider.dispatchEvent(new Event('change',{bubbles:true}));`);
    await waitFor(`document.getElementById('view-mode-label').textContent===${JSON.stringify('HISTORIA #'+cutoff)} && Number(document.getElementById('metric-events').textContent.replace(/\\D/g,''))===${Number(expectedHistory.metrics.events)}`, 'historical_view_matches_snapshot');
    const historical = await evaluate("({view:document.getElementById('view-mode-label').textContent,position:document.getElementById('timeline-position').textContent,runState:document.getElementById('run-state').textContent,events:document.getElementById('metric-events').textContent,visibleSequences:Array.from(document.querySelectorAll('#event-list .event-seq')).map(e=>Number(e.textContent.replace(/\\D/g,''))),startDisabled:document.getElementById('start-run').disabled})");
    checks.push({name:'historical_event_count_cutoff',pass:count(historical.events)===expectedHistory.metrics.events&&expectedHistory.events.every(e=>e.seq<=cutoff)&&historical.visibleSequences.every(seq=>seq<=cutoff),cutoff,expected:expectedHistory.metrics.events,actual:count(historical.events)});
    checks.push({name:'historical_view_prevents_new_run_command',pass:historical.startDisabled});
    await click('#toggle-live');
    await waitFor("document.getElementById('view-mode-label').textContent==='NA ŻYWO'", 'return_to_live');
    await click('#tab-quality');
    await waitFor("document.getElementById('show-truth').disabled===false", 'truth_available_after_close');
    await click('#show-truth');
    await waitFor("document.getElementById('detail-dialog').open && document.getElementById('dialog-body').textContent.includes('unsafe_reference')", 'reference_truth_dialog');
    await click('#dialog-close');
    await click('#tab-object');
    await click('#fit-scene');
    await delay(4500);
    const image = await call('Page.captureScreenshot', {format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(outputDir,'arena-desktop.png'),Buffer.from(image.data,'base64'));
    await call('Emulation.setDeviceMetricsOverride', {width:390,height:844,deviceScaleFactor:1,mobile:true});
    await delay(600);
    const mobile = await evaluate("({bodyWidth:document.body.scrollWidth,viewport:window.innerWidth,canvasWidth:document.getElementById('scene').getBoundingClientRect().width,controlsVisible:document.getElementById('start-run').getBoundingClientRect().width>0})");
    checks.push({name:'mobile_no_horizontal_overflow',pass:mobile.bodyWidth<=mobile.viewport+1});
    const mobileImage=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(outputDir,'arena-mobile.png'),Buffer.from(mobileImage.data,'base64'));
    await call('Emulation.setDeviceMetricsOverride', {width:1600,height:1100,deviceScaleFactor:1,mobile:false});
    const result={checks,initial,historical,mobile,errors,httpErrors,passed:checks.every(x=>x.pass)&&errors.length===0&&httpErrors.length===0};
    fs.writeFileSync(path.join(outputDir,'browser-verification.json'),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
    if (!result.passed) process.exitCode=1;
  } finally {
    try { await call('Browser.close'); } catch {}
    ws.close();
  }
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  if (options.help) {console.log(help); return;}
  arenaURL=localURL(options.url);
  if (!options.browser) throw new Error('--browser is required. Use --help for invocation examples.');
  if (typeof fetch !== 'function' || typeof WebSocket !== 'function') throw new Error('Node.js 22+ with built-in fetch and WebSocket is required.');
  outputDir=path.resolve(options.output);
  selectedRun=options.run || null;
  fs.mkdirSync(outputDir,{recursive:true});
  const profile=fs.mkdtempSync(path.join(os.tmpdir(),'do-t-arena-browser-'));
  let child=null, launchError=null;
  try {
    child=spawn(options.browser,[
      '--headless=new','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0',
      '--user-data-dir='+profile,'--no-first-run','--no-default-browser-check',
      '--disable-background-networking','--disable-component-update','--disable-sync',
      'about:blank'
    ],{windowsHide:true,stdio:['ignore','ignore','pipe'],shell:false});
    child.on('error',error=>{launchError=error;});
    // Drain browser diagnostics without persisting installation/profile paths.
    child.stderr.on('data',()=>{});
    const cdpBase=await waitForDebugPort(profile,child,()=>launchError);
    await verify(cdpBase);
  } finally {
    await stopOwnedBrowser(child);
    try {fs.rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200});}
    catch (error) {console.error('Could not remove the temporary browser profile:',error.code);process.exitCode=1;}
  }
}

main().catch(error=>{
  const result={error:error.message,checks,errors,httpErrors,passed:false};
  if(outputDir) {
    try {fs.writeFileSync(path.join(outputDir,'browser-verification-failure.json'),JSON.stringify(result,null,2));}
    catch (writeError) {console.error('Could not save failure report:',writeError.code);}
  }
  console.error(error.message);
  process.exitCode=1;
});
