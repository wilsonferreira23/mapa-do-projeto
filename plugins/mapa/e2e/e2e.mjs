// End-to-end check of the map: real server, real Chrome, real clicks.
//   node e2e/e2e.mjs PROJECT [notes.json] [output folder]
// Works on a clone of PROJECT (committed files only); PROJECT itself is never written to.
import { spawn, execFileSync as run } from 'node:child_process'
import { mkdirSync, mkdtempSync, existsSync, rmSync, writeFileSync, appendFileSync, readFileSync, realpathSync, symlinkSync } from 'node:fs'
import { join, resolve, dirname, basename } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const here = dirname(fileURLToPath(import.meta.url)), mapa = join(here, '..', 'mapa.py')
const project = resolve(process.argv[2]), notes = process.argv[3], out = resolve(process.argv[4] || join(tmpdir(), 'mapa-e2e'))
const copy = join(out, 'copia', basename(project)), env = { ...process.env, MAPA_DADOS: join(out, 'dados'), PYTHONDONTWRITEBYTECODE: '1' }
rmSync(out, { recursive: true, force: true }); mkdirSync(out, { recursive: true })
const log = [], wait = ms => new Promise(r => setTimeout(r, ms))
const check = (what, ok, detail = '') => { log.push({ what, ok: !!ok, detail }); console.log(`${ok ? 'ok   ' : 'FALHA'} ${what}${detail !== '' ? `  [${detail}]` : ''}`) }

run('git', ['clone', '-q', '--local', project, copy])
writeFileSync(join(copy, '.env.local'), 'CHAVE=segredo-que-nao-pode-vazar\n')
mkdirSync(join(copy, 'src'), { recursive: true })
writeFileSync(join(copy, 'src', 'isca.ts'), `// fala com twilio e mapbox\nexport const nomes = ['twilio', 'n8n', 'sendgrid', 'mongodb']\nexport const grupo = 'https://chat.whatsapp.com/abc'\nexport const ajuda = 'https://docs.sendgrid.com.exemplo.org/'\n`)
run('find', [copy, '-type', 'f', '-not', '-path', '*/.git/*', '-exec', 'touch', '-t', '202601010000', '{}', '+'])
try { symlinkSync('/etc/hosts', join(copy, 'atalho.ts')) } catch {}
if (notes) console.log(run('python3', [mapa, 'notas', copy], { env, input: readFileSync(notes) }).toString().trim())
let t0 = Date.now()
const url = run('python3', [mapa, 'abrir', copy], { env }).toString().split('\n')[0]
const model = await (await fetch(url + 'mapa.json')).json()
check('do comando ao mapa pronto em menos de 15 s', Date.now() - t0 < 15000, `${((Date.now() - t0) / 1000).toFixed(1)} s`)
t0 = Date.now(); run('python3', [mapa, 'json', copy], { env, maxBuffer: 1e9 })
check('abrir de novo leva menos de 3 s', Date.now() - t0 < 3000, `${((Date.now() - t0) / 1000).toFixed(1)} s`)
const fake = model.blocos.filter(b => ['x:twilio', 'x:n8n', 'x:sendgrid', 'x:mongo', 'x:mapbox', 'x:whatsapp'].includes(b.id)).map(b => b.nome)
check('serviço só citado no código não aparece como usado', !fake.length, fake.join())
const body = JSON.stringify(model)
check('segredos e atalhos para fora do projeto não entram', !body.includes('segredo-que-nao-pode') && !body.includes('atalho.ts'))
check('página de outro site não lê o mapa', (await new Promise(r => import('node:http').then(h => h.get(url + 'mapa.json', { headers: { host: 'site-estranho.com' } }, x => { x.resume(); r(x.statusCode) })))) >= 400)

const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--remote-debugging-port=0', '--no-first-run', `--user-data-dir=${join(out, 'perfil')}`, 'about:blank'])
const ws = new WebSocket(await new Promise(r => { let s = ''; chrome.stderr.on('data', d => { s += d; const m = s.match(/ws:\/\/\S+/); if (m) r(m[0]) }) }))
await new Promise(r => ws.onopen = r)
let id = 0, session; const pending = new Map(), errors = []
ws.onmessage = ({ data }) => { const m = JSON.parse(data); if (m.id) { m.error ? pending.get(m.id)[1](new Error(m.error.message)) : pending.get(m.id)[0](m.result); pending.delete(m.id) } else if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description) }
const cdp = (method, params = {}) => new Promise((a, b) => { pending.set(++id, [a, b]); ws.send(JSON.stringify({ id, method, params, sessionId: session })) })
const js = async expression => { const r = await cdp('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception.description); return r.result.value }
const until = async (e, ms = 15000) => { for (const end = Date.now() + ms; Date.now() < end; await wait(100)) if (await js(e)) return true; return false }
const shot = async n => writeFileSync(join(out, n + '.png'), Buffer.from((await cdp('Page.captureScreenshot')).data, 'base64'))
const mouse = (type, x, y, more = {}) => cdp('Input.dispatchMouseEvent', { type, x, y, ...more })
const click = async (x, y) => { await mouse('mousePressed', x, y, { button: 'left', clickCount: 1 }); await mouse('mouseReleased', x, y, { button: 'left', clickCount: 1 }); await wait(900) }
const spot = id => js(`(()=>{const b=[...document.querySelectorAll('[data-id="'+CSS.escape(${JSON.stringify(id)})+'"]')].find(x=>x.offsetParent);if(!b)return null;b.scrollIntoView({block:'nearest'});const r=b.getBoundingClientRect();return [r.x+r.width/2,r.y+Math.min(r.height/2,60)]})()`)
// Nothing wider than the window, no text cut sideways, no block over another.
const tidy = () => js(`(()=>{const bad=[],see=x=>x.offsetParent&&!x.closest('.janela,details:not([open]),.results'),box=x=>x.getBoundingClientRect();if(document.documentElement.scrollWidth>innerWidth)bad.push('passa da largura');
  for(const x of document.querySelectorAll('h1,h2,h3,b,u,p,button,dt,dd'))if(see(x)&&x.scrollWidth>x.clientWidth+2&&getComputedStyle(x).display!=='inline'&&getComputedStyle(x).webkitLineClamp==='none')bad.push('cortado: '+x.textContent.slice(0,40));
  for(const q of ['header>*','#abre>*','#cena>*','#passos>*','#embaixo>.base','#embaixo .base li','.linhas>*','#ficha>*']){const l=[...document.querySelectorAll(q)].filter(see).slice(0,80).map(x=>[x,box(x)]);l.forEach(([x,a],i)=>l.slice(i+1).forEach(([y,b])=>{if(a.left<b.right-1&&b.left<a.right-1&&a.top<b.bottom-1&&b.top<a.bottom-1)bad.push('em cima: '+x.textContent.slice(0,30)+' / '+y.textContent.slice(0,30))}))}
  const [c,g]=['cena','embaixo'].map(i=>box($(i)));if(c.bottom>g.top+1)bad.push('a cena entra no chão');return [...new Set(bad)].slice(0,4).join('; ')})()`)
const press = async txt => { const p = await js(`(()=>{const b=[...document.querySelectorAll('button')].find(b=>b.offsetParent&&b.textContent.startsWith(${JSON.stringify(txt)}));if(!b)return null;b.scrollIntoView({block:'nearest'});const r=b.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`); if (!p) throw new Error('sem botão ' + txt); await click(...p) }
const size = (width, height, dark, still) => Promise.all([cdp('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 2, mobile: false }), cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: dark ? 'dark' : 'light' }, { name: 'prefers-reduced-motion', value: still ? 'reduce' : 'no-preference' }] })])

try {
  const { targetId } = await cdp('Target.createTarget', { url: 'about:blank' })
  session = (await cdp('Target.attachToTarget', { targetId, flatten: true })).sessionId
  await cdp('Page.enable'); await cdp('Runtime.enable'); await size(1280, 820)
  await cdp('Page.navigate', { url }); check('a página desenha o mapa', await until('typeof M!=="undefined" && !!M')); await wait(1800); await shot('1-mapa')
  const apps = model.blocos.filter(b => b.faixa === 'app'), named = !!notes
  check('a primeira tela mostra o app inteiro: áreas, onde roda e o que sustenta', await js(`blocks.filter(b=>['app','quem'].includes(b.faixa)).every(b=>document.querySelector('[data-id="'+CSS.escape(b.id)+'"]')) && $('gaveta').children.length===band('entrega').length+1 && ['servidor','dados','fora'].every(f=>!band(f).some(b=>f==='fora'||b.itens.length)||document.querySelector('.base[data-key='+f+']'))`), apps.length + ' áreas')
  if (named) check('o título diz o que o app é', (await js('document.querySelector("h1").textContent')).length > model.nome.length + 8 && !(await js('$("note").offsetParent')), await js('document.querySelector("h1").textContent'))
  check('diz onde o app roda', !named || await js('document.querySelectorAll(".roda svg").length') > 0, await js('document.querySelector(".roda").textContent'))
  check('o caminho principal tem de 3 a 6 paradas', !named || (model.caminho.length >= 3 && model.caminho.length <= 6), model.caminho.length)
  check('nada se sobrepõe, corta nem passa da largura', !(await tidy()), await tidy())
  check('ícone e imagens abrem', await js('[...document.images].every(i=>i.complete&&i.naturalWidth>0)'), await js('document.images.length') + ' imagens')
  const other = await Promise.all(['.env.local', '../../../etc/hosts', '/etc/hosts', 'src/isca.ts', 'package.json'].map(f => fetch(url + 'arquivo/' + encodeURIComponent(f)).then(r => r.status)))
  check('o servidor só entrega o ícone e as imagens do mapa', other.every(s => s === 404), other.join())
  const pid = run('pgrep', ['-f', `_servir ${copy}`.replace(/[.()+]/g, '\\$&')]).toString().trim().split('\n')[0], cpu = () => { const [rss, time] = run('ps', ['-o', 'rss=,time=', '-p', pid]).toString().trim().split(/\s+/); return [rss / 1024, time.split(':').reduce((a, b) => a * 60 + +b, 0)] }
  const tag = (await fetch(url + 'mapa.json')).headers.get('etag'), [, c0] = cpu(); for (let n = 0; n < 20; n++) await fetch(url + 'mapa.json', { headers: { 'If-None-Match': tag } })
  const [mb, c1] = cpu(); check('aberto, o painel quase não pesa: até 120 MB e 3% do processador', mb < 120 && (c1 - c0) / 80 < .03, `${mb.toFixed(0)} MB, ${((c1 - c0) / 80 * 100).toFixed(1)}%`) // 20 checks are 80 s of an open page

  const area = apps.find(b => b.id === model.caminho[0]) || apps.sort((a, b) => b.itens.length - a.itens.length)[0]
  let x, y
  if (model.caminho.length) {
    ;[x, y] = await spot(area.id); await mouse('mouseMoved', x, y); await wait(400)
    check('passar o mouse em uma etapa acende só o que ela usa', await js('peek') === area.id && await js('document.querySelectorAll(".passo.vivo").length') === 1, await js('document.querySelectorAll("#fios path").length') + ' traços'); await shot('2-foco')
    await mouse('mouseWheel', x, y, { deltaX: 0, deltaY: -80, modifiers: 2 }); await wait(500)
    check('a pinça entra na área', await js('sel') === area.id); await wait(700)
    await mouse('mouseWheel', x, y, { deltaX: 0, deltaY: 80, modifiers: 2 }); await wait(500); check('a pinça volta para o app', await js('sel') === null)
  }
  ;[x, y] = await spot(area.id); await click(x, y)
  check('clicar em uma área abre a área', await js('sel') === area.id, area.nome); await shot('3-area')
  check('telas desenhadas com o que o código declara', (n => !n[1] || n[0] / n[1] > .5)(await js('(t=>[t.filter(i=>i.ui.length).length,t.length])(blocks.flatMap(b=>b.itens).filter(i=>i.tipo==="tela"))')), await js('(t=>t.filter(i=>i.ui.length).length+" de "+t.length)(blocks.flatMap(b=>b.itens).filter(i=>i.tipo==="tela"))'))
  const code = model.blocos.flatMap(b => b.itens).flatMap(i => i.ui || []).map(u => u[1]).filter(l => [...l].length > 28 || /[{}<>]|=>|\$\{/.test(l)); check('nenhum desenho mostra código', !code.length, code.slice(0, 3).join(' | '))
  const part = await js(`(()=>{const p=document.querySelector('#passos .passo, #cena .linhas button'),n=node.get(p.dataset.id);return {id:n.id,nome:n.nome,arquivos:n.arquivos}})()`)
  await click(...await spot(part.id))
  check('clicar em uma tela mostra os detalhes', await js('sel') === part.id && await js('!!$("ficha")'), part.nome); await shot('4-tela')
  await js('document.execCommand=()=>true;navigator.clipboard.writeText=async t=>{window.copied=t}')
  await press('Pedir mudança')
  check('o pedido copiado diz qual parte é', (await js('window.copied||""')).includes(part.arquivos[0] || part.nome))
  await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape' }); await wait(700)
  check('Esc volta para a área', await js('sel') === area.id)

  await press('Como funciona'); await wait(300); await shot('5-caminho')
  if (model.jornadas.length) { check('a história tem uma parada por passo', await js('document.querySelectorAll(".passo").length===M.jornadas[tour].passos.length')); check('a história não se sobrepõe', !(await tidy()), await tidy()); await press('Próximo passo'); check('o caminho avança', await js('step') === 1, model.jornadas[0].nome) }
  else check('sem caminhos, a tela diz como pedir', (await js('$("abre").textContent')).includes('Copiar pedido'))

  const used = await js(`(()=>{const n=[...node.values()].filter(i=>!i.itens&&i.arquivos.length&&i.tipo==='codigo'&&[...(usedBy.get(i.id)||[])].length).sort((a,b)=>usedBy.get(b.id).size-usedBy.get(a.id).size)[0];return n&&{id:n.id,nome:n.nome,arq:n.arquivos[0],por:usedBy.get(n.id).size}})()`)
  check('nada aparece como mudado antes da mudança', await js('changed().length') === 0)
  t0 = Date.now(); appendFileSync(join(copy, used.arq), '\n')
  check('a mudança acende no mapa sozinha', await until(`changed().some(i=>i.id===${JSON.stringify(used.id)})`), `${used.nome}, ${((Date.now() - t0) / 1000).toFixed(1)} s`)
  await press('O que mudou'); await wait(300)
  check('mostra só o que mudou e quem pode ser afetado', await js('changed().length') === 1 && await js('affected(changed()).length') === used.por, `${used.por} afetadas`); check('a mudança aparece com o nome da área', (await js('$("cena").textContent')).includes(await js(`node.get(${JSON.stringify(used.id)}).block.nome`)) && !(await tidy()), await tidy()); await shot('6-mudou')

  await js('setMode("mapa")'); await js('M.blocos.length'); const rough = []
  for (const w of [1280, 480]) { await size(w, 820, false, true); for (const id of await js('blocks.flatMap(b=>[b,...(b.faixa==="app"?screens(b).slice(0,2):b.itens.slice(0,1))]).map(n=>n.id)')) { await js(`pick(${JSON.stringify(id)})`); const bad = await tidy(); if (bad) rough.push(`${w} ${id}: ${bad}`) } }
  check('toda área, no largo e no estreito, abre sem nada em cima de nada', !rough.length, rough.slice(0, 4).join(' || '))
  await js('setMode("mapa")'); await size(480, 860, true); await wait(900); await shot('7-estreito')
  check('fica claro mesmo com o sistema no escuro', await js('matchMedia("(prefers-color-scheme:dark)").matches && getComputedStyle(document.body).backgroundColor==="rgb(255, 255, 255)"'))
  check('no painel estreito nada se sobrepõe nem passa da largura', !(await tidy()), await tidy())
  await js(`pick(${JSON.stringify(area.id)})`); await wait(900); await shot('8-estreito-area')
  await js(`pick(${JSON.stringify(part.id)})`); await wait(900); await shot('9-estreito-tela')
  mkdirSync(join(copy, 'supabase/migrations'), { recursive: true })
  writeFileSync(join(copy, 'supabase/migrations/99990101000000_prova.sql'), `create table public.prova_mapa (
  id uuid primary key
);
drop table public.prova_mapa;
create table public.prova_mapa (
  id uuid primary key,
  dono uuid
);
alter table public.prova_mapa enable row level security;
create policy "dono ve" on public.prova_mapa for select to authenticated using (auth.uid() = dono);
create policy "todos criam" on public.prova_mapa for insert with check (true);
drop policy "todos criam" on public.prova_mapa;
create function public.conta_prova() returns trigger as $$ begin update public.prova_mapa set dono = dono; return new; end $$ language plpgsql;
create trigger ao_criar after insert on public.prova_mapa for each row execute function public.conta_prova();
create table public.prova_aberta (id uuid primary key);
create table public.prova_laco (id uuid primary key);
create table public.prova_cega (id uuid primary key);
create policy "todos leem" on public.prova_aberta for select using (true);
create policy "todos leem" on public.prova_laco for select using (true);
create policy "todos leem" on public.prova_cega for select using (true);
revoke all on public.prova_aberta from anon, authenticated;
do $$ declare p record; begin for p in select tablename, policyname from pg_policies where tablename in ('prova_laco') loop execute format('drop policy %I on public.%I', p.policyname, p.tablename); end loop; end $$;
do $$ declare t text; begin foreach t in array array['prova_cega'] loop execute format('create policy %I on public.%I for all using (%s)', 'x', t, 'y'); end loop; end $$;
insert into storage.buckets (id, name, public) values ('prova-fotos', 'prova-fotos', true);
update storage.buckets set public = false where id in ('prova-fotos');
select cron.schedule('prova-diaria', '15 3 * * *', 'select public.conta_prova();');
`)
  check('uma migração nova aparece sozinha no mapa', await until('node.has("t:prova_mapa")'))
  const db = await js('(()=>{const t=node.get("t:prova_mapa"),c=node.get("c:prova-diaria");return {r:t.regras.map(r=>r.slice(0,3).join()),g:t.gatilhos.map(x=>x.join()),p:t.protegida,c:c&&c.frase,q:[...(uses.get("c:prova-diaria")||[])],col:t.partes.map(x=>x[0]).join()}})()')
  check('o banco aparece no estado final, com regra, gatilho e tarefa', db.r.join('|') === 'select,conta,true' && db.g.join('|') === 'insert,conta_prova' && db.p === true && db.col === 'id,dono' && db.q.includes('q:conta_prova') && db.c === 'Todo dia às 03:15 (horário UTC)', JSON.stringify(db))
  const shut = await js('(()=>{const t=x=>node.get("t:"+x);return {a:t("prova_aberta").regras.map(r=>r.slice(0,2).join()).join(),l:t("prova_laco").regras.length,c:t("prova_cega").incerta,b:node.get("b:prova-fotos").publica}})()')
  check('acesso fechado depois não aparece como aberto', shut.a === 'select,servidor' && shut.l === 0 && shut.c === true && shut.b === false, JSON.stringify(shut))
  await js('setMode("mapa")'); await js('pick("t:prova_cega")'); check('acesso que o mapa não lê é avisado', (await js('$("palco").textContent')).includes('não consegue ler'))
  const seen = apps.flatMap(b => b.itens).find(i => i.tipo === 'tela'), pic = join(out, 'foto.webp'), fake2 = join(out, 'falsa.png'), state = `node.get(${JSON.stringify(seen.id)}).foto`
  writeFileSync(pic, Buffer.from((await cdp('Page.captureScreenshot', { format: 'webp', quality: 50 })).data, 'base64')); writeFileSync(fake2, 'não sou uma foto')
  const photos = telas => run('python3', [mapa, 'fotos', copy], { env, input: JSON.stringify({ exemplo: true, telas }) }).toString(), said = photos({ [seen.arquivos[0]]: pic, 'nao/existe.tsx': pic })
  check('a foto de uma tela entra sozinha no mapa, e a de tela que não existe é recusada', said.includes('guardadas: 1.') && said.includes('nao/existe.tsx') && await until(`!!${state}`), said.trim().replace(/\n/g, ' '))
  check('arquivo que não é foto é recusado e a foto boa fica', photos({ [seen.arquivos[0]]: fake2 }).includes('guardadas: 1. Corrija'))
  await js(`pick(${JSON.stringify(seen.id)})`); await wait(600); check('a página mostra a foto e diz que os dados são de exemplo', await js('[...document.querySelectorAll("#cena img")].some(i=>i.src.includes("/foto/")&&i.naturalWidth>0) && $("ficha").textContent.includes("com dados de exemplo") && !$("ficha").textContent.includes("mudou depois")')); await shot('10-foto')
  appendFileSync(join(copy, seen.arquivos[0]), '\n'); check('foto mais velha que o código da tela é avisada', await until(`${state}.mudou`) && (await js(`pick(${JSON.stringify(seen.id)}),$("ficha").textContent`)).includes('mudou depois'))
  check('nenhuma foto vai para dentro do projeto', !run('git', ['-C', copy, 'status', '--short']).toString().match(/\.webp|fotos/))
  // ---------- do macro ao micro ----------
  const full = await js(`(async()=>{const bad=[],most='.linhas,.grupos,.mini,.vizinhas,#tambem,.base ul'
    for(const n of [...blocks,...blocks.flatMap(b=>b.itens.filter((i,k)=>i.tipo==='tela'||k%9===0))]){pick(n.id);for(const l of document.querySelectorAll(most)){const c=[...l.children].filter(x=>!x.matches('.maisum,h3')&&x.offsetParent).length;if(c>12)bad.push(n.nome+': '+c)}}
    return bad})()`); check('nenhum nível mostra mais de 12 itens de uma vez', !full.length, full.slice(0, 4).join(' || '))
  check('as telas de cada área seguem a ordem de uso', await js(`blocks.every(b=>{const t=screens(b).map(s=>turn.get(s.id)??1e4);return t.every((x,k)=>!k||x>=t[k-1])}) && (!M.jornadas.length||turn.size>0)`))
  const nest = await js(`(()=>{const s=blocks.flatMap(b=>b.itens).find(i=>i.tipo==='tela'&&[...uses.get(i.id)||[]].some(x=>node.get(x).tipo==='codigo')),p=s&&[...uses.get(s.id)].map(i=>node.get(i)).find(i=>i.tipo==='codigo');if(!s)return;pick(s.id);pick(p.id);const c=[...document.querySelectorAll('.crumbs button')].map(x=>x.textContent).join('/'),w=[...document.querySelectorAll('.inteira .mini b')].length;up();return [c===[M.nome,s.block.nome,s.nome].join('/'),w>0,sel===s.id,s.nome+' > '+p.nome]})()`)
  check('da tela se entra na peça e se volta para a mesma tela', !nest || nest.slice(0, 3).every(Boolean), nest?.[3])
  // ---------- o dia a dia: cada pedido e o que ele mudou, ouvido pelos comandos do próprio hooks.json ----------
  const hooks = JSON.parse(readFileSync(join(here, '..', 'hooks', 'hooks.json'))).hooks, hear = (dir, name, more) => run('sh', ['-c', hooks[name][0].hooks[0].command], { env: { ...env, CLAUDE_PLUGIN_ROOT: join(here, '..'), CLAUDE_PROJECT_DIR: dir }, input: JSON.stringify({ session_id: 'conversa-1', cwd: dir, hook_event_name: name, ...more }) }).toString()
  const lone = mkdtempSync(join(tmpdir(), 'sem-mapa-')), kept = () => run('ls', [join(out, 'dados')]).toString(), had = kept(); hear(lone, 'UserPromptSubmit', { prompt: 'oi' }); check('projeto sem mapa não é ouvido', kept() === had); rmSync(lone, { recursive: true })
  const target = seen.arquivos[0], gone = apps.flatMap(b => b.itens).find(i => i.tipo === 'codigo' && !i.bruto && i.id !== seen.id)?.arquivos[0]
  t0 = Date.now(); const spoke = hear(copy, 'UserPromptSubmit', { prompt: 'Muda a tela, a senha: abacaxi99 e a chave sk-ant-abcdefghijklmnopqrstuvwx12, DB_PASSWORD=Violeta@8 em postgresql://eu:Girassol77@db.x.co, a senha do banco é Hortensia#1' }); check('ouvir um pedido leva menos de 1 s e não diz nada ao Claude', Date.now() - t0 < 1000 && spoke === '', `${Date.now() - t0} ms`)
  await wait(50); appendFileSync(join(copy, target), '\n'); writeFileSync(join(copy, 'src', 'novidade.ts'), 'export const novidade = 1\n'); if (gone) rmSync(join(copy, gone))
  check('o pedido em andamento já aparece', await until('M.pedidos.length===1&&!M.pedidos[0].fim&&M.pedidos[0].itens.length>0')); hear(copy, 'Stop', { last_assistant_message: 'Pronto, **mudei** a tela. A senha é obrigatória.' }); await until('M.pedidos[0].fim')
  const first = await js('M.pedidos[0]'), page = await js('setMode("mudou"),$("palco").textContent')
  check('o pedido mostra o que mudou, o que nasceu e o que saiu', first.itens.includes('f:' + target) && first.novos.includes('f:src/novidade.ts') && (!gone || first.saiu.length === 1), JSON.stringify([first.itens.length, first.novos, first.saiu]))
  check('a tela traz o pedido e a resposta, sem senha nem chave', page.includes('Muda a tela') && page.includes('Pronto, mudei a tela. A senha é obrigatória.') && page.includes('Pedir para desfazer') && !/abacaxi|abcdefghijk|Violeta|Girassol|Hortensia/.test(page + await (await fetch(url + 'mapa.json')).text())); await wait(500); await shot('11-pedido')
  hear(copy, 'UserPromptSubmit', { prompt: '<task-notification>fim</task-notification>' }); hear(copy, 'Stop', {}); hear(copy, 'UserPromptSubmit', { prompt: 'Só uma pergunta' }); hear(copy, 'Stop', { last_assistant_message: 'Resposta.' })
  hear(copy, 'UserPromptSubmit', { prompt: 'Pedido interrompido' }); await wait(50); appendFileSync(join(copy, target), '\n'); hear(copy, 'UserPromptSubmit', { prompt: 'Outro pedido' }); hear(copy, 'Stop', {})
  check('pergunta e aviso automático não viram pedido, e o interrompido não se perde', await until('M.pedidos.map(p=>p.texto).join().startsWith("Pedido interrompido,Muda a tela")&&M.pedidos.length===2'), await js('M.pedidos.map(p=>p.texto).join(" | ")'))
  // O que já deu errado com pedidos: arquivo estragado, um dia inteiro de perguntas, Esc sem aviso, e um projeto dentro de outro.
  const box = run('sh', ['-c', 'dirname "$(ls -d */pedidos/*.json | head -1)"'], { cwd: join(out, 'dados') }).toString().trim(), inbox = join(out, 'dados', box), old = Date.now() / 1000 - 7200, slip = x => JSON.stringify({ texto: 'Pergunta', inicio: old, fim: old, resposta: '', mudou: [], novo: [], saiu: [], ...x })
  for (const [k, x] of ['{}', 'null', '[]', '{"inicio":', '{"inicio":1,"fim":2,"mudou":3}'].entries()) writeFileSync(join(inbox, `99990000000${k}-ruim${k}.json`), x)
  for (let k = 0; k < 65; k++) writeFileSync(join(inbox, `99980000000${String(k).padStart(2, 0)}-pergunta${k}.json`), slip({}))
  writeFileSync(join(inbox, '9999100000000-esc.json'), slip({ texto: 'Parado com Esc', fim: null })); mkdirSync(join(copy, 'vizinho', '.git'), { recursive: true }); hear(join(copy, 'vizinho'), 'UserPromptSubmit', { prompt: 'Outro projeto', session_id: 'vizinho' }); rmSync(join(copy, 'vizinho'), { recursive: true })
  hear(copy, 'UserPromptSubmit', { prompt: 'Mais uma', session_id: 'conversa-2' }); hear(copy, 'StopFailure', { session_id: 'conversa-2' }); const calm = (await (await fetch(url + 'mapa.json')).json()).pedidos.map(p => p.texto)
  check('arquivo estragado, muitas perguntas, Esc e projeto vizinho não atrapalham os pedidos', calm[0] === 'Pedido interrompido' && calm.length === 2, calm.join(' | '))
  // ---------- segurança ----------
  check('nada do que já existia é dado como aberto por engano', !apps.concat(model.blocos).flatMap(b => b.itens).some(i => i.alertas), [...new Set(model.blocos.flatMap(b => b.itens).filter(i => i.alertas).map(i => i.nome))].join())
  writeFileSync(join(copy, 'src', 'cofre.ts'), `const servico = 'sk-ant-${'a1b2c3d4'.repeat(4)}'\nexport const segredo = import.meta.env.VITE_OPENAI_API_KEY\n`)
  writeFileSync(join(copy, 'supabase', 'migrations', '99990102000000_portas.sql'), `create table public.porta_solta (id uuid primary key);
create table public.porta_pessoas (id uuid primary key, email text); alter table public.porta_pessoas enable row level security; create policy "le" on public.porta_pessoas for select using (true); create policy "muda" on public.porta_pessoas for update to authenticated using (true);
create table public.porta_certa (id uuid primary key, dono uuid); alter table public.porta_certa enable row level security; create policy "dono" on public.porta_certa for all to authenticated using (dono = auth.uid());
create table public.porta_laco (id uuid); do $$ declare t text; begin foreach t in array array['porta_laco'] loop execute 'alter table ' || quote_ident(t) || ' enable row level security'; end loop; end $$;
create table public.porta_robo (id uuid); alter table public.porta_robo enable row level security; CREATE POLICY "s" ON "public"."porta_robo" TO "service_role" USING (true); create policy "p" on public.porta_robo for all to postgres using (true); /* create policy "x" on public.porta_robo for all using (true); */
create table public.porta_trocada (id uuid, dono uuid); alter table public.porta_trocada enable row level security; create policy "a" on public.porta_trocada for all using (true); alter policy "a" on public.porta_trocada using ((select auth.uid()) = dono);
create table porta_interna.porta_cofre (id uuid); create table public.porta_x (id uuid); create table public.porta_y (id uuid); drop table public.porta_x, public.porta_y cascade;
insert into storage.buckets (id, name, public) values ('porta-fotos','porta-fotos',true); create policy "apaga" on storage.objects for delete using (bucket_id = 'porta-fotos');`)
  writeFileSync(join(copy, 'src', 'cofrinho.ts'), `// nunca crie VITE_OPENAI_API_KEY\nexport const nada = [import.meta.env.VITE_STRIPE_KEY, 'sk-ant-api03-xxxxxxxxxxxxxxxxxxxxxxxxxxxx', 'sk-loading-placeholder-card-wide']\n`); mkdirSync(join(copy, 'scripts'), { recursive: true }); writeFileSync(join(copy, 'scripts', 'semente.mjs'), `const k = 'sb_secret_${'a1b2c3d4'.repeat(3)}'\n`)
  await until('node.has("t:porta_solta")&&node.has("f:src/cofre.ts")'); const open = await js('(()=>{const a=i=>(node.get(i).alertas||[]).length;return ["t:porta_solta","t:porta_pessoas","t:porta_certa","f:src/cofre.ts","b:porta-fotos","f:scripts/semente.mjs","t:porta_laco","t:porta_robo","t:porta_trocada","t:porta_cofre","f:src/cofrinho.ts"].map(i=>node.has(i)?a(i):"?").concat(node.has("t:porta_x")||node.has("t:porta_y"))})()')
  check('o que está aberto vira alerta, e o que só parece aberto não', open.join() === '1,2,0,2,1,1,0,0,0,0,0,false', open.join())
  await js('setMode("alertas")'); await wait(400); await shot('12-alertas'); check('os alertas aparecem em português, com pedido pronto e sem o valor da chave', (await js('$("palco").textContent')).includes('Pedir correção') && !(await (await fetch(url + 'mapa.json')).text()).includes('a1b2c3d4')); const crooked = await tidy(); check('as telas novas ficam no lugar', !crooked, crooked)
  // ---------- o tour de um minuto e a página em inglês ----------
  const tour = await js(`(()=>{setMode('mapa');const n=beats().length,button=()=>[...$('abre').querySelectorAll('button')].find(b=>b.textContent==='Conhecer em 1 minuto'),out=[];if(n<2)return ['curto',!button()];button().click();for(let k=0;k<n;k++){out.push($('abre').textContent.includes((k+1)+' de '+n)&&$('abre').querySelector('p').textContent.length>15&&document.activeElement.textContent===(k<n-1?'Próximo':'Concluir'));if(k===1){dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}));dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}))}document.activeElement.click()}return [n,out.every(Boolean),!button()&&$('gaveta').textContent.includes('Conhecer em 1 minuto'),!document.querySelector('.fraco')]})()`)
  check('o tour conta o app em até 6 passos, pelo teclado, e depois fica em Bastidores', (tour[0] === 'curto' || tour[0] <= 6) && tour.slice(1).every(Boolean), tour.join())
  await js('visit(1)'); await wait(700); await shot('13-tour'); await js('visit(-1)')
  run('python3', [mapa, 'completar', copy], { env, input: '{"idioma":"en"}' }); const english = await until('document.documentElement.lang==="en"') && await js(`(()=>{setMode('alertas');const a=$('palco').textContent;setMode('mapa');return [a.includes('Protection is off')&&a.includes('An' + 'yone'),document.querySelector('[data-mode=mudou]').textContent.startsWith('What changed'),node.get('d:tabelas').nome==='Database',node.has('t:porta_solta')]})()`)
  check('em inglês, a página e o que o motor escreve mudam juntos', english && english.every(Boolean), String(english)); await wait(400); await shot('14-ingles'); run('python3', [mapa, 'completar', copy], { env, input: '{"idioma":"pt"}' })
  check('nenhum erro na página', !errors.length, errors.join(' | '))
  // ---------- as fotos que o plugin tira sozinho ----------
  // Não depende do projeto testado: SEM_FOTOS=1 pula, para quem roda vários projetos ao mesmo tempo.
  if (process.env.SEM_FOTOS) throw null
  // Um app pequeno que só mostra a tela certa quando recebe o que deveria; senão, foge para /erro e a foto não sai.
  const app = realpathSync(mkdtempSync(join(tmpdir(), 'mapa-app-'))), put = (f, x) => { mkdirSync(join(app, f, '..'), { recursive: true }); writeFileSync(join(app, f), x) }
  put('package.json', '{"name":"loja","devDependencies":{"vite":"6"}}'); put('.env', 'VITE_CHAVE=segredo-que-nao-pode')
  put('src/App.jsx', "import Inicio from './pages/Inicio'\nimport Pedidos from './pages/Pedidos'\nimport Pedido from './pages/Pedido'\nimport Conta from './pages/Conta'\nimport Ajuda from './pages/Ajuda'\nexport default () => <Routes><Route path=\"/\" element={<Inicio />} /><Route path=\"/pedidos\" element={<Pedidos />} /><Route path=\"/pedido/:id\" element={<Pedido />} /><Route path=\"/conta\" element={<Conta />} /><Route path=\"/ajuda\" element={<Ajuda />} /></Routes>")
  for (const n of ['Inicio', 'Pedidos', 'Pedido', 'Conta', 'Ajuda']) put(`src/pages/${n}.jsx`, `export default function ${n}() { return <h1>${n}</h1> }`)
  put('src/pages/Topo.jsx', 'export default function Topo() { return <h1>Topo</h1> }'); put('src/pages/Inicio.jsx', "import Topo from './Topo'\nexport default function Inicio() { return <main><Topo /></main> }") // uma tela sem endereço, dentro de outra
  put('supabase/migrations/1.sql', 'create table pedidos (id uuid, titulo text, pago_em timestamptz);')
  put('dist/index.html', '<!doctype html><body><script type="module" src="/app.js"></script>')
  put('dist/app.js', `const get = (u, h) => fetch(u, { headers: h }).then(r => r.json()), api = 'https://loja.supabase.co/rest/v1/pedidos?select=*', say = t => document.body.innerHTML = '<h1>' + t + '</h1>', p = location.pathname
if (p === '/') say('Bem-vindo à loja de exemplo')
else if (!localStorage.getItem('sb-loja-auth-token')) history.replaceState({}, '', '/erro'), say('Sem conta, sem nada para ver aqui')
else if (p === '/pedidos') { const r = await get(api), out = await get('https://example.com/dados.json'), me = await get('/api/eu'); if (me.nome !== 'Ana' || r.length !== 2 || r[0].titulo !== 'Caneca azul' || JSON.stringify(out) !== '{}') history.replaceState({}, '', '/erro'); say('Seus pedidos: ' + r.map(x => x.titulo)) }
else if (p.startsWith('/pedido/')) { const r = await get(api + '&id=eq.' + p.split('/')[2], { accept: 'application/vnd.pgrst.object+json' }); if (r.id !== p.split('/')[2]) history.replaceState({}, '', '/erro'); say('Detalhe do pedido: ' + r.titulo) }
else if (p === '/conta') history.replaceState({}, '', '/'), say('Bem-vindo à loja de exemplo')
else say('Olá, Ana. Nada mora neste endereço')`)
  const ask = (c, input) => run('python3', [mapa, c, app], { env, input }).toString(), files = () => run('sh', ['-c', 'find . -type f -exec stat -f "%N %m %z" {} + 2>/dev/null || find . -type f -printf "%p %T@ %s\\n"'], { cwd: app }).toString(), before = files()
  ask('notas', JSON.stringify({ areas: [{ nome: 'Loja', arquivos: ['src/pages'] }], exemplos: { '/api/eu': { nome: 'Ana' }, 't:pedidos': [{ titulo: 'Caneca azul' }, { titulo: 'Camiseta' }] } }))
  const t1 = Date.now(), took = ask('fotografar'); check('tira as fotos sozinho, com conta e dados de exemplo e sem internet', took.includes('Fotos novas: 3.') && existsSync(took.match(/todas: (.*)/)[1]), `${((Date.now() - t1) / 1000).toFixed(1)} s`)
  check('tela que foi parar em outra, ou que o site não tem, continua em desenho', took.includes('src/pages/Conta.jsx: leva para /') && took.includes('src/pages/Ajuda.jsx: mostra a página não encontrada'), took.trim().split('\n').at(-1))
  check('não repete o que já tentou', ask('fotografar').includes('Nada a fotografar')); check('fotografar não mexe em nada do projeto', files() === before)
  // O pedido muda uma tela, o site é montado de novo, e a foto se refaz sozinha porque o mapa está aberto.
  const shop = ask('abrir').split('\n')[0]; hear(app, 'UserPromptSubmit', { prompt: 'Deixa a lista de pedidos vermelha' }); await wait(50); put('src/pages/Pedidos.jsx', 'export default function Pedidos() { return <h1 className="vermelho">Pedidos</h1> }')
  await wait(50); put('dist/app.js', readFileSync(join(app, 'dist/app.js'), 'utf8') + "\nif (p === '/pedidos') document.body.style.background = 'red'"); put('dist/index.html', '<!doctype html><body><script type="module" src="/app.js"></script>')
  hear(app, 'Stop', { last_assistant_message: 'Feito.' }); let pair; for (let k = 0; k < 80 && !pair?.length; k++) { await wait(500); pair = (await (await fetch(shop + 'mapa.json')).json()).blocos.flatMap(b => b.itens).filter(i => i.foto?.antes) }
  check('depois do pedido, a tela que mudou ganha antes e depois', pair?.length === 1 && pair[0].id === 'f:src/pages/Pedidos.jsx' && !pair[0].foto.mudou, pair?.map(i => i.id).join())
  await cdp('Page.navigate', { url: shop }); await until(`location.href === '${shop}' && typeof M !== 'undefined' && !!M`); await js("setMode('mudou')"); await until("document.querySelectorAll('.par img').length === 2 && [...document.querySelectorAll('.par img')].every(i => i.complete)")
  check('o antes e depois mostra a foto inteira, até o pé', await js("[...document.querySelectorAll('.par .janela')].every(w => w.querySelector('img').getBoundingClientRect().bottom <= w.getBoundingClientRect().bottom + 1)")); await shot('15-antes-e-depois')
  // Um comentário não muda a tela, então o par continua de quem mudou. Dois pedidos seguidos: o segundo espera a vez da foto, não desiste.
  const shown = async () => (await (await fetch(shop + 'mapa.json')).json()).blocos.flatMap(b => b.itens), photo = (list, n) => list.find(i => i.id === `f:src/pages/${n}.jsx`)?.foto
  const paint = (n, at, color, who) => { hear(app, 'UserPromptSubmit', { prompt: 'Pinta ' + n, session_id: who }); put(`src/pages/${n}.jsx`, `export default function ${n}() { return <h1 className="${color}">${n}</h1> }`); put('dist/app.js', readFileSync(join(app, 'dist/app.js'), 'utf8') + (at ? `\nif (p === '${at}') document.body.style.background = '${color}'` : '\n')); put('dist/index.html', '<!doctype html><body><script type="module" src="/app.js"></script>') }
  paint('Pedidos', '', 'igual', 'comentario'); hear(app, 'Stop', { session_id: 'comentario' }); let all = [], now; for (let k = 0; k < 80 && (!now || now.mudou); k++) { await wait(500); now = photo(await shown(), 'Pedidos') }
  check('pedido que não muda a imagem não toma o antes e depois do outro', !now.mudou && now.antes?.nome === pair[0].foto.antes.nome && now.quando === pair[0].foto.quando)
  paint('Pedidos', '/pedidos', 'gold', 'a'); paint('Topo', '/', 'teal', 'b'); hear(app, 'Stop', { session_id: 'a' }); hear(app, 'Stop', { session_id: 'b' })
  for (let k = 0; k < 120 && !(photo(all, 'Inicio')?.antes && !photo(all, 'Inicio').mudou && photo(all, 'Pedidos').nome !== now.nome); k++) { await wait(500); all = await shown() }
  check('dois pedidos seguidos: as duas telas ganham foto nova, também a que só mostra a que mudou', !!photo(all, 'Inicio')?.antes && !photo(all, 'Inicio').mudou && photo(all, 'Pedidos').nome !== now.nome && !photo(all, 'Pedidos').mudou)
  run('pkill', ['-f', `_servir ${app}`]); rmSync(app, { recursive: true })
} catch (e) { if (e) check('o teste chegou ao fim', false, e.message) }
finally {
  session = undefined; await Promise.race([cdp('Browser.close').catch(() => {}), wait(2000)]); chrome.kill()
  run('pkill', ['-f', `_servir ${copy}`.replace(/[.()+]/g, '\\$&')]).toString()
  await wait(500); rmSync(join(out, 'perfil'), { recursive: true, force: true, maxRetries: 5 }); rmSync(join(out, 'copia'), { recursive: true, force: true })
  writeFileSync(join(out, 'resultado.json'), JSON.stringify(log, null, 1))
  const bad = log.filter(l => !l.ok).length; console.log(`${log.length - bad} de ${log.length} passaram`); process.exit(bad ? 1 : 0)
}
