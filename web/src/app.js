import {createClient} from 'genlayer-js';
import {studionet} from 'genlayer-js/chains';
const ADDR='0x4a385CF6A6d6c8b017ee524D08F2e3ff0240c70e', EXP='https://explorer-studio.genlayer.com', RPC='https://studio.genlayer.com/api';
const HEX='0x'+studionet.id.toString(16), PAGE=document.body.dataset.page, Q=new URLSearchParams(location.search);
const $=s=>document.querySelector(s), esc=v=>String(v??'').replace(/[&<>"']/g,c=>`&#${c.charCodeAt(0)};`);
const spin=t=>`<div class="spin" role="status"></div><p style="text-align:center">${t}</p>`;
const gen=w=>{w=BigInt(w);const f=(w%10n**18n).toString().padStart(18,'0').replace(/0+$/,'');return `${w/10n**18n}${f&&'.'+f} GEN`};
const wei=s=>{if(!/^\d+(\.\d{1,18})?$/.test(s))throw Error('Enter a GEN amount such as 0.001');const[a,b='']=s.split('.');return BigInt(a)*10n**18n+BigInt(b.padEnd(18,'0'))};
/* wallet: EIP-6963 */
const wallets=new Map();let W=null,account='',chain='';
addEventListener('eip6963:announceProvider',e=>{wallets.set(e.detail.info.rdns,e.detail)});
dispatchEvent(new Event('eip6963:requestProvider'));
const onAcc=a=>{account=a[0]||'';if(!account)disconnect(false);paint()}, onChain=c=>{chain=c;paint()};
async function connect(d,silent){
  const p=d.provider, a=await p.request({method:silent?'eth_accounts':'eth_requestAccounts'});if(!a.length)return;
  W=d;account=a[0];chain=await p.request({method:'eth_chainId'});p.on?.('accountsChanged',onAcc);p.on?.('chainChanged',onChain);
  localStorage.setItem('stele.w',d.info.rdns);paint();if(!silent&&!right())await switchNet();
}
async function disconnect(revoke=true){
  const p=W?.provider;W=null;account='';localStorage.removeItem('stele.w');p?.removeListener?.('accountsChanged',onAcc);p?.removeListener?.('chainChanged',onChain);paint();
  if(revoke)try{await p?.request({method:'wallet_revokePermissions',params:[{eth_accounts:{}}]})}catch{}
}
const right=()=>Number(chain)===studionet.id;
async function switchNet(){
  const p=W.provider;
  try{await p.request({method:'wallet_switchEthereumChain',params:[{chainId:HEX}]})}
  catch(e){if(e.code===4001)throw e;await p.request({method:'wallet_addEthereumChain',params:[{chainId:HEX,chainName:'GenLayer Studionet',rpcUrls:[RPC],nativeCurrency:{name:'GEN',symbol:'GEN',decimals:18},blockExplorerUrls:[EXP]}]})}
  chain=await p.request({method:'eth_chainId'});paint();
}
function paint(){
  $('#wallet').innerHTML=account?`<span class="net ${right()?'ok':'bad'}">${right()?'Studionet':'Wrong network'}</span> <span title="${esc(account)}">${account.slice(0,6)}…${account.slice(-4)}</span> <button class="alt" id="off">Disconnect</button>`:'<button id="on">Connect wallet</button>';
  $('#banner').hidden=!account||right();
  $('#off')&&($('#off').onclick=()=>disconnect());$('#on')&&($('#on').onclick=pick);
}
function pick(){
  const d=$('dialog'), list=[...wallets.values()];
  d.innerHTML=`<h3>Choose a wallet</h3>${list.map((w,i)=>`<button class="alt" data-i="${i}"><img src="${esc(w.info.icon)}" alt="">${esc(w.info.name)}</button>`).join('')||'<p>No wallet announced itself. Install or enable a browser wallet, then reload.</p>'}<button id="x">Close</button>`;
  d.querySelectorAll('[data-i]').forEach(b=>b.onclick=()=>{d.close();connect(list[b.dataset.i]).catch(e=>toast(e.message))});
  $('#x').onclick=()=>d.close();d.showModal();
}
/* contract */
const plain=v=>v instanceof Map?Object.fromEntries([...v].map(([k,x])=>[k,plain(x)])):Array.isArray(v)?v.map(plain):v&&v.constructor===Object?Object.fromEntries(Object.entries(v).map(([k,x])=>[k,plain(x)])):v;
const reader=createClient({chain:studionet});
const read=async(functionName,args=[])=>plain(await reader.readContract({address:ADDR,functionName,args}));
const F=['founder_text','Founder address','addr'], C=['charter_id','Charter id','id'], K=['case_id','Case id','id'];
/* method, button, who and when, fields */
const WRITES=[
 ['deposit_credit','Deposit credit','Anyone. Bonds are paid from your credit.',[['value','Amount in GEN','gen']]],
 ['withdraw_credit','Withdraw credit','Anyone with available credit. Sends all of it to your wallet.',[]],
 ['create_charter','Create charter','Anyone. You become the founder; it starts as a draft.',[C,['t','Title (max 100)','text'],['p','Preamble (max 500)','area'],['a','Articles, one per line (3 to 12, max 400 each)','lines'],['fb','Filing bond in GEN (min 0.0001)','gen'],['ab','Appeal bond in GEN (min 0.0001)','gen'],['rw','Reply window in minutes (2 to 20160)','min'],['aw','Appeal window in minutes (2 to 20160)','min'],['ps','Strikes for probation (1 to 10)','int'],['ss','Strikes for suspension (not below probation, max 10)','int']]],
 ['lint_charter','Review charter','Founder, while draft. Validators look for contradicting articles.',[C]],
 ['file_case','File case','Anyone but the respondent, on an active charter. Locks the filing bond.',[F,C,K,['r','Respondent address','addr'],['n','Invoked articles (1 to 3 numbers, e.g. 1,3)','nums'],['q','Question (max 240)','area'],['x','Pleaded facts (max 700)','area']]],
 ['reply_to_case','Send reply','Respondent, once, inside the reply window.',[F,C,K,['s','Stance','stance'],['x','Reply (max 500)','area']]],
 ['withdraw_case','Withdraw case','Petitioner, before any ruling attempt. Bond returns.',[F,C,K]],
 ['rule_case','Request ruling','A party or the founder, after a reply or the reply window.',[F,C,K]],
 ['appeal_case','Appeal','The losing side, once, inside the appeal window. Locks the appeal bond.',[F,C,K]],
 ['rule_appeal','Rule the appeal','A party or the founder, on an appealed case.',[F,C,K]],
 ['finalize_case','Finalize case','Anyone, once the open window has run out. Applies bonds and strikes.',[F,C,K]]];
function arg(type,v){v=v.trim();if(!v)throw Error('Fill in every field');
  if(type==='gen')return wei(v);if(type==='min')return BigInt(Math.round(+v*60));if(type==='int')return Number(v);
  if(type==='lines')return v.split('\n').map(s=>s.trim()).filter(Boolean);if(type==='nums')return v.split(',').map(Number);
  if(type==='addr'&&!/^0x[0-9a-fA-F]{40}$/.test(v))throw Error('An address is 0x followed by 40 hex characters');return v}
async function send(m,form,out){
  try{
    if(!W){pick();throw Error('Connect a wallet first')}
    if(!right())await switchNet();
    const args=m[3].map(f=>arg(f[2],form.elements[f[0]].value)), value=m[0]==='deposit_credit'?args.pop():0n;
    out.innerHTML=spin('Confirm in your wallet');
    const client=createClient({chain:studionet,account,provider:W.provider});
    const hash=await client.writeContract({address:ADDR,functionName:m[0],args,value});
    const link=`<a href="${EXP}/tx/${hash}" target="_blank" rel="noopener">View transaction</a>`;
    out.innerHTML=spin('Validators are reaching consensus. This can take a few minutes.')+link;
    const r=await client.waitForTransactionReceipt({hash,status:'ACCEPTED',interval:5000,retries:120});
    const bad=r.txExecutionResultName==='FINISHED_WITH_ERROR'||r.consensus_data?.leader_receipt?.[0]?.execution_result==='ERROR';
    const st=r.statusName||r.status_name||'';
    out.innerHTML=(bad?'<p class="violation">The contract rejected this call. Check who may call it and when, then open the transaction for the reason.</p>':/UNDETERMINED|CANCEL|TIMEOUT/.test(st)?`<p class="violation">No consensus (${esc(st)}). Try again.</p>`:'<div class="seal"><img src="assets/logo.svg" alt="">Accepted</div><p>Open the record to see the new state; a review or ruling may still be undecided.</p>')+link;
  }catch(e){out.innerHTML=`<p class="violation">${esc(e.shortMessage||e.message)}</p>`}
}
/* views */
const fmt=(k,v)=>/_wei$|^total_|balance|liabilities/.test(k)&&k!=='solvent'?gen(v):/(_at|_by)$/.test(k)?(Number(v)?new Date(Number(v)*1000).toLocaleString():'—'):Array.isArray(v)?(k==='articles'?`<ol>${v.map(a=>`<li>${esc(a)}</li>`).join('')}</ol>`:esc(v.join(', ')||'—')):esc(v===''?'—':v);
const table=o=>`<div class="x"><table>${Object.entries(o).map(([k,v])=>`<tr><th>${k.replace(/_/g,' ')}</th><td>${fmt(k,v)}</td></tr>`).join('')}</table></div>`;
async function load(el,fn){el.innerHTML=spin('Reading Studionet');try{el.innerHTML=await fn()}catch(e){el.innerHTML=`<p class="violation">Could not read the contract: ${esc(e.shortMessage||e.message)}</p>`}}
function toast(t){const e=document.createElement('div');e.className='toast';e.textContent=t;document.body.append(e);setTimeout(()=>e.remove(),4500)}
document.addEventListener('click',e=>{const c=e.target.closest('[data-copy]');if(c)navigator.clipboard?.writeText(c.dataset.copy).then(()=>toast('Copied to clipboard'))});
const short=a=>a?`${a.slice(0,6)}…${a.slice(-4)}`:'—',addr=a=>`<code class="chip" data-copy="${esc(a)}" title="Copy address">${short(a)}</code>`,when=t=>Number(t)>1e9?new Date(Number(t)*1000).toLocaleString():'';
const ruling=(h,v,c,t,l)=>v?`<div class="verdict"><h3>${l}</h3>${tag(String(v).replace(/ /g,'_'))}<div class="meter" role="img" aria-label="Confidence ${c}"><b style="width:${Math.min(100,c)}%"></b></div><small>Confidence ${c} of 100</small><p>${esc(t)}</p></div>`:'';
function caseView(d){
  const S=[['Filed',d.filed_at],['Answered',d.replied_at],['Ruled',d.ruled_at],['Appealed',d.appealed_at],['Final',d.status==='final'?1:0]];
  return `<h2>${esc(d.question)}</h2>${tag(d.status)} ${(d.invoked_articles||[]).map(n=>`<span class="chip">Article ${n}</span>`).join('')}
  <ol class="flow" style="counter-reset:none">${S.map(([n,t])=>`<li class="${Number(t)?'on':''}"><i></i>${n}<small>${when(t)}</small></li>`).join('')}</ol>
  <div class="cols"><div class="panel"><h3>Petitioner</h3>${addr(d.petitioner)}<p>${esc(d.facts)}</p><small>Bond ${gen(d.bond_wei||0)}</small></div>
  <div class="panel"><h3>Respondent</h3>${addr(d.respondent)}<p>${d.reply_text?`<span class="tag">${esc(d.reply_stance)}</span> ${esc(d.reply_text)}`:d.deemed_admitted?'No reply was sent, so the facts are deemed admitted.':'Awaiting reply.'}</p></div></div>
  ${ruling(0,d.verdict,d.confidence,d.holding,'Ruling')}${d.rationale?`<blockquote>${esc(d.rationale)}</blockquote>`:''}${ruling(0,d.appeal_verdict,d.appeal_confidence,d.appeal_holding,'Appeal ruling')}
  <details><summary>Full record</summary>${table(d)}</details>`}
const tag=s=>`<span class="tag ${esc(s)}">${esc(s||'pending')}</span>`;
const pager=(d,o)=>{const q=new URLSearchParams(Q);let h='';if(o){q.set('o',Math.max(0,o-10));h+=`<a href="?${q}">Newer</a> `}if(d.has_more){q.set('o',o+10);h+=`<a href="?${q}">Older</a>`}return h};
const form=(fields,extra='')=>fields.map(([n,l,t])=>`<label>${l}${t==='area'||t==='lines'?`<textarea name="${n}">${esc(Q.get(n))}</textarea>`:t==='stance'?`<select name="${n}"><option>admit</option><option>dispute</option></select>`:`<input name="${n}" value="${esc(Q.get(n))}">`}</label>`).join('')+extra;
const VIEWS={
 home(m){m.innerHTML=`<div class="hero"><div><h1>A charter court that <em>remembers its own rulings</em></h1><p>Inscribe a short charter, bring a case, and GenLayer validators rule on it. Each final ruling on the merits becomes precedent that later cases must answer to.</p><a class="btn" href="charters.html">Browse charters</a> <a class="btn alt" href="demo.html">Watch the demo</a></div><div class="tablet">${['The charter is inscribed','Validators test it for conflict','A case is pleaded and answered','A verdict is reached','The ruling becomes precedent'].map((t,i)=>`<p style="--i:${i}">${t}</p>`).join('')}<img src="assets/logo.svg" width="54" alt=""></div></div><h2>The court today</h2><div class="cols stats" id="st"></div><h2>From charter to precedent</h2><ol class="steps"><li>The founder creates a charter and asks for a consistency review.</li><li>A petitioner deposits credit and files a case, invoking up to three articles.</li><li>The respondent admits, disputes, or stays silent.</li><li>Validators rule. The losing side may appeal once.</li><li>Finalizing settles bonds, records standing and indexes the precedent.</li></ol><h2>On-chain</h2><div class="panel x"><table><tr><th>Network</th><td>GenLayer Studionet, chain ID 61999</td></tr><tr><th>Contract</th><td><code class="chip" data-copy="${ADDR}" title="Copy address">${ADDR}</code> ${link(`${EXP}/address/${ADDR}`,'Open in explorer')}</td></tr><tr><th>RPC</th><td>${RPC}</td></tr><tr><th>Source</th><td>${link('https://github.com/reza9133/stele','github.com/reza9133/stele')}</td></tr></table></div>`;
   load($('#st'),async()=>{const[n,a]=await Promise.all([read('get_charter_count'),read('get_accounting')]);return [['Charters',n],['Credit held',gen(a.total_credits)],['Bonds locked',gen(a.total_locked_bonds)],['Solvent',a.solvent?'Yes':'No']].map(([k,v])=>`<div class="panel"><b>${v}</b>${k}</div>`).join('')})},
 charters(m){const f=Q.get('f'),c=Q.get('c'),k=Q.get('k'),o=+Q.get('o')||0,base=`f=${encodeURIComponent(f)}&c=${encodeURIComponent(c)}`,pre=`founder_text=${encodeURIComponent(f)}&charter_id=${encodeURIComponent(c)}`;
  m.innerHTML=`<h1>${k?'Case record':c?'Charter':'Charters'}</h1>${c?'':'<form class="panel" id="go"><h3>Open a charter</h3><div class="cols"><label>Founder address<input name="f" required></label><label>Charter id<input name="c" required></label></div><button>Open</button></form>'}<div id="v"></div>`;const v=$('#v');
  $('#go')&&($('#go').onsubmit=e=>{e.preventDefault();location.search=`?f=${encodeURIComponent(e.target.f.value.trim())}&c=${encodeURIComponent(e.target.c.value.trim())}`});
  if(!c)return load(v,async()=>{const d=await read('list_charters',[BigInt(o),10n]);return (d.entries.map(e=>`<div class="panel"><h3><a href="?f=${e.founder}&c=${encodeURIComponent(e.charter_id)}">${esc(e.title)}</a></h3>${tag(e.status)} ${e.article_count} articles, ${e.case_count} cases, ${e.precedent_count} precedents</div>`).join('')||'<p>No charters yet. <a href="act.html?m=create_charter">Create the first one</a>.</p>')+pager(d,o)});
  if(k)return load(v,async()=>{const d=await read('get_case',[f,c,k]);return `<div class="acts">${['reply_to_case','withdraw_case','rule_case','appeal_case','rule_appeal','finalize_case'].map(x=>`<a class="btn alt" href="act.html?m=${x}&${pre}&case_id=${encodeURIComponent(k)}">${WRITES.find(w=>w[0]===x)[1]}</a> `).join('')}${caseView(d)}</div>`});
  v.innerHTML=`<p><a class="btn" href="act.html?m=file_case&${pre}">File case</a> <a class="btn alt" href="act.html?m=lint_charter&${pre}">Review charter</a></p><div id="a"></div><h2>Cases</h2><div id="b"></div><h2>Look up</h2><div class="cols"><form class="panel" id="pf">${form([['n','Precedents for articles (e.g. 1,2)']])}<button>Find precedents</button><div></div></form><form class="panel" id="sf">${form([['w','Standing of address']])}<button>Show standing</button><div></div></form></div>`;
  load($('#a'),async()=>`<div class="panel">${table(await read('get_charter',[f,c]))}</div>`);
  load($('#b'),async()=>{const d=await read('list_cases',[f,c,BigInt(o),10n]);return (d.entries.map(e=>`<div class="panel"><a href="?${base}&k=${encodeURIComponent(e.case_id)}">${esc(e.case_id)}: ${esc(e.question)}</a><br>${tag(e.status)} ${tag(e.final_verdict||e.verdict)}</div>`).join('')||'<p>No cases filed yet.</p>')+pager(d,o)});
  $('#pf').onsubmit=e=>{e.preventDefault();load(e.target.querySelector('div'),async()=>{const d=await read('get_precedents',[f,c,e.target.n.value.split(',').map(Number)]);return d.precedents.map(table).join('')||'<p>No precedent for these articles.</p>'})};
  $('#sf').onsubmit=e=>{e.preventDefault();load(e.target.querySelector('div'),async()=>table(await read('get_standing',[f,c,e.target.w.value.trim()])))}},
 act(m){m.innerHTML=`<div class="side"><aside>${WRITES.map(w=>`<button class="alt" data-m="${w[0]}">${w[1]}</button>`).join('')}</aside><div><div id="v"></div><div class="panel"><h3>Your credit</h3><button id="cr">Check balance</button><div id="cv"></div></div></div></div>`;
  const show=id=>{const w=WRITES.find(x=>x[0]===id)||WRITES[0];$('#v').innerHTML=`<form class="panel"><h2>${w[1]}</h2><p>${w[2]}</p>${form(w[3])}<button>${w[1]}</button><div id="out" aria-live="polite"></div></form>`;$('#v form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;await send(w,e.target,$('#out'));b.disabled=false}};
  m.querySelectorAll('[data-m]').forEach(b=>b.onclick=()=>show(b.dataset.m));show(Q.get('m'));
  $('#cr').onclick=()=>account?load($('#cv'),async()=>`<p>${gen(await read('get_available_credit',[account]))} available</p>`):pick()},
 docs(m){const sec=[
  ['What Stele is','<p>Stele decides how a charter applies to conduct that the parties plead. It does not find facts or verify identities, and it is not legal advice.</p>'],
  ['Quick start','<ol><li>Connect a wallet and switch to GenLayer Studionet (chain 61999).</li><li>Create a charter, then review it. Only a passing review opens it.</li><li>Deposit credit at least equal to the filing bond.</li><li>File a case. The respondent replies from their own wallet.</li><li>Request a ruling, appeal if you lost, then finalize.</li><li>Withdraw your credit.</li></ol>'],
  ['Network and contract',`<div class="x"><table><tr><th>Network</th><td>GenLayer Studionet, chain ID 61999 (0xF22F), currency GEN</td></tr><tr><th>Contract</th><td><code>${ADDR}</code></td></tr><tr><th>Explorer</th><td>${link(`${EXP}/address/${ADDR}`,'Open the contract')}</td></tr><tr><th>RPC</th><td>${RPC}</td></tr></table></div>`],
  ['States','<p>Charter: draft, then active or rejected. Case: filed, ruled, appealed, final, or withdrawn.</p>'],
  ['Verdicts','<table><tr><th><code>violation</code></th><td>The conduct breaches an article. The respondent gets a strike.</td></tr><tr><th><code>no_violation</code></th><td>No article is breached. The respondent is exonerated.</td></tr><tr><th><code>inadmissible</code></th><td>Hypothetical, out of scope or abusive. The filing bond goes to the respondent.</td></tr><tr><th><code>facts_in_dispute</code></th><td>A material fact is genuinely contested.</td></tr></table><p>A ruling needs confidence of at least 80. Below that the case stays open to retry.</p>'],
  ['Records and vocabulary','<p>Charter ids are up to 48 characters. A reply takes the stance <code>admit</code> or <code>dispute</code>. A ruling that cites precedent labels each one <code>follows</code>, <code>distinguishes</code> or <code>not_relevant</code>. A finished case carries a disposition: <code>unappealed</code>, <code>affirmed</code>, <code>reversed</code>, <code>appeal_inconclusive</code>, <code>unruled</code> or <code>withdrawn</code>. Each ruling also records whether either side tried to steer the validators: <code>petitioner</code>, <code>respondent</code>, <code>none</code> or <code>unclear</code>.</p>'],
  ['Precedent','<p>Only final violation and no-violation rulings are indexed. A new case is shown up to 3 recent ones that share its articles. A ruling that says it follows a precedent must reach the same verdict.</p>'],
  ['Appeals','<p>The appeal is a blind re-judgment. The same verdict affirms and forfeits the appeal bond. A reversal needs a different verdict at confidence 90 or more. An appeal that never concludes leaves the first ruling in place and returns the appeal bond.</p>'],
  ['Money','<p>Bonds are locked from deposited credit and move only between the two parties. No ruling sends a transfer; you withdraw your own credit.</p>'],
  ['Retries and deadlines','<p>A ruling must be reached within 3 days after the reply window. Each case allows 6 calls and 3 assessments; a review allows 5 calls and 3 assessments. Cooldowns start at 60 seconds and double up to 1 hour.</p>'],
  ['Write methods',`<div class="x"><table>${WRITES.map(w=>`<tr><th><code>${w[0]}</code></th><td>${w[2]}</td></tr>`).join('')}</table></div>`],
  ['Read methods','<p><code>get_info, get_accounting, get_available_credit, get_charter_count, list_charters, get_charter, list_cases, get_case, get_precedents, get_standing</code>. Lists are newest first, at most 20 per page. Standing is good standing, probation or suspended, from the charter’s strike thresholds.</p>'],
  ['Wallets','<p>Wallets are discovered with EIP-6963. Disconnect asks the wallet to revoke access and stops automatic reconnection. Wallets without revocation support may still list this site as connected in their own settings.</p>'],
  ['Run this site','<p>In <code>web/</code> run <code>npm install</code> and <code>npm run build</code>, then serve <code>dist</code> from any static host. The workflow <code>.github/workflows/pages.yml</code> publishes it to GitHub Pages: in the repository settings open Pages and choose GitHub Actions as the source. The contract address is the <code>ADDR</code> constant in <code>web/src/app.js</code>.</p>'],
  ['Troubleshooting','<p>“Contract rejected”: check the sender, the status and the time window. “Insufficient available credit”: deposit first. A long wait is normal while validators run their models.</p>']];
  m.innerHTML=`<div class="side"><aside>${sec.map((s,i)=>`<p><a href="#s${i}">${s[0]}</a></p>`).join('')}</aside><div><h1>Documentation</h1><input id="q" placeholder="Search the docs" aria-label="Search the docs">${sec.map((s,i)=>`<section class="panel" id="s${i}"><h2>${s[0]}</h2>${s[1]}</section>`).join('')}</div></div>`;$('#q').oninput=e=>document.querySelectorAll('section.panel').forEach(x=>x.hidden=!x.textContent.toLowerCase().includes(e.target.value.toLowerCase()))},
 async demo(m){m.innerHTML=`<h1>How to use Stele</h1><p>A silent, captioned walkthrough. The wallet shown is a demonstration stand-in, and no live transaction is sent.</p><div id="l">${spin('Loading video')}</div><video controls playsinline preload="auto" hidden></video><p id="ch"></p>`;const v=$('video');
  try{const[b,c]=await Promise.all([fetch('assets/demo.mp4').then(r=>{if(!r.ok)throw 0;return r.blob()}),fetch('assets/chapters.json').then(r=>r.json())]);v.src=URL.createObjectURL(b);v.hidden=false;$('#l').remove();
   $('#ch').innerHTML=c.map(([t,n])=>`<button class="alt" data-t="${t}">${Math.floor(t/60)}:${String(Math.floor(t%60)).padStart(2,'0')} ${n}</button> `).join('');
   $('#ch').querySelectorAll('button').forEach(x=>x.onclick=()=>{v.currentTime=+x.dataset.t;v.play()})}catch{$('#l').textContent='The video could not be loaded. Serve the site over http, not from a file.'}}};
const link=(h,t)=>`<a href="${h}" target="_blank" rel="noopener">${t}</a>`;
document.body.innerHTML=`<header><div class="wrap"><a class="brand" href="index.html"><img src="assets/logo.svg" width="38" alt="">Stele</a><nav>${[['index','home','Court'],['charters','charters','Charters'],['act','act','Actions'],['docs','docs','Docs'],['demo','demo','Demo']].map(([h,p,t])=>`<a href="${h}.html" ${p===PAGE?'aria-current="page"':''}>${t}</a>`).join('')}</nav><div id="wallet"></div></div></header><div id="banner" hidden>Your wallet is on another network. <button id="sw">Switch to GenLayer Studionet</button></div><main class="wrap"></main><footer><div class="wrap">Built on <img src="assets/genlayer-logo.svg" height="22" alt="GenLayer">${link(`${EXP}/address/${ADDR}`,'Contract '+ADDR.slice(0,8)+'…'+ADDR.slice(-6))}${link('https://github.com/reza9133/stele','GitHub')}${link('https://x.com/amirhp771','X @amirhp771')}</div></footer><dialog></dialog>`;
$('#sw').onclick=()=>switchNet().catch(e=>toast(e.message));paint();VIEWS[PAGE]($('main'));
const io=new IntersectionObserver((es,o)=>es.forEach(x=>{if(x.isIntersecting){x.target.classList.add('in');o.unobserve(x.target)}}),{threshold:.05});
const rv=()=>document.querySelectorAll('.panel:not(.rv)').forEach(p=>{p.classList.add('rv');io.observe(p)});new MutationObserver(rv).observe($('main'),{childList:true,subtree:true});rv();
setTimeout(()=>{const d=wallets.get(localStorage.getItem('stele.w'));if(d)connect(d,true).catch(()=>{})},300);
