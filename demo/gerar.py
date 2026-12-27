"""Makes the demo page: runs the plugin on a made-up bakery app, asks two changes the way a person would, and copies the
open map, with the page around it, to demo/site, which any static host can serve. python3 demo/gerar.py [output folder]"""
import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
MAPA, OUT = HERE.parent / 'plugins' / 'mapa' / 'mapa.py', Path(sys.argv[1] if sys.argv[1:] else HERE / 'site').resolve()
work = Path(tempfile.mkdtemp()).resolve()
app, env = work / 'Pão da Vila', {**os.environ, 'MAPA_DADOS': str(work / 'dados'), 'PYTHONDONTWRITEBYTECODE': '1'}
env.pop('CLAUDE_PROJECT_DIR', None)
shutil.copytree(HERE / 'padaria', app)
os.utime(app / 'dist' / 'index.html')  # the site counts as built after the code


def mapa(*args, say=None): return subprocess.run([sys.executable, str(MAPA), args[0], str(app), *args[1:]], env=env, input=say, capture_output=True, text=True, check=True).stdout


def ask(prompt, answer, change):
    hear = lambda name, **more: mapa('_ouvir', say=json.dumps({'hook_event_name': name, 'session_id': 'demo', 'cwd': str(app), **more}))
    hear('UserPromptSubmit', prompt=prompt); time.sleep(.1); change(); os.utime(app / 'dist' / 'index.html'); hear('Stop', last_assistant_message=answer)


def swap(path, old, new):
    text = (app / path).read_text('utf-8')
    assert old in text, path
    (app / path).write_text(text.replace(old, new), 'utf-8')


model = lambda: json.loads(urlopen(url + 'mapa.json').read())
url = mapa('abrir').split('\n')[0]
server = subprocess.run(['pgrep', '-f', '_servir ' + str(app)], capture_output=True, text=True).stdout.split()
try:
    mapa('notas', say=(HERE / 'notas.json').read_text('utf-8'))
    print(mapa('fotografar'))
    ask('Cria cupons de desconto para a padaria dar aos clientes', 'Criei a tabela de cupons. Falta decidir quem pode ver e mudar cada um.', lambda: (
        (app / 'supabase/migrations/20260915000000_cupons.sql').write_text('create table public.cupons (id uuid primary key, codigo text, desconto int, valido_ate date);\n'),
        swap('src/pages/Sacola.jsx', "import { preco }", "import { supabase } from '../lib/supabase'\nimport { preco }"),
        swap('src/pages/Sacola.jsx', "navigate = useNavigate()\n", "navigate = useNavigate()\n  const usarCupom = codigo => supabase.from('cupons').select('*').eq('codigo', codigo)\n")))
    mapa('completar', say='{"nomes": {"t:cupons": "Cupons"}}')
    ask('O botão de comprar está apagado. Deixa ele amarelo e com o preço', 'O botão agora é amarelo, ocupa a largura toda e mostra o preço.', lambda: (
        swap('src/pages/Produto.jsx', '<button className="discreto" onClick={comprar}>Pôr na sacola</button>', '<BotaoPrincipal onClick={comprar}>Pôr na sacola por R$ 24</BotaoPrincipal>'),
        swap('dist/app.js', '<button class="soft">Pôr na sacola</button>', '<button class="go">Pôr na sacola por R$ 24</button>')))
    for _ in range(90):
        time.sleep(1)
        if any((i.get('foto') or {}).get('antes') for b in model()['blocos'] for i in b['itens']): break
    else: raise SystemExit('o antes e depois não apareceu')
    shown = {**model(), 'pasta': 'demo'}  # not where it was made
    shutil.rmtree(OUT, True); (OUT / 'mapa').mkdir(parents=True); shutil.copy(HERE / 'pagina.html', OUT / 'index.html')
    text = json.dumps(shown, ensure_ascii=False)
    assert str(work) not in text and str(Path.home()) not in text
    (OUT / 'mapa' / 'mapa.json').write_text(text, 'utf-8')
    files = {'': 'index.html', 'fonte.ttf': 'fonte.ttf', **{'foto/' + n: 'foto/' + n for n in re.findall(r'"nome": "(\w+\.webp)"', text)}, 'arquivo/' + quote(shown['icone'], ''): 'arquivo/' + shown['icone']}
    for path, name in files.items(): (OUT / 'mapa' / name).parent.mkdir(parents=True, exist_ok=True); (OUT / 'mapa' / name).write_bytes(urlopen(url + path).read())
finally:
    for pid in server: os.kill(int(pid), 15)
    shutil.rmtree(work, True)
print('%s, %d KB' % (OUT, sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file()) // 1000))
