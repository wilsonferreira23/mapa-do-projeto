"""Takes the pictures of the screens by itself. It opens the project's own built site in a hidden Chrome that reaches
nothing but Google Fonts: the files come from disk and every answer the app expects from its server is sample data made from the tables
the map already knows. Nothing is installed, no .env is read, nothing is written in the project."""
import asyncio, base64, datetime, fcntl, hashlib, json, mimetypes, os, re, shutil, subprocess, sys, tempfile, time, uuid
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

BROWSERS = ['/Applications/%s.app/Contents/MacOS/%s' % (n, n) for n in ('Google Chrome', 'Chromium', 'Microsoft Edge', 'Brave Browser')]
SITE = 'http://localhost:4173'
FONTS = ('fonts.googleapis.com', 'fonts.gstatic.com')
PUBLIC_ENV = re.compile(r'\b(?:VITE|EXPO_PUBLIC|REACT_APP|PUBLIC)_[A-Z0-9_]+')
LOST = '/nao-existe/mesmo/aqui'
AT_ONCE, PATIENCE = 5, 7
VISIBLE = .0004  # how much of a picture must change to be shown as a before and after
ME = '00000000-0000-4000-8000-000000000001'
# The made-up people and texts, in the language of the notes. lang is what the browser asks for, in order.
WORDS = {'pt': {'lang': 'pt-BR,pt,en-US,en', 'people': ('Ana Souza', 'Bruno Lima', 'Carla Dias', 'Diego Rocha'), 'email': 'ana@exemplo.com', 'phone': '(11) 90000-0000', 'city': 'São Paulo, SP', 'at': (-23.55, -46.63),
                'money': None, 'word': 'exemplo', 'kind': 'geral', 'text': 'Um texto de exemplo, só para mostrar como fica.'},
         'en': {'lang': 'en-US,en', 'people': ('Anna Smith', 'Brian Lee', 'Clara Davis', 'Daniel Reed'), 'email': 'anna@example.com', 'phone': '(212) 555-0100', 'city': 'New York, NY', 'at': (40.71, -74.01),
                'money': 'USD', 'word': 'example', 'kind': 'general', 'text': 'Sample text, just to show how it looks.'}}
MISSING = re.compile(r'não encontrad|not found|inválid|invalid|indisponível', re.I)
GONE = re.compile(r'(?<!\d)404(?!\d)|página não encontrada|page not found', re.I)
WAITING = re.compile(r'carregando|loading|aguarde|verificando', re.I)
BROKEN = re.compile(r'algo deu errado|something went wrong|erro inesperado|unexpected (application )?error|(erro|falha|não foi possível|failed to|error) (ao )?(carregar|load)', re.I)


# ---------- sample data ----------
def words(project): return WORDS['en' if project.notes().get('idioma') == 'en' else 'pt']


def value(column, n, table='', blank=None, w=WORDS['pt']):
    """What a column of this name usually holds. blank when the name says nothing: apps mostly expect empty columns."""
    c, day = column.lower(), datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5 * n + 1)
    has = lambda x: re.search(r'(^|_)(%s)(_|$)' % x, c)
    if c == 'id': return str(uuid.uuid5(uuid.NAMESPACE_URL, '%s/%d' % (table, n)))
    if has('user_id|owner_id|author_id|profile_id|created_by'): return ME if not n else str(uuid.uuid5(uuid.NAMESPACE_URL, 'pessoa/%d' % n))
    if c.endswith('_id'): return str(uuid.uuid5(uuid.NAMESPACE_URL, '%s/%d' % (c[:-3], n)))
    if has('deleted|blocked|banned|suspended|cancell?ed|archived|revoked|rejected|error|failed|locked|excluido|bloqueado'): return None if c.endswith(('_at', '_by', 'reason')) else False
    if has('expires?|expira|due|until|ends?|next'): return (day + datetime.timedelta(days=20)).isoformat()
    if re.search(r'_at$|_date$|^date|^data$|_em$|^data_|timestamp', c): return day.isoformat()
    if re.match(r'(is|has|can|allow)_', c) or has('active|ativo|enabled|completed|accepted|verified|published|visible|onboarded'): return True
    if has('lat|latitude'): return w['at'][0]
    if has('lng|lon|longitude'): return w['at'][1]
    if has('images|photos|fotos|imagens|image_urls|media_urls'): return ['https://exemplo.local/foto-%d.svg' % n]
    if has('url|image|photo|avatar|thumbnail|cover|logo|foto|imagem|picture|icon_url'): return 'https://exemplo.local/foto-%d.svg' % n
    if has('tags|ids|options|features|categories|list|steps|sections|answers'): return []
    if has('metadata|config|settings|payload|details|preferences|props'): return {}
    if w['money'] and has('currency|moeda'): return w['money']
    if has('price|amount|valor|preco|total|cents'): return 120 + 35 * n
    if has('count|quantity|qtd|points|score|age|duration|minutes|seconds|order|position|progress|level|streak|rating|number|days|views|likes|size'): return n + 3
    if has('email'): return w['email']
    if has('phone|telefone|whatsapp'): return w['phone']
    if has('role|papel'): return 'admin'
    if has('status|state') and not has('uf'): return 'active'
    if has('city|cidade|location|localizacao'): return w['city']
    if has('language|locale|idioma'): return w['lang'][:5]
    if has('slug'): return '%s-%d' % (w['word'], n + 1)
    if has('color|cor'): return '#8a94a6'
    if re.search(r'(display|full|user|first|sender|author|customer|client)_?name|^nome_', c) or c in ('name', 'nome') and re.search('user|profile|people|pessoa|member|customer|client', table): return w['people'][n % 4]
    if has('name|nome|title|titulo|label|subject|headline'): return '%s %d' % (w['word'].capitalize(), n + 1)
    if has('content|description|descricao|bio|body|message|text|texto|summary|resumo|note|excerpt|caption|comment'): return w['text']
    if has('type|kind|tipo'): return 'text' if 'messag' in c + table else w['kind']
    return blank


def split(select):
    """'a,b:c(x,y)' as ['a', 'b:c(x,y)']."""
    out, depth, word = [], 0, ''
    for x in select:
        depth += (x == '(') - (x == ')')
        if x == ',' and not depth: out.append(word); word = ''
        else: word += x
    return [w for w in out + [word] if w]


class Sample:
    """Answers what the app asks its server, in the shape Supabase uses; anything else gets an empty answer.
    The notes may say better: "exemplos": {"t:items": [{"title": "Bicicleta"}], "q:my_access": {"plano": "ativo"}, "/api/me": {"name": "Ana"}}."""
    def __init__(self, project):
        self.words, self.tables = words(project), {n: t['colunas'] for n, t in project.tables.items()}
        email, name = self.words['email'], self.words['people'][0]
        said = project.notes().get('exemplos') or {}
        self.given, self.told = ({k[2:]: v for k, v in said.items() if k[:2] == x} for x in ('t:', 'q:'))
        self.paths = {k: v for k, v in said.items() if k[:1] == '/'}
        self.single = set()  # what the code asks for as one row, so a list there would be an error
        for p, (f, _, _) in project.cache.items():
            if not f.get('tables'): continue
            for m in re.finditer(r"""\.from\(\s*["'`](\w+)["'`][^;]{0,900}?\.maybeSingle\(""", (project.root / p).read_text('utf-8', 'ignore')):
                ask = re.search(r"""\.select\(\s*["'`]([^"'`]*)""", m.group())
                if m.group().count('.from(') == 1: self.single.add((m.group(1).lower(), re.sub(r'\s', '', ask.group(1) if ask else '*')))
        self.user = {'id': ME, 'aud': 'authenticated', 'role': 'authenticated', 'email': email, 'email_confirmed_at': '2026-01-01T00:00:00Z', 'confirmed_at': '2026-01-01T00:00:00Z',
                     'created_at': '2026-01-01T00:00:00Z', 'app_metadata': {'provider': 'email', 'role': 'admin'}, 'user_metadata': {'name': name, 'full_name': name, 'display_name': name}, 'identities': [], 'factors': [{'id': ME, 'factor_type': 'totp', 'status': 'verified'}]}
        pack = lambda x: base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip('=')
        ends = int(time.time()) + 86400
        self.session = {'access_token': '.'.join((pack({'alg': 'HS256', 'typ': 'JWT'}), pack({'sub': ME, 'exp': ends, 'role': 'authenticated', 'aud': 'authenticated', 'email': email, 'aal': 'aal2', 'amr': [{'method': 'totp', 'timestamp': ends - 86400}]}), 'exemplo')),
                        'refresh_token': 'exemplo', 'token_type': 'bearer', 'expires_in': 86400, 'expires_at': ends, 'user': self.user}

    def row(self, table, n, select='*', deep=0, blank=None):
        rows = self.given.get(table) or []
        said = rows[n % len(rows)] if rows else {}
        known, out = self.tables.get(table, ()), {}
        for part in split(select):
            m = re.match(r'(?:([\w$]+):)?([\w$]+)([^(]*)(?:\((.*)\))?$', part, re.S)
            if part == '*': out.update({c: said.get(c, value(c, n, table, blank, self.words)) for c in dict.fromkeys(['id', *known, *said])})
            elif not m: continue
            elif m.group(4) is None: out[m.group(1) or m.group(2)] = said.get(m.group(2), value(m.group(2), n, table, blank, self.words))
            else:
                other, ask = m.group(2), m.group(4)
                one = any(x + '_id' in known for x in (other.rstrip('s'), re.sub('ies$', 'y', other), m.group(1) or '')) or '_id_fkey' in m.group(3) or not other.endswith('s')
                if other.endswith('_id'): other = next((t for t in self.tables if t.rstrip('s') == other[:-3]), other[:-3])  # joined by the column's name
                out[m.group(1) or m.group(2)] = [{'count': 3}] if ask == 'count' else self.row(other, n, ask or '*', deep + 1, blank) if one or deep > 2 else [self.row(other, k, ask or '*', deep + 1, blank) for k in range(2)]
        return out

    def rows(self, table, query, headers, blank=None):
        ask = re.sub(r'\s', '', next((v for k, v in query if k == 'select'), '*'))
        fixed, many = {}, len(self.given[table]) if table in self.given else 4
        for k, v in query:
            m = re.match(r'(eq|is|in)\.(.*)', v, re.S)
            if not m or '.' in k or k in ('select', 'order', 'limit', 'offset', 'or', 'and'): continue
            if m.group(1) == 'in': fixed[k] = [x.strip('"') for x in m.group(2).strip('()').split(',')]
            else: fixed[k] = [{'null': None, 'true': True, 'false': False}.get(m.group(2), m.group(2))]
            if k == 'id' and many: many = len(fixed[k])
        if (table, ask) in self.single: many = min(many, 1)
        out = [self.row(table, n, ask, 0, blank) for n in range(min([many] + [int(v) for k, v in query if k == 'limit' and v.isdigit()]))]
        for n, r in enumerate(out):
            for k, v in fixed.items():
                if k in r: r[k] = v[n % len(v)]
        return (out or [{}])[0] if 'pgrst.object' in headers.get('accept', '') else out

    def __call__(self, method, url, headers, soft=False):
        """(status, content type, extra headers, body). soft: a screen broke on an empty column, so put a word there."""
        u = urlsplit(url); path, query = unquote(u.path), parse_qsl(u.query, True)
        if re.search(r'\.(svg|png|jpe?g|webp|gif|avif)$|/storage/v1/|/render/image/', path): return 200, 'image/svg+xml', {}, picture(path)
        known = next((k for k in self.paths if path.endswith(k)), None)
        body, extra = self.paths.get(known, {}), {} if known else {'x-sem-exemplo': '1'}
        m = re.search(r'/rest/v1/(rpc/)?(\w+)', path)
        if m or '/auth/v1/' in path: extra = {}
        if m and m.group(1): body = self.told.get(m.group(2), True if re.search(r'(^|_)(is|has|can)_', m.group(2)) else [])
        elif m: body = self.rows(m.group(2), query, headers, self.words['word'] if soft else None) if method in ('GET', 'HEAD') else []; extra = {'content-range': '0-3/4'}
        elif path.endswith('/auth/v1/user'): body = self.user
        elif path.endswith('/auth/v1/token'): body = self.session
        return 200, 'application/json', extra, b'' if method == 'HEAD' else json.dumps(body).encode()


def picture(name):
    """A calm drawing in place of a photo that lives on someone's server."""
    hue = int(hashlib.md5(name.encode()).hexdigest(), 16) % 360
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" preserveAspectRatio="xMidYMid slice"><rect width="400" height="400" fill="hsl(%d 32%% 74%%)"/><circle cx="292" cy="112" r="44" fill="hsl(%d 60%% 90%%)"/>'
            '<path d="M0 330 130 190l92 96 62-58 116 112v60H0Z" fill="hsl(%d 34%% 46%%)"/></svg>' % (hue, hue, hue)).encode()


# ---------- the built site ----------
def site(project, screens, newest=0):
    """(folder with the built site, folder to delete afterwards, when it was built, the screens in it).
    newest: when the last change was made, if some piece outside the screens changed too."""
    why = 'este tipo de projeto ainda não abre sozinho'
    for base in sorted({project.root / os.path.dirname(p) for p in project.cache if p.split('/')[-1] in ('package.json', 'index.html') and p.count('/') < 3}):
        mine = [s for s in screens if (project.root / s).is_relative_to(base)]
        package = base / 'package.json'
        if not mine or not package.is_file(): continue
        wants = json.loads(package.read_text('utf-8'))
        wants = {**(wants.get('dependencies') or {}), **(wants.get('devDependencies') or {})}
        # shortcut: only projects that build to plain files; Next and the like need their own server, add it when one asks
        order = ['vite', 'build', '--outDir'] if 'vite' in wants and 'next' not in wants else ['expo', 'export', '-p', 'web', '--output-dir'] if 'expo' in wants else None
        ready = order and (base / 'node_modules' / '.bin' / order[0]).exists()
        for name in ('dist', 'build', 'out', 'web-build'):
            index = base / name / 'index.html'
            if index.is_file() and re.search(r'<script[^>]+src=["\'][^"\']+\.js', index.read_text('utf-8', 'ignore')):
                made = index.stat().st_mtime
                if not ready or max(newest, *((project.root / s).stat().st_mtime for s in mine)) <= made: return base / name, None, made, mine
        if ready: return (*build(project, base, order), mine)
        if order: why = 'as dependências do projeto não estão instaladas'
    raise ValueError(why)


def build(project, base, order):
    from mapa import SECRET, SKIP_DIRS
    work, began = Path(tempfile.mkdtemp(prefix='mapa-fotos-')), time.time()  # what changes from here on is not in the pictures
    try:
        copy = work / 'projeto'
        shutil.copytree(base, copy, symlinks=True, ignore=lambda d, names: [n for n in names if n in SKIP_DIRS or SECRET.search('/' + n) or n in ('ios', 'android', 'output', 'docs')])
        (copy / 'node_modules').mkdir()  # a folder of its own, so that tools keep their caches here and not in the project
        for x in (base / 'node_modules').iterdir(): (copy / 'node_modules' / x.name).symlink_to(x)
        names = {n for p, (f, _, _) in project.cache.items() if p.endswith(('.ts', '.tsx', '.js', '.jsx')) for n in PUBLIC_ENV.findall((project.root / p).read_text('utf-8', 'ignore'))}
        env = {**{k: v for k, v in os.environ.items() if k in ('PATH', 'HOME', 'LANG')}, 'TMPDIR': str(work), **{n: 'https://exemplo.supabase.co' if 'URL' in n else words(project)['word'] for n in names}, 'CI': '1', 'EXPO_NO_TELEMETRY': '1', 'EXPO_OFFLINE': '1'}
        ran = subprocess.run([str(copy / 'node_modules' / '.bin' / order[0]), *order[1:], 'mapa-site'], cwd=copy, env=env, capture_output=True, text=True, timeout=300)
        if not (copy / 'mapa-site' / 'index.html').is_file(): raise ValueError('o projeto não montou: ' + ((ran.stderr or ran.stdout).strip().splitlines() or ['sem explicação'])[-1][:200])
        return copy / 'mapa-site', work, began
    except BaseException: shutil.rmtree(work, True); raise


# ---------- the hidden browser ----------
class Browser:
    """Chrome spoken to through a pipe, so there is no port open and nothing to install."""
    async def open(self, folder, answer):
        app = next((b for b in [os.environ.get('MAPA_NAVEGADOR'), *BROWSERS, *map(shutil.which, ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge'))] if b and os.path.exists(b)), None)
        if not app: raise ValueError('não achei o Chrome neste computador')
        self.folder, self.answer, self.waiting, self.count, self.soft, lang = folder, answer, {}, 0, set(), answer.words['lang']
        # an app may live under a path of its own (/chat/assets/x.js on disk is assets/x.js)
        first = next((x for x in re.findall(r'<script[^>]+src=["\'](/[^"\']+)', (folder / 'index.html').read_text('utf-8', 'ignore')) if not (folder / x.lstrip('/')).is_file()), '')
        self.under = next((first[:k] for k in (m.start() for m in re.finditer('/', first)) if k and (folder / first[k + 1:]).is_file()), '')
        self.profile = tempfile.mkdtemp(prefix='mapa-chrome-')
        (r, theirs_w), (theirs_r, self.w) = os.pipe(), os.pipe()
        self.app = await asyncio.create_subprocess_exec(
            '/bin/sh', '-c', 'exec "$0" "$@" 3<&%d 4>&%d' % (theirs_r, theirs_w), app, '--headless=new', '--remote-debugging-pipe', '--user-data-dir=' + self.profile, '--no-first-run', '--no-default-browser-check', '--mute-audio',
            '--disable-extensions', '--disable-background-networking', '--disable-component-update', '--disable-sync', '--disable-web-security', '--hide-scrollbars', '--lang=' + lang[:5], '--accept-lang=' + lang,  # a Mac only listens to the second
            '--host-resolver-rules=MAP * ~NOTFOUND , ' + ' , '.join('EXCLUDE ' + f for f in FONTS), 'about:blank', pass_fds=(theirs_r, theirs_w), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(theirs_r); os.close(theirs_w)
        self.reader = asyncio.StreamReader(limit=1 << 27)
        await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(self.reader), os.fdopen(r, 'rb'))
        self.listening = asyncio.create_task(self.listen())

    async def listen(self):
        try:
            while True:
                m = json.loads((await self.reader.readuntil(b'\0'))[:-1])
                if 'id' in m:
                    f = self.waiting.pop(m['id'], None)
                    if f and not f.done(): f.set_result(m)
                elif m['method'] == 'Fetch.requestPaused': asyncio.create_task(self.serve(m['params'], m['sessionId']))
        except asyncio.IncompleteReadError:
            for f in self.waiting.values(): f.done() or f.set_exception(ValueError('o navegador fechou antes da hora'))

    async def ask(self, method, session=None, **params):
        self.count += 1
        f = self.waiting[self.count] = asyncio.get_running_loop().create_future()
        self.send({'id': self.count, 'method': method, 'params': params, **({'sessionId': session} if session else {})})
        m = await asyncio.wait_for(f, 40)
        if 'error' in m: raise ValueError(m['error']['message'])
        return m['result']

    def send(self, message):
        data = json.dumps(message).encode() + b'\0'
        while data: data = data[os.write(self.w, data):]

    async def serve(self, p, session):
        req, url = p['request'], urlsplit(p['request']['url'])
        try:
            if url.hostname in FONTS: return await self.ask('Fetch.continueRequest', session, requestId=p['requestId'])
            f, own = None, p['request']['url'].startswith(SITE)
            if own:
                f = (self.folder / unquote(url.path).removeprefix(self.under).lstrip('/')).resolve()
                if f.is_dir() and (f / 'index.html').is_file(): f = f / 'index.html'
                if not (f.is_file() and f.is_relative_to(self.folder.resolve())): f = None if p.get('resourceType') in ('Fetch', 'XHR') else self.folder / 'index.html'
            if f:
                status, kind, extra, body = 200, mimetypes.guess_type(f.name)[0] or 'application/octet-stream', {}, f.read_bytes()
                if f.suffix in ('.js', '.mjs'): kind = 'text/javascript'
            else: status, kind, extra, body = self.answer(req['method'], p['request']['url'], {k.lower(): v for k, v in req['headers'].items()}, session in self.soft)
            head = {'content-type': kind, 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*', 'access-control-expose-headers': '*', **extra}
            await self.ask('Fetch.fulfillRequest', session, requestId=p['requestId'], responseCode=status, responseHeaders=[{'name': k, 'value': v} for k, v in head.items()], body=base64.b64encode(body).decode())
        except ValueError: pass  # the page moved on and no longer wants it

    async def visit(self, path, mobile, session=None, native=False, soft=False, html=None, size=None):
        """(picture, address where it stopped, text on it) once the page stops changing."""
        context = (await self.ask('Target.createBrowserContext'))['browserContextId']
        target = (await self.ask('Target.createTarget', url='about:blank', browserContextId=context))['targetId']
        try:
            s = (await self.ask('Target.attachToTarget', targetId=target, flatten=True))['sessionId']
            if soft: self.soft.add(s)
            w, h = size or ((390, 844) if mobile else (1280, 930))
            await asyncio.gather(
                self.ask('Page.enable', s), self.ask('Fetch.enable', s, patterns=[{'urlPattern': '*'}]), self.ask('Network.setBypassServiceWorker', s, bypass=True),
                self.ask('Emulation.setDeviceMetricsOverride', s, width=w, height=h, deviceScaleFactor=1, mobile=mobile), self.ask('Emulation.setEmulatedMedia', s, features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}, {'name': 'prefers-color-scheme', 'value': 'light'}]),
                self.ask('Emulation.setLocaleOverride', s, locale=self.answer.words['lang'][:5]),  # dates and numbers
                self.ask('Page.addScriptToEvaluateOnNewDocument', s, source=INSIDE % (json.dumps(json.dumps(session) if session else None), json.dumps(native), json.dumps(soft))))
            if html is None: await self.ask('Page.navigate', s, url=SITE + path)
            else: await self.ask('Page.setDocumentContent', s, frameId=(await self.ask('Page.getFrameTree', s))['frameTree']['frame']['id'], html=html)
            look = lambda: self.ask('Runtime.evaluate', s, expression=LOOK, returnByValue=True)
            began, last, calm, state = time.time(), None, 0, ['', '', 0]
            while time.time() - began < PATIENCE:
                await asyncio.sleep(.3)
                try: state = (await look())['result'].get('value') or state
                except ValueError: continue
                calm = calm + 1 if state == last and not state[2] else 0; last = state
                if calm < 4: continue
                shot = await self.ask('Page.captureScreenshot', s, format='webp', quality=78)
                if (await look())['result'].get('value') == state: break  # it did not change while the picture was taken
                calm = 0
            else: shot = await self.ask('Page.captureScreenshot', s, format='webp', quality=78)
            return base64.b64decode(shot['data']), state[0], state[1], state[2]
        finally: await self.ask('Target.disposeBrowserContext', browserContextId=context)

    async def apart(self, a, b):
        """How much two pictures differ, from 0 to 1."""
        context = (await self.ask('Target.createBrowserContext'))['browserContextId']
        target = (await self.ask('Target.createTarget', url='about:blank', browserContextId=context))['targetId']
        try:
            s = (await self.ask('Target.attachToTarget', targetId=target, flatten=True))['sessionId']
            r = await self.ask('Runtime.evaluate', s, expression=APART % json.dumps([base64.b64encode(x).decode() for x in (a, b)]), awaitPromise=True, returnByValue=True)
            return r['result'].get('value', 1)
        finally: await self.ask('Target.disposeBrowserContext', browserContextId=context)

    async def close(self):
        try: await self.ask('Browser.close')
        except (ValueError, OSError, asyncio.TimeoutError): pass
        try: await asyncio.wait_for(self.app.wait(), 8)
        except asyncio.TimeoutError: self.app.kill(); await self.app.wait()
        self.listening.cancel(); os.close(self.w); shutil.rmtree(self.profile, True)


# Runs before the app: the sample person is already signed in, and nothing the app opens outside can hang it.
INSIDE = '''(() => { const session = %s, native = %s, soft = %s, get = Storage.prototype.getItem
Storage.prototype.getItem = function (k) { return /auth-token$/.test(k) ? session : get.call(this, k) }
// Second chance for a screen that broke on an answer nobody described: whatever it reads there is one more empty list.
const empty = () => new Proxy([], { get: (list, k) => k in list || typeof k === 'symbol' || /^(then|toJSON|error|message|code|\\$\\$typeof)$/.test(k) ? Reflect.get(list, k) : empty() })
const json = Response.prototype.json; if (soft) Response.prototype.json = function () { return this.headers.get('x-sem-exemplo') ? Promise.resolve(empty()) : json.call(this) }
window.WebSocket = class extends EventTarget { constructor(url) { super(); this.url = url; this.readyState = 0 } send() {} close() {} }
if (native) window.androidBridge = { postMessage() {} } // how Capacitor knows it is inside the phone app
addEventListener('error', e => window.caiu ||= String(e.message))
window.open = () => null; window.alert = window.confirm = window.print = () => true
Object.defineProperty(navigator, 'onLine', { get: () => true }) })()'''
APART = '''(async () => { const [a, b] = await Promise.all(%s.map(async x => { const i = new Image(); i.src = 'data:image/webp;base64,' + x; await i.decode()
const c = document.createElement('canvas'); c.width = i.width / 2; c.height = i.height / 2; const g = c.getContext('2d'); g.drawImage(i, 0, 0, c.width, c.height); return g.getImageData(0, 0, c.width, c.height).data }))
if (a.length !== b.length) return 1
let n = 0; for (let k = 0; k < a.length; k += 4) n += Math.abs(a[k] - b[k]) + Math.abs(a[k + 1] - b[k + 1]) + Math.abs(a[k + 2] - b[k + 2]) > 48; return n * 4 / a.length })()'''
LOOK = '''(() => { const shown = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.top < innerHeight && r.bottom > 0 }
return [location.pathname, document.body.innerText.trim().slice(0, 4000) || window.caiu && '!' + window.caiu.slice(0, 150) || '', [...document.images].filter(i => !i.complete && shown(i)).length + [...document.querySelectorAll('[class*=animate-spin],[class*=spinner i],[role=progressbar][class*=load i],[class*=skeleton i],[class*=animate-pulse]')].filter(shown).length] })()'''


async def shoot(project, wanted, folder, out):
    """{screen: picture file}, {screen: why there is none} and the screens that look different from their last picture."""
    sample, chrome, good, bad, said = Sample(project), Browser(), {}, {}, {}
    packed = any(p.split('/')[-1].startswith('capacitor.config.') for p in project.cache)
    await chrome.open(folder, sample)
    try:
        lost = {}  # what an address that does not exist shows to each visitor; deep, so that a /:name route does not take it

        async def stray(native, who, mobile):
            _, at, text, _ = await chrome.visit(chrome.under + LOST, mobile, who, native)
            if at.endswith(LOST): lost[native, bool(who), mobile] = text  # otherwise it just sends people to another screen
        await asyncio.gather(*(stray(n, w, m) for m in {w[2] for w in wanted} for w in (sample.session, None) for n in ({False, packed and m})))
        room = asyncio.Semaphore(AT_ONCE)

        async def one(screen, address, mobile):
            path = LOST if '*' in address else '/'.join(value('id', 0, 'rota') if x[:1] == ':' else x for x in address.split('/'))
            why = ''
            path = chrome.under + path
            async with room:
                ways = ([(True, sample.session, False), (True, None, False)] if packed and mobile else []) + [(False, sample.session, False), (False, None, False)]
                while ways:
                    native, who, soft = ways.pop(0)
                    try: shot, at, text, busy = await chrome.visit(path, mobile, who, native, soft)
                    except (ValueError, asyncio.TimeoutError) as e: why = why or str(e) or 'demorou demais'; continue
                    this = 'leva para %s' % at if at.rstrip('/') != path.rstrip('/') else 'abre vazia (%s)' % text[1:] if text[:1] == '!' else 'abre vazia' if len(text) < 20 else 'mostra erro' if BROKEN.search(text) else 'pede um registro que não existe' if ':' in address and len(text) < 200 and MISSING.search(text) else 'não termina de carregar' if busy or len(text) < 80 and WAITING.search(text) else 'mostra a página não encontrada' if '*' not in address and (text == lost.get((native, bool(who), mobile)) or len(text) < 200 and GONE.search(text)) else ''
                    why = why or this  # the first try is the one that says most
                    if this.startswith(('abre vazia', 'mostra erro')) and not soft: ways.insert(0, (native, who, True))
                    if not this:
                        good[screen] = out / (hashlib.md5(screen.encode()).hexdigest() + '.webp'); good[screen].write_bytes(shot)
                        return said.setdefault((text, mobile), {}).setdefault(path, []).append(screen)
            bad[screen] = why
        await asyncio.gather(*(one(*w) for w in wanted))
        for same in said.values():
            if len(same) > 1:  # different addresses, one same page: none of them is what it should be
                for s in sum(same.values(), []): bad[s] = 'mostra o mesmo que outra tela'; good.pop(s).unlink()
        if good:
            wide = {w[0] for w in wanted if not w[2]}
            cells = ''.join('<figure><img src="data:image/webp;base64,%s"><figcaption>%s</figcaption></figure>' % (base64.b64encode(p.read_bytes()).decode(), '/'.join(s.split('/')[-2:])) for s, p in sorted(good.items(), key=lambda x: (x[0] in wide, x[0])))
            rows = 1 + sum(392 if s in wide else 142 for s in good) // 1450
            sheet = await chrome.visit('', False, html='<style>html{background:#fff;color:#111}body{margin:12px;display:flex;flex-wrap:wrap;gap:14px;font:600 11px system-ui}figure{margin:0;width:min-content}img{height:274px;border:1px solid #ccc}figcaption{overflow:hidden;text-overflow:ellipsis}</style>' + cells, size=(1600, 24 + 314 * rows))
            (out / 'folha.webp').write_bytes(sheet[0])
        seen, kept = set(), project.photos()

        async def compare(s):
            last = project.notes_path.parent / 'fotos' / kept[s]['nome']
            if last.is_file() and (last.suffix != '.webp' or await chrome.apart(last.read_bytes(), good[s].read_bytes()) > VISIBLE): seen.add(s)
        await asyncio.gather(*(compare(s) for s in good if s in kept))
        return good, bad, seen
    finally: await chrome.close()


def pending(project, everything=False):
    """[(screen, address, is it a phone)] still without a picture, leaving out what already failed with this same code."""
    from mapa import digest
    model, tried = project.build(), {}
    try: tried = json.loads((project.notes_path.parent / 'estudio' / 'tentadas.json').read_text('utf-8'))
    except (OSError, ValueError): pass
    said, out = json.dumps(project.notes().get('exemplos')), []
    for b in model['blocos']:
        for i in b['itens']:
            screen, at, photo = i['arquivos'][0] if i['arquivos'] else '', None, i.get('foto')
            if i['tipo'] == 'tela': at = project.addresses.get(screen)
            if at and (everything or (not photo or photo['mudou']) and tried.get(screen) != digest(project.root / screen) + said):
                out.append((screen, min(at, key=lambda a: (a.count(':'), '*' in a, len(a))), b.get('aparelho') == 'celular'))
    return out


def take(project, *how, **what):
    """One at a time for each project: who comes while another works waits its turn, and the system frees it if that one dies."""
    out = project.notes_path.parent / 'estudio'
    out.mkdir(parents=True, exist_ok=True)
    with open(out / 'ocupado', 'w') as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)
        return shots(project, out, *how, **what)


def shots(project, out, everything=False, only=None, newest=0, when=None):
    """Photographs the screens that have no picture, or an old one. Returns what to tell Claude.
    only: just these screens, even if their picture looks up to date."""
    from mapa import digest, save_photos
    wanted = [w for w in pending(project, everything or only is not None) if only is None or w[0] in only]
    if not wanted: return 'Nada a fotografar.'
    folder, work, made, mine = site(project, [w[0] for w in wanted], newest)
    if newest > made: return 'O site montado é mais velho que a mudança.'
    try: good, bad, seen = asyncio.run(shoot(project, [w for w in wanted if w[0] in mine], folder, out))
    finally: work and shutil.rmtree(work, True)
    problems = save_photos(project, json.dumps({'exemplo': True, 'telas': {s: str(p) for s, p in good.items()}}), made, when, seen)
    for p in good.values(): p.unlink()
    try: tried = json.loads((out / 'tentadas.json').read_text('utf-8'))
    except (OSError, ValueError): tried = {}
    said = json.dumps(project.notes().get('exemplos'))
    (out / 'tentadas.json').write_text(json.dumps({**tried, **{s: digest(project.root / s) + said for s in bad}}), 'utf-8')
    lines = ['Fotos novas: %d. Telas com foto agora: %d.' % (len(good) - len(problems), len(project.photos()))]
    if good: lines.append('Confira a folha com todas: %s' % (out / 'folha.webp'))
    if bad: lines += ['Continuam em desenho:'] + ['%s: %s' % x for x in sorted(bad.items())]
    return '\n'.join(lines + problems)


def again(project, ask):
    """After a request, takes again only the pictures it may have changed, so the map can show the before and after."""
    try:
        os.nice(15)  # the person is working: this waits its turn
        model, changed = project.build(), set(ask['mudou'] + ask['novo'])
        kind = {i['id']: i for b in model['blocos'] for i in b['itens']}
        uses = {}
        for a, b in model['ligacoes']: uses.setdefault(a, []).append(b)
        near, parts = [], {x for x, i in kind.items() if i['tipo'] in ('codigo', 'tela')}  # a screen may be shown inside another
        for i in kind.values():
            if i['tipo'] != 'tela': continue
            if i['arquivos'][0] in changed: near.append((0, i['arquivos'][0])); continue
            for deep, group in enumerate((uses.get(i['id'], ()), [y for x in uses.get(i['id'], ()) if x in parts for y in uses.get(x, ())]), 1):
                if any(set(kind[x]['arquivos']) & changed for x in group if x in parts): near.append((deep, i['arquivos'][0])); break
        # shortcut: at most 8 screens, the closest to the change; a new style for the whole app needs "fotografar todas".
        only = [s for _, s in sorted(near)[:8]]
        if only: take(project, only=only, newest=max((project.root / p).stat().st_mtime for p in changed if (project.root / p).is_file()), when=ask['fim'])
    except (ValueError, OSError, subprocess.TimeoutExpired): pass  # no site to open: the drawings and the old pictures stay
