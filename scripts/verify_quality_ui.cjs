#!/usr/bin/env node
/* Node 22+ and Chrome or Edge. Exercise a fresh, isolated headless browser
 * over loopback. Browser checks issue GET requests only. No live mutation.
 * --web serves just the named static assets and empty local state.
 * --fixture is exclusively for UI tests and marks the report as a fixture. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const http = require('node:http');
const {spawn} = require('node:child_process');
const {parseArgs} = require('node:util');
const started = new Date();
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const help = `Read-only checks of the Arena quality report, PL/EN and mobile layouts.
  node scripts/verify_quality_ui.cjs --browser PATH --url http://127.0.0.1:18990/ --expect-ready --output DIR
  node scripts/verify_quality_ui.cjs --browser PATH --web WEB_DIR --public --output DIR
  node scripts/verify_quality_ui.cjs --browser PATH --web WEB_DIR --fixture --output DIR
Use a new or empty output directory. --public expects no private lab panel.
Without --expect-ready a missing report is allowed and must show no metrics.
--fixture is available only in --web mode and never writes to the web root.
Use --expect-correctness to require a correctness-only report, including on mobile.
Use --web DIR --fixture --expect-correctness for an isolated layout fixture.
Optional --sha256 HASH pins the exact production quality.json bytes.`;
const {values: opts} = parseArgs({options:{
  browser:{type:'string'},url:{type:'string'},web:{type:'string'},output:{type:'string'},
  public:{type:'boolean'},fixture:{type:'boolean'},'expect-ready':{type:'boolean'},'expect-correctness':{type:'boolean'},
  sha256:{type:'string'},help:{type:'boolean'}
}});
const results = {
  schema:'arena.quality-browser-verification/v1', started:started.toISOString(), node:process.version,
  mode:opts.web ? 'static' : 'gateway', test_fixture:!!opts.fixture, public_only:!!opts.public,
  verifier_sha256:sha(fs.readFileSync(__filename)), checks:[], errors:[], blocked:[], screenshots:{}
};
let out;
const check = (name, value, details) => {
  results.checks.push({name,pass:!!value,details});
  if (!value) throw new Error('Check failed: '+name);
};
const fixture = {
  schema:'arena-quality-v1', date:'2001-02-03', trial:'UI-TEST-ONLY',
  cases:12, repeats:3, arms:3, runs:108, allow:5, deny:7,
  mismatches:2, effects_mismatches:1, verified_journals:9, verified_prefixes:432,
  manifest_sha256:sha('temporary-rendering-fixture'),
  baseline:{cpu_ms:20,p95_ms:25}, full:{cpu_ms:15,p95_ms:21}, candidate:{cpu_ms:12,p95_ms:28}
};

const correctnessFixture = {
  schema:'arena-correctness-v1', date:'2001-02-03', trial:'UI-TEST-ONLY',
  manifest_sha256:sha('temporary-correctness-rendering-fixture'),
  status:'PASS', scope:'synthetic SQLite document regression',
  families:['none','rare_benign','drift','stale_input','missing_part','wrong_binding',
    'wrong_total','false_declaration','revoked_authority'],
  sizes:[2,12], seeds:[31,1729],
  checks:{paired_cases:36, paired_prefixes:1292, exact_compact_replays:1292, paired_measurements:396,
    compact_full_frames:108, compact_references:288, full_journal_checks:72, material_readbacks:72,
    allow_pairs:12, deny_pairs:24}
};

fixture.manifest=Object.fromEntries(['trial','confirm'].map(b=>[b,{summary_sha256:sha(b),plan_sha256:sha(b),frozen_source_index_sha256:sha('fixture')}]));
fixture.manifest_sha256=sha(JSON.stringify(fixture.manifest));
const demo=correctnessFixture;
demo.manifest={source_sha256:{'scripts/quality_smoke.py':sha('fixture')},cases:[]};
for (const [i,fault] of demo.families.entries()) for(const documents of demo.sizes) for(const seed of demo.seeds) {
  demo.manifest.cases.push({fault,documents,seed,verdict:i<3?'allow':'deny',published:i<3,
    prefixes:i===0?35:36,baseline_head:sha('a'),candidate_head:sha('b'),paired_decisions_sha256:sha(fault)});
}
demo.manifest_sha256=sha(JSON.stringify(demo.manifest));

async function serve(directory) {
  const files = { '/':'index.html','/quality.css':'quality.css','/style.css':'style.css',
    '/renderer.js':'renderer.js','/app.js':'app.js','/quality.js':'quality.js','/quality.json':'quality.json',
    '/lab.js':'lab.js','/lab.css':'lab.css' };
  const assets = new Map();
  results.asset_sha256={};
  for (const [route,file] of Object.entries(files)) {
    const target = path.join(directory,file);
    if (!fs.existsSync(target)) continue;
    const bytes=fs.readFileSync(target);
    assets.set(route,bytes);
    results.asset_sha256[file]=sha(bytes);
  }
  if(opts.fixture) assets.set('/quality.json',Buffer.from(JSON.stringify(opts['expect-correctness']?correctnessFixture:fixture)));
  const server=http.createServer((req,res)=>{
    const pathname = req.url.split('?')[0];
    const api = ['/api/session','/api/state','/api/lab/state'].includes(pathname);
    const bytes = api ? Buffer.from('{}') : assets.get(pathname);
    if (req.method!=='GET'||!bytes) {res.writeHead(404);res.end();return;}
    const mime = api || pathname.endsWith('.json') ? 'application/json' : pathname.endsWith('.js') ?
      'text/javascript' : pathname.endsWith('.css') ? 'text/css' : 'text/html';
    res.writeHead(200,{'Content-Type':mime+'; charset=utf-8','Cache-Control':'no-store',
      'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"});
    res.end(bytes);
  });
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
  return server;
}

// Navigation and runtime helpers follow the existing Arena verifier. The only
// browser controlled by this process is its own temporary, empty profile.
async function waitForDebugPort(profile, child, launchError) {
  const deadline=Date.now()+20000, file=path.join(profile,'DevToolsActivePort');
  while (Date.now()<deadline) {
    if (launchError()) throw launchError();
    if (child.exitCode!==null || child.signalCode!==null) throw new Error('Owned browser exited before CDP was ready.');
    try {
      const port=fs.readFileSync(file,'utf8').split(/\r?\n/)[0];
      if (/^\d+$/.test(port) && Number(port)>0 && Number(port)<=65535) return 'http://127.0.0.1:'+port;
    } catch (error) {if (error.code!=='ENOENT') throw error;}
    await delay(100);
  }
  throw new Error('Owned browser did not expose a loopback CDP port within 20 seconds.');
}

async function stopOwnedBrowser(child) {
  if (!child?.pid || child.exitCode!==null || child.signalCode!==null) return;
  for (let i=0;i<15 && child.exitCode===null && child.signalCode===null;i++) await delay(100);
  if (child.exitCode===null && child.signalCode===null) child.kill('SIGTERM');
  for (let i=0;i<20 && child.exitCode===null && child.signalCode===null;i++) await delay(100);
  if (child.exitCode===null && child.signalCode===null) child.kill('SIGKILL');
}

async function verify(cdpBase,arenaURL,source) {
  const {errors,blocked} = results;
  const targets=await (await fetch(cdpBase+'/json/list',{signal:AbortSignal.timeout(10000)})).json();
  const target=targets.find(value=>value.type==='page' && value.url==='about:blank');
  if (!target) throw new Error('Owned browser has no fresh page.');
  const ws=new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
  let serial=0, mode="normal";
  const pending=new Map(), origin=new URL(arenaURL).origin;
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    const id=++serial, timer=setTimeout(()=>{pending.delete(id);reject(new Error('CDP timeout: '+method));},15000);
    pending.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}));
  });
  ws.addEventListener('message',event=>{
    const message=JSON.parse(event.data);
    if (message.id) {
      const item=pending.get(message.id);if(!item)return;
      pending.delete(message.id);clearTimeout(item.timer);
      message.error?item.reject(new Error(JSON.stringify(message.error))):item.resolve(message.result);
    }
    if (message.method==='Runtime.exceptionThrown') errors.push(message.params.exceptionDetails);
    if (message.method==='Fetch.requestPaused') {
      const {request,requestId}=message.params, url = new URL(request.url);
      const permitted=url.origin===origin && request.method==='GET';
      if (!permitted) blocked.push({method:request.method,path:url.pathname});
      const fail=error=>errors.push({guard_error:error.message});
      if(!permitted) call('Fetch.failRequest',{requestId,errorReason:'BlockedByClient'}).catch(fail);
      else if(url.pathname==='/quality.json' && mode!=='normal') {
        // Negative tests affect only this fresh browser and make no writes.
        call('Fetch.fulfillRequest',{requestId,responseCode:mode==='missing'?404:200,
          responseHeaders:[{name:'Content-Type',value:'application/json'}],
          body:Buffer.from(JSON.stringify(mode==='missing'?{}:mode==='bad-hash'?{...source.data,manifest_sha256:'0'.repeat(64)}:correctness?{...source.data,checks:{...source.data.checks,paired_measurements:0}}:{...fixture,runs:0})).toString('base64')}).catch(fail);
      } else call('Fetch.continueRequest',{requestId}).catch(fail);
    }
  });
  const evaluate=async expression=>{
    const value=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true});
    if(value.exceptionDetails)throw new Error('Browser evaluation failed: '+JSON.stringify(value.exceptionDetails));
    return value.result.value;
  };
  const waitFor=async(expression,label,timeout=20000)=>{
    const end=Date.now()+timeout;
    while(Date.now()<end){if(await evaluate(expression)){check(label,true);return;}await delay(200);}
    check(label,false);
  };
  const click=selector=>evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const screenshot=async name=>{
    await delay(120);
    const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    const bytes=Buffer.from(shot.data,'base64');
    fs.writeFileSync(path.join(out,name+'.png'),bytes,{flag:'wx'});
    results.screenshots[name+'.png']=sha(bytes);
  };
  const setSize=async(width,height)=>{
    await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<600});
    await delay(120);
  };
  const layout=async(width,area)=>{
    const info=await evaluate(`(()=>{
      const mobile=document.querySelector('#quality-report');
      const target=mobile.open?mobile:document.documentElement;
      const selectors=mobile.open?['#q-close','.q-tools button','.q-chart','.q-source','.q-bar','.q-sample','.q-notes','.q-inspect article','.q-family-lists li','.q-catalog']
        :['#quality-open','.topbar','.control-panel','#scene','#start-run','.metric-strip','.inspector-tabs'];
      const overflow=Array.from(document.querySelectorAll(selectors.join(','))).filter(n=>{
        const r=n.getBoundingClientRect();
        return r.left < -1 || r.right>innerWidth+1 || n.scrollWidth > n.clientWidth+1;
      }).map(n=>n.id||n.className);
      return {viewport:innerWidth,scrollWidth:target.scrollWidth,clientWidth:target.clientWidth,overflow};
    })()`);
    check(area+'_'+width+'_layout',info.viewport===width && info.scrollWidth<=info.clientWidth+1 && !info.overflow.length,info);
  };
  const correctness=source?.data.schema==='arena-correctness-v1';
  const reportState=source?'ready':'pending';
  const open=state=>`document.getElementById('quality-report')?.open && document.getElementById('quality-content')?.dataset.status==='${state}'`;
  const closed="document.getElementById('quality-report')?.open===false && location.hash!=='#quality'";
  const correctnessUI=async (lang,width)=>{
    if(!correctness)return;
    const value=await evaluate(`(()=>({
      language:document.getElementById('quality-report').lang,
      viewport:innerWidth, manifest:document.querySelector('.q-source code').textContent,
      headline:document.getElementById('q-title').textContent,
      counts:Object.fromEntries([...document.querySelectorAll('#quality-content [data-check]')].map(e=>[e.dataset.check,e.textContent])),
      families:[...document.querySelectorAll('#quality-content [data-family]')].map(e=>[e.dataset.family,e.textContent]),
      hasTimes:!!document.querySelector('.q-chart,.q-timings,.q-compare,.q-delta,.q-bar'),
      text:document.getElementById('quality-content').textContent
    }))()`);
    const data=source.data,name='correctness_'+width+'_'+lang;
    await click('.q-cases summary');
    const chosen=await evaluate(`(()=>{
      const box = document.querySelector('.q-cases');
      for(const field of box.querySelectorAll('select')) {
        field.selectedIndex=field.options.length-1;
        field.dispatchEvent(new Event('change'));
      }
      return {text:box.innerText, fits:box.scrollWidth<=box.clientWidth+1};
    })()`);
    const match=data.manifest.cases.find(r=>r.fault===data.families.at(-1)&&r.documents===data.sizes.at(-1)&&r.seed===data.seeds.at(-1));
    check(name+'_selected_case',chosen.fits&&chosen.text.includes(match.candidate_head)&&chosen.text.includes(match.paired_decisions_sha256));
    await click('.q-cases summary');
    check(name+'_identity',value.viewport===width&&value.language===lang&&value.manifest===data.manifest_sha256&&
      value.headline===(lang==='pl'?'Jakość cyklometru':'Cyclometer quality'));
    check(name+'_all_counts',Object.keys(correctnessFixture.checks).every(k=>
      typeof value.counts[k]==='string'&&Number(value.counts[k].replace(/[^0-9]/g,''))===data.checks[k]),value.counts);
    const labels=Object.fromEntries(value.families);
    check(name+'_families',value.families.length===data.families.length &&
      data.families.every(k=>labels[k]&&labels[k]!==k)&&
      labels.none===(lang==='pl'?'Zwykły obieg dokumentów':'Standard document flow') &&
      labels.revoked_authority===(lang==='pl'?'Cofnięte uprawnienie do publikacji':'Publication permission revoked'));
    check(name+'_no_timings',!value.hasTimes&&!/CPU|p95|[0-9] ms|[0-9]%/i.test(value.text));
  };
  const compare=async (lang,key)=>{
    const values=await evaluate(`(()=>({
      language:document.getElementById('quality-report').lang,
      manifest:document.querySelector('.q-source code').textContent,
      runs:document.querySelector('.q-size strong').textContent,
      headline:document.getElementById('q-title').textContent,
      counts:Object.fromEntries([...document.querySelectorAll('.q-agree [data-count]')].map(e=>[e.dataset.count,e.querySelector('b').textContent])),
      charts:[...document.querySelectorAll('.q-chart')].map(e=>({
        metric:e.dataset.metric, delta:e.querySelector('.q-delta').textContent,
        control:e.querySelector('.q-base').closest('[data-arm]').dataset.arm,
        arms:Object.fromEntries([...e.querySelectorAll('[data-arm]')].map(r=>[r.dataset.arm, r.querySelector('b').textContent]))
      }))
    }))()`);
    const data=source.data, name=lang+'_'+key, locale=lang==='pl'?'pl-PL':'en-GB';
    const number=n=>n.toLocaleString(locale,{useGrouping:true});
    const norm=s=>s.replace(/[\u00a0\u202f]/g,' ').replace(/\u2212/g,'-');
    check(name+'_identity',values.language===lang && values.manifest===data.manifest_sha256 &&
      values.headline===(lang==='pl'?'Jakość cyklometru':'Cyclometer quality') && norm(values.runs)===norm(number(data.runs)));
    check(name+'_counts',['mismatches','effects_mismatches'].every(k=>norm(values.counts[k])===norm(number(data[k]))));
    check(name+'_two_metrics',values.charts.map(c=>c.metric).join(',')==='cpu_ms,p95_ms');
    for(const c of values.charts){
      const metric=c.metric;
      const expected=(data.candidate[metric]/data[key][metric]-1).toLocaleString(locale,{style:'percent',minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:'exceptZero'});
      check(name+'_'+metric+'_delta',norm(c.delta)===norm(expected)&&c.control===key,{shown:c.delta,expected});
      for(const arm of ['baseline','full','candidate']){
        const n=data[arm][metric], shown=n.toLocaleString(locale,{minimumFractionDigits:2,maximumFractionDigits:2,...(n<.01?{maximumSignificantDigits:3}:{})})+' ms';
        check(name+'_'+metric+'_'+arm,norm(c.arms[arm])===norm(shown),{shown:c.arms[arm],expected:shown});
      }
    }
  };
  try {
    results.browser=(await call('Browser.getVersion')).product;
    await call('Page.enable');await call('Runtime.enable');await call('Network.enable');
    await call('Network.setCacheDisabled',{cacheDisabled:true});
    await call('Fetch.enable',{patterns:[{urlPattern:'http://*',requestStage:'Request'},{urlPattern:'https://*',requestStage:'Request'}]});
    const downloads=path.join(out,'downloads');
    fs.mkdirSync(downloads);
    await call('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:downloads});
    await setSize(1500,1120);
    await call('Page.navigate',{url:arenaURL+'#quality'});
    await waitFor(open(reportState),'direct_quality_link');
    await layout(1500,'report');
    await screenshot('quality-desktop-pl');
    await correctnessUI('pl',1500);
    if(source&&!correctness){
      await compare('pl','baseline');
      await click('.q-compare [value=full]');
      await compare('pl','full');
    }
    await click('.q-tools [value=en]');
    check('english_view',await evaluate("document.getElementById('q-title').textContent==='Cyclometer quality'"));
    await correctnessUI('en',1500);
    if(source&&!correctness){
      await compare('en','full');
      await click('.q-compare [value=baseline]');
      await compare('en','baseline');
    }
    if(source){
      await click('#q-download');
      const dest=path.join(downloads,'quality.json');
      for(let i=0;i<100&&!fs.existsSync(dest);i++)await delay(100);
      check('download_exact_bytes',fs.existsSync(dest)&&sha(fs.readFileSync(dest))===source.sha);
    }
    await screenshot('quality-desktop-en');
    for (const [w,h] of [[768,1024],[390,844],[320,760]]) {
      await setSize(w,h);
      await layout(w,'report-en');
      await correctnessUI('en',w);
      if(w===390)await screenshot('quality-mobile-en');
      await click('.q-tools [value=pl]');
      await layout(w,'report-pl');
      await correctnessUI('pl',w);
      if(w===768)await screenshot('quality-tablet-pl');
      if(w===390){
        await screenshot('quality-mobile-pl');
        if(source){
          await evaluate("document.querySelector('.q-source').scrollIntoView({block:'end'})");
          await screenshot('quality-mobile-source');
          await evaluate("document.getElementById('quality-report').scrollTop=0");
        }
      }
      await click('.q-tools [value=en]');
    }
    await click('#q-close');
    await waitFor(closed,'return_from_direct_link');
    check('initial_workspace',await evaluate("!!document.querySelector('#start-run')&&!document.getElementById('workspace').hidden"));
    for (const [w,h] of [[320,760],[390,844],[768,1024],[1500,1120]]) {
      await setSize(w,h);
      await layout(w,'arena');
      if(w===390 || w===1500)await screenshot('arena-'+w);
    }
    const lab=await evaluate("!!document.querySelector('#workspace-lab-tab')");
    results.lab_present=lab;
    if(opts.public)check('public_view_has_no_lab',!lab);
    if(lab)await click('#workspace-lab-tab');
    await click('#quality-open');
    await waitFor(open(reportState),'open_from_navigation');
    await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await waitFor(closed,'escape_closes_report');
    check('focus_restored',await evaluate("document.activeElement.id==='quality-open'"));
    if(lab){
      check('lab_preserved',await evaluate("!document.getElementById('workspace-lab-panel').hidden"));
      await click('#workspace-arena-tab');
    }
    await click('#tab-quality');
    mode='missing';
    await click('#quality-inspector');
    await waitFor(open('pending'),'missing_report_is_pending');
    check('pending_has_no_metrics',await evaluate("!document.querySelector('.q-bar, .q-sample, #q-download')"));
    mode='invalid';
    await click('.q-empty button');
    await waitFor(open('invalid'),'inconsistent_denominator_rejected');
    check('invalid_has_no_metrics',await evaluate("!document.querySelector('.q-bar, .q-sample, #q-download')"));
    if(source) {
      mode='bad-hash';
      await click('.q-empty button');
      await waitFor(open('invalid'),'changed_manifest_rejected');
      check('changed_manifest_hidden',await evaluate("!document.querySelector('.q-cases, .q-sample, #q-download')"));
    }
    mode='normal';
    await click('.q-empty button');
    await waitFor(open(reportState),'recover_original_document');
    await click('#q-close');
    await waitFor(closed,'inspector_return');
    check('inspector_preserved',await evaluate("!document.getElementById('pane-quality').hidden&&document.activeElement.id==='quality-inspector'"));
    check('only_local_gets',blocked.length===0);
    check('no_runtime_errors',errors.length===0);
  } finally {
    try{await call('Browser.close');}catch{}
    ws.close();
    for(const task of pending.values())clearTimeout(task.timer);
  }
}

async function main(){
  if(opts.help){console.log(help);return;}
  if(typeof WebSocket!=='function'||typeof fetch!=='function') throw new Error('Node.js 22+ required.');
  if(!opts.browser) throw new Error('--browser is required');
  if(opts.fixture&&!opts.web) throw new Error('Fixtures are only available together with --web');
  if(opts.web&&opts.url) throw new Error('Specify --web or --url, not both');
  if(opts.fixture&&opts.sha256) throw new Error('Production SHA-256 pin excludes fixture mode');
  if(opts.sha256&&!/^[a-f0-9]{64}$/i.test(opts.sha256))throw new Error('Invalid --sha256 pin');
  const target=path.resolve(opts.output||'evidence/private/quality-ui-'+started.toISOString().replace(/[:.]/g,'-'));
  if(fs.existsSync(target)&&fs.readdirSync(target).length) throw new Error('Expected fresh output directory');
  fs.mkdirSync(target,{recursive:true});
  out=target;
  const profile=fs.mkdtempSync(path.join(os.tmpdir(),'arena-quality-browser-'));
  let child=null,launchError=null,server=null;
  try {
    if(opts.web) server=await serve(path.resolve(opts.web));
    const url=new URL(server?'http://127.0.0.1:'+server.address().port+'/':opts.url||'http://127.0.0.1:18990/');
    if(url.protocol!=='http:'||!['127.0.0.1','localhost','[::1]'].includes(url.hostname)||
      url.username||url.password||url.search||url.hash||url.pathname!=='/') throw new Error('Only local loopback HTTP roots are accepted');
    results.origin=url.origin;
    const resp=await fetch(url.origin+'/quality.json',{signal:AbortSignal.timeout(10000),redirect:'error'});
    let source=null;
    if(resp.status===200) {
      const bytes=Buffer.from(await resp.arrayBuffer());
      source={data:JSON.parse(bytes.toString('utf8')),sha:sha(bytes)};
      results.json_sha256=source.sha;
      results.trial=source.data.trial;
      if(opts.sha256)check('report_pin',source.sha===opts.sha256.toLowerCase());
    } else {
      check('pending_allowed',[404,204].includes(resp.status)&&!opts.sha256&&!opts['expect-ready']&&!opts.fixture);
    }
    if(opts['expect-correctness'])check('correctness_only_report',source?.data.schema==='arena-correctness-v1');
    child=spawn(opts.browser,['--headless=new','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0',
      '--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--disable-background-networking',
      '--disable-component-update','--disable-sync','about:blank'],{windowsHide:true,stdio:['ignore','ignore','pipe'],shell:false});
    child.on('error',error=>{launchError=error;});child.stderr.on('data',()=>{});
    await verify(await waitForDebugPort(profile,child,()=>launchError),url.href,source);
  } finally {
    await stopOwnedBrowser(child);
    if(server)server.close();
    fs.rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200});
  }
}

function finish(err){
  if(opts.help)return;
  results.passed=!err;
  results.completed=new Date().toISOString();
  if(err)results.failure=String(err.message||err);
  if(out)fs.writeFileSync(path.join(out,'quality-verification.json'),JSON.stringify(results,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({passed:results.passed,checks:results.checks.length,error:results.failure,
    trial:results.trial,fixture:results.test_fixture,report_sha256:results.json_sha256,output:out}));
  if(err)process.exitCode=1;
}
main().then(()=>finish(),finish);
