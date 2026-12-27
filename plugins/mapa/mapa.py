#!/usr/bin/env python3
"""Mapa do projeto: reads a project folder and serves a zoomable map of it on localhost.

  mapa.py abrir DIR [en]  start (or reuse) the local page for DIR and print its URL ('en': in English while it has no notes)
  mapa.py esqueleto DIR   compact outline of DIR, for Claude to name the areas from
  mapa.py notas DIR [F]   save the names and sentences (JSON in the draft F, or on stdin), validated against DIR
  mapa.py completar DIR   add names and sentences to the ones already saved
  mapa.py fotos DIR       keep pictures of the screens (JSON on stdin: {"exemplo": true, "telas": {"screen file": "picture file"}}; null removes one)
  mapa.py fotografar DIR  take those pictures by itself, from the project's built site, with sample data and no network but Google Fonts ('todas' retakes)
  mapa.py onde DIR        where those notes are kept
  mapa.py json DIR        print the map itself

The structure (files, imports, tables, server functions, services) comes only from the code and is
rebuilt on every request, so it is never stale. The notes only add names and sentences on top.
Standard library only. Never writes inside the project; never reads secret files.
"""
import base64
import colorsys
import hashlib
import json
import math
import os
import re
import stat
import struct
import subprocess
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get('MAPA_DADOS') or Path.home() / '.mapa-do-projeto')
IDLE_SECONDS = 3600
HURRY = 1.5  # seconds the person may wait for the list of files when sending a request
QUIET_SECONDS = 900
PAGE = (HERE / 'web' / 'index.html').read_bytes()
VERSION = hashlib.sha256(Path(__file__).read_bytes() + PAGE + str(HOME).encode()).hexdigest()[:16]  # an open map keeps its own page; one kept in another place is another map
MAX_BYTES = 400_000

SKIP_DIRS = {'.git', 'node_modules', 'dist', 'build', '.next', 'venv', '.venv', '__pycache__', 'Pods', 'DerivedData',
             'target', 'vendor', '.gradle', 'coverage', '.turbo', '.cache', 'out'}
SECRET = re.compile(r'(^|/)(\.env[^/]*|[^/]*\.(pem|key|p8|p12|jks|keystore|mobileprovision)|id_(rsa|ed25519)[^/]*|'
                    r'[^/]*(secret|credential)s?\.(json|ya?ml|txt)|google-services\.json|GoogleService-Info\.plist)$', re.I)
CODE = re.compile(r'\.(tsx?|jsx?|mjs|cjs|vue|svelte|py|swift|kt|java|go|rb|php|rs|cs|dart|sql|prisma)$')
JS = re.compile(r'\.(tsx?|jsx?|mjs|cjs|vue|svelte)$')
ASSET = re.compile(r'\.(png|jpe?g|gif|svg|webp|avif|ico|icns|woff2?|ttf|otf|mp[34]|mov|webm|wav|pdf|zip|jar|lottie|apk|aab|ipa|xcf|psd)$', re.I)
TEST = re.compile(r'(^|/)(tests?|__tests__|e2e|cypress|playwright|spec|androidTest|\w+Tests)/|\.(test|spec)\.\w+$|'
                  r'(^|/)(test_[^/]+|[^/]+_test)\.\w+$|[a-z](Test|Tests|Spec)\.(kt|java|swift)$')
SERVER = re.compile(r'(^|/)(supabase/functions|netlify/functions|functions|server|backend|api|routers|controllers|endpoints)/|'
                    r'(^|/)app/.*/route\.[jt]s$|(^|/)(main|app|server|manage)\.py$')
SCREEN = re.compile(r'(^|/)(pages|screens|views|telas)/|(^|/)app/(.*/)?page\.[jt]sx?$|^(?!(.*/)?components?/).*(Screen|View|Page|Activity)\.(tsx|swift|kt|vue|svelte)$')
DATA = re.compile(r'(^|/)(migrations|migrate|alembic)/|\.(sql|prisma)$')
DELIVERY = re.compile(r'^(\.github|\.gitlab|\.circleci|fastlane|deploy|infra|terraform|k8s|scripts|ci)/|(^|/)(Dockerfile|Makefile|Procfile)|'
                      r'^(vercel|netlify|firebase|render|fly|wrangler)\.|docker-compose|\.gitlab-ci')

# (id, name, what it is for, package imported, host called, key read from the environment, literal call in code).
# A service is on the map only with one of these proofs of use; a name in a comment or a list is not one.
SERVICES = [(i, n, t, [re.compile(r'(?:%s)$' % x if k == 1 else x, re.I) if x else None for k, x in enumerate(proofs)]) for i, n, t, *proofs in (
    ('supabase', 'Supabase', 'Banco, login, arquivos e tempo real', r'^@?supabase|/@supabase/|:@supabase/', r'supabase\.(co|com|in)', r'SUPABASE_', None),
    ('firebase', 'Firebase', 'Serviços do Google para apps', r'^@?firebase(?!.*messaging)|google\.firebase(?!.*messaging)', r'firebaseio\.com|firestore\.googleapis\.com', None, None),
    ('fcm', 'Avisos no Android', 'O Firebase, do Google, entrega os avisos', r'firebase.*messaging', r'fcm\.googleapis\.com', r'^FCM_', None),
    ('apns', 'Avisos no iPhone', 'A Apple entrega os avisos', None, r'push\.apple\.com', r'^APNS_', r'["\']apns-topic["\']'),
    ('livekit', 'LiveKit', 'Chamadas de voz e vídeo', r'^@?(npm:|io\.)?livekit|/livekit', r'livekit\.cloud', r'LIVEKIT_', None),
    ('twilio', 'Twilio', 'Telefone e SMS', r'^(npm:)?twilio', r'twilio\.com', r'TWILIO_', None),
    ('whatsapp', 'WhatsApp', 'Mensagens pelo WhatsApp', r'^(@.*/)?(whatsapp|baileys)', r'graph\.facebook\.com', r'WHATSAPP_|EVOLUTION_|UAZAPI_', None),
    ('google', 'Entrar com Google', 'Login com a conta Google', r'google-?sign-?in|googleid|GoogleAuth', r'accounts\.google\.com', None, r'provider:\s*["\']google|signInWithGoogle|GoogleAuthProvider'),
    ('apple', 'Entrar com Apple', 'Login com a conta Apple', r'apple-?(authentication|sign-?in)|sign-?in-?with-?apple', r'appleid\.apple\.com', None, r'provider:\s*["\']apple|ASAuthorizationAppleIDProvider|AppleSignIn\b'),
    ('openai', 'OpenAI', 'Inteligência artificial', r'^(npm:)?openai|[/_]openai', r'api\.openai\.com', r'OPENAI_', None),
    ('anthropic', 'Claude', 'Inteligência artificial', r'anthropic', r'api\.anthropic\.com', r'ANTHROPIC_', None),
    ('gemini', 'Gemini', 'Inteligência artificial', r'@google/gen|google\.(generativeai|genai)', r'generativelanguage\.googleapis\.com', r'GEMINI_', None),
    ('openrouter', 'OpenRouter', 'Dá acesso a várias inteligências artificiais', r'openrouter', r'openrouter\.ai', r'OPENROUTER_', None),
    ('replicate', 'Replicate', 'Gera imagens com inteligência artificial', r'^(npm:)?replicate', r'api\.replicate\.com', r'REPLICATE_', None),
    ('tavily', 'Tavily', 'Pesquisa na internet', r'tavily', r'api\.tavily\.com', r'TAVILY_', None),
    ('lovable', 'Lovable AI', 'Inteligência artificial', None, r'gateway\.lovable\.dev', r'LOVABLE_', None),
    ('stripe', 'Stripe', 'Pagamentos', r'^@?stripe|[:/]stripe@', r'api\.stripe\.com|js\.stripe\.com', r'STRIPE_', None),
    ('mercadopago', 'Mercado Pago', 'Pagamentos', r'mercadopago', r'mercadopago\.com|mercadolibre\.com', r'MERCADO_?PAGO_', None),
    ('asaas', 'Asaas', 'Cobranças', r'asaas', r'asaas\.com', r'ASAAS_', None),
    ('resend', 'Resend', 'Envio de e-mail', r'^(npm:)?resend|/resend@', r'api\.resend\.com', r'RESEND_', None),
    ('sendgrid', 'SendGrid', 'Envio de e-mail', r'sendgrid', r'sendgrid\.com', r'SENDGRID_', None),
    ('smtp', 'Servidor de e-mail', 'Envio de e-mail', r'^smtplib|^nodemailer', None, r'^SMTP_', None),
    ('webpush', 'Avisos no navegador', 'Entrega avisos fora do app', r'^web-push|^pywebpush|[:/]web-push', None, r'VAPID_', None),
    ('photon', 'Photon', 'Encontra endereços', None, r'photon\.komoot\.io', None, None),
    ('maps', 'OpenStreetMap', 'Endereços e mapas', None, r'openstreetmap\.\w+|overpass-api\.de', None, None),
    ('gmaps', 'Google Maps', 'Endereços e mapas', r'@?googlemaps|gms\.maps', r'maps\.googleapis\.com|maps\.google\.com', r'GOOGLE_MAPS_', None),
    ('mapbox', 'Mapbox', 'Endereços e mapas', r'mapbox', r'mapbox\.com', r'MAPBOX_', None),
    ('sentry', 'Sentry', 'Registro de erros', r'^@?sentry', r'ingest\..*sentry\.io', r'SENTRY_', None),
    ('posthog', 'PostHog', 'Medição de uso', r'posthog', r'posthog\.com', r'POSTHOG_', None),
    ('ga', 'Google Analytics', 'Medição de uso', None, r'googletagmanager\.com|google-analytics\.com', None, None),
    ('aws', 'AWS', 'Nuvem da Amazon', r'^@aws-sdk|^aws-sdk|^boto', r'amazonaws\.com', r'^AWS_', None),
    ('redis', 'Redis', 'Memória rápida e filas', r'^(io)?redis|upstash/redis', r'upstash\.io', r'REDIS_', None),
    ('mongo', 'MongoDB', 'Banco de dados', r'^mongo|^pymongo|^motor\b', r'mongodb\.net', r'MONGO', None),
    ('n8n', 'n8n', 'Automações', r'^n8n', r'n8n\.[\w.]+', r'N8N_', None),
)]
# Everything a file imports, in any language; every host it names; every key it asks the environment for.
IMPORTED = re.compile(r'''(?:\bfrom|\bimport|\brequire)[ \t]*\(?[ \t]*["']([^"'\n]+)["']|^[ \t]*(?:from|import|use|using)[ \t]+([\w.@/:-]+)''', re.M)
HOST = re.compile(r'''(?:://|["'`])([\w${}.-]+\.[a-z]{2,})(?=[/"'`:?])''')
# An address that is plainly an API; the ones not in the list above appear under their own name.
API = re.compile(r'''https?://((?:api\.[\w-]+(?:\.[\w-]+)+)|(?:[\w-]+(?:\.[\w-]+)+)(?=/(?:api|v\d)\b))''')
ENV = re.compile(r'''(?:\benv|environ|getenv|BuildConfig)(?:\.get)?\W{1,3}([A-Z][A-Z0-9_]{3,})''')
COMMENT_LINE = re.compile(r'^[ \t]*(?://|#|\*|/\*|<!--).*$', re.M)
HOSTING = (('vercel.json', 'vercel', 'Vercel', 'Publica a versão web'), ('netlify.toml', 'netlify', 'Netlify', 'Publica a versão web'),
           ('fly.toml', 'fly', 'Fly.io', 'Hospeda o servidor'), ('render.yaml', 'render', 'Render', 'Hospeda o servidor'),
           ('wrangler.toml', 'cloudflare', 'Cloudflare', 'Hospeda o servidor'), ('firebase.json', 'firebase', 'Firebase', 'Publica e hospeda'))
FOLDER_NAMES = {'pages': 'Telas', 'screens': 'Telas', 'views': 'Telas', 'app': 'App', 'components': 'Peças visuais', 'hooks': 'Comportamentos',
                'services': 'Acesso aos dados', 'lib': 'Ferramentas internas', 'utils': 'Ferramentas internas', 'store': 'Estado do app',
                'stores': 'Estado do app', 'context': 'Estado do app', 'contexts': 'Estado do app', 'config': 'Configuração',
                'routes': 'Rotas', 'types': 'Tipos', 'backend': 'Servidor', 'server': 'Servidor', 'api': 'Servidor', 'styles': 'Estilos', 'integrations': 'Integrações', 'constants': 'Constantes'}
# What the map says by itself, for notes in English; the key is the sentence as this file writes it, so they change together.
EN = {
    'Banco, login, arquivos e tempo real': 'Database, sign-in, files and live updates', 'Serviços do Google para apps': 'Google services for apps',
    'Avisos no Android': 'Android notifications', 'O Firebase, do Google, entrega os avisos': 'Firebase, from Google, delivers the notifications',
    'Avisos no iPhone': 'iPhone notifications', 'A Apple entrega os avisos': 'Apple delivers the notifications',
    'Chamadas de voz e vídeo': 'Voice and video calls', 'Telefone e SMS': 'Phone and SMS', 'Mensagens pelo WhatsApp': 'WhatsApp messages',
    'Entrar com Google': 'Sign in with Google', 'Login com a conta Google': 'Sign-in with a Google account', 'Entrar com Apple': 'Sign in with Apple', 'Login com a conta Apple': 'Sign-in with an Apple account',
    'Inteligência artificial': 'Artificial intelligence', 'Dá acesso a várias inteligências artificiais': 'Gives access to several AI models', 'Gera imagens com inteligência artificial': 'Makes images with artificial intelligence',
    'Pesquisa na internet': 'Web search', 'Pagamentos': 'Payments', 'Cobranças': 'Billing', 'Envio de e-mail': 'Sends email', 'Servidor de e-mail': 'Email server',
    'Avisos no navegador': 'Browser notifications', 'Entrega avisos fora do app': 'Delivers notifications outside the app', 'Encontra endereços': 'Finds addresses', 'Endereços e mapas': 'Addresses and maps',
    'Registro de erros': 'Error log', 'Medição de uso': 'Usage analytics', 'Nuvem da Amazon': 'Amazon cloud', 'Memória rápida e filas': 'Fast memory and queues', 'Banco de dados': 'Database', 'Automações': 'Automations',
    'Publica a versão web': 'Publishes the web version', 'Hospeda o servidor': 'Hosts the server', 'Publica e hospeda': 'Publishes and hosts',
    'Serviço chamado pela internet, em ': 'Service called over the internet, at ', 'Está no código, mas nenhuma tela nem o servidor usa': 'It is in the code, but no screen or server uses it',
    'Telas': 'Screens', 'Peças visuais': 'Visual pieces', 'Comportamentos': 'Behaviors', 'Acesso aos dados': 'Data access', 'Ferramentas internas': 'Internal tools', 'Estado do app': 'App state', 'Configuração': 'Configuration',
    'Rotas': 'Routes', 'Tipos': 'Types', 'Servidor': 'Server', 'Estilos': 'Styles', 'Integrações': 'Integrations', 'Constantes': 'Constants', 'Entrada': 'Entry point', 'Outras partes': 'Other parts',
    'Base compartilhada': 'Shared base', 'Peças usadas por mais de uma área': 'Pieces used by more than one area',
    'No navegador': 'In the browser', 'App para celulares Android': 'App for Android phones', 'App para iPhone': 'App for iPhone',
    'Funções no servidor': 'Server functions', 'Regras que rodam fora do aparelho': 'Rules that run outside the device', 'Regras dentro do banco': 'Rules inside the database', 'Contas e checagens que o próprio banco faz': 'Calculations and checks the database does by itself',
    'Tarefas agendadas': 'Scheduled tasks', 'Rodam sozinhas, sem ninguém abrir o app': 'They run by themselves, without anyone opening the app',
    'Não encontrei tela nem servidor usando': 'I found no screen or server using it', 'O que o sistema guarda': 'What the system stores', 'Fotos e arquivos': 'Photos and files', 'O que as pessoas enviam': 'What people upload',
    'Mudanças do banco': 'Database changes', 'Histórico de como o banco foi montado': 'History of how the database was built', 'Testes': 'Tests', 'Conferem se o sistema funciona': 'They check that the system works',
    'Projetos de apoio': 'Side projects', 'Vídeos e ferramentas guardados junto, fora do app': 'Videos and tools kept alongside, outside the app', 'Publicação e automação': 'Publishing and automation', 'Constrói, confere e publica o app': 'Builds, checks and publishes the app',
    'Documentação': 'Documentation', 'Imagens e mídia': 'Images and media',
    'Tem uma chave secreta escrita no código. Quem tiver acesso ao código consegue usar.': 'There is a secret key written in the code. Anyone with access to the code can use it.',
    'Uma chave secreta vai junto com o app. Qualquer pessoa que abrir o app consegue copiar.': 'A secret key ships with the app. Anyone who opens the app can copy it.',
    'A proteção desta tabela está desligada. Quem tiver o endereço do banco, que vai junto com o app, lê e muda tudo.': 'Protection is off for this table. Anyone with the database address, which ships with the app, can read and change everything.',
    'Qualquer pessoa, mesmo sem conta, pode %s.': 'Anyone, even without an account, can %s this.', 'Qualquer pessoa com conta pode %s o que é dos outros.': 'Anyone with an account can %s what belongs to others.', 'mudar': 'change', 'apagar': 'delete', ' e ': ' and ',
    'Qualquer pessoa, mesmo sem conta, consegue ler, e aqui há dados pessoais.': 'Anyone, even without an account, can read this, and it holds personal data.',
    'A cada %s segundos': 'Every %s seconds', 'A cada minuto': 'Every minute', 'A cada %s minutos': 'Every %s minutes', 'De hora em hora': 'Every hour', 'A cada %s horas': 'Every %s hours', 'às %02d:%02d (horário UTC)': 'at %02d:%02d (UTC)',
    'Todo dia ': 'Every day ', 'Todo dia %s do mês, %s': 'On day %s of every month, %s', 'Horário: ': 'Schedule: ',
    'Domingo': 'Every Sunday', 'Segunda': 'Every Monday', 'Terça': 'Every Tuesday', 'Quarta': 'Every Wednesday', 'Quinta': 'Every Thursday', 'Sexta': 'Every Friday', 'Sábado': 'Every Saturday'}

SYMBOLS = {
    'js': re.compile(r'^(?:export\s+(?:default\s+)?)(?:async\s+)?(?:function\*?|class|const|let)\s+([A-Za-z_$][\w$]*)', re.M),
    'py': re.compile(r'^(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)', re.M),
    'any': re.compile(r'^[ \t]*(?:(?:public|private|internal|open|final|override|suspend|static|data|sealed|abstract|export|pub)\s+)*'
                      r'(?:func|fun|class|struct|enum|protocol|interface|object|fn|type)\s+([A-Za-z_]\w*)', re.M)}
IMPORT_JS = re.compile(r'''(?:\bfrom|\bimport|\brequire)\s*\(?\s*["']([^"'\n]+)["']''')
IMPORT_PY = re.compile(r'^[ \t]*(?:from\s+([.\w]+)\s+import\s+([\w, *()]+)|import\s+([\w., ]+))', re.M)
NAME = r'(?:"?\w+"?\.)?"?(\w+)"?'
SQL = [(k, re.compile(x, re.I | re.S)) for k, x in (
    ('tabela', r'create\s+table\s+(?:if\s+not\s+exists\s+)?' + NAME + r'\s*\((.*?)\)\s*(?:;|with\s*\(|partition\s+by|tablespace|$)'),
    ('colunas', r'alter\s+table\s+(?:only\s+)?(?:if\s+exists\s+)?' + NAME + r'\s+(add\s+column[^;]*);'),
    ('renomeia', r'alter\s+table\s+(?:only\s+)?(?:if\s+exists\s+)?' + NAME + r'\s+rename\s+to\s+"?(\w+)"?'),
    ('tabela-interna', r'create\s+table\s+(?:if\s+not\s+exists\s+)?"?(?!public\b|api\b)\w+"?\."?(\w+)"?'),  # only these two are open to the internet by default
    ('sem-tabela', r'drop\s+table\s+(?:if\s+exists\s+)?([\w".,\s]+?)(?:\s+(?:cascade|restrict))?\s*(?:;|$)'),
    ('protege', r'alter\s+table\s+(?:only\s+)?(?:if\s+exists\s+)?' + NAME + r'\s+(enable|disable)\s+row\s+level\s+security'),
    ('regra', r'create\s+policy\s+("[^"]+"|\w+)\s+on\s+' + NAME + r'([^;]*);'),
    ('muda-regra', r'alter\s+policy\s+("[^"]+"|\w+)\s+on\s+' + NAME + r'([^;]*);'),
    ('sem-regra', r'drop\s+policy\s+(?:if\s+exists\s+)?("[^"]+"|\w+)\s+on\s+' + NAME),
    ('gatilho', r'create\s+(?:or\s+replace\s+)?(?:constraint\s+)?trigger\s+"?(\w+)"?\s+(before|after|instead\s+of)\s+(.{1,200}?)\s+on\s+' + NAME + r'.{0,400}?execute\s+(?:function|procedure)\s+' + NAME),
    ('sem-gatilho', r'drop\s+trigger\s+(?:if\s+exists\s+)?"?(\w+)"?\s+on\s+' + NAME),
    ('sem-funcao', r'drop\s+function\s+(?:if\s+exists\s+)?' + NAME),
    ('agenda', r"cron\.schedule\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,(.{0,900}?)\)\s*(?:;|\$)"),
    ('concede', r'\b(grant|revoke)\s+([\w\s,()]+?)\s+on\s+(?!function|schema|sequence|all\s+(?:functions|sequences|routines)|type|database)(?:table\s+)?([^;$]{1,1500}?)\s+(?:to|from)\s+([\w\s,"]+)'),
    ('muda-pasta', r'update\s+storage\.buckets\s+set\s+([^;]*?)\bwhere\b([^;]*);'),
    ('sem-agenda', r"cron\.unschedule\([^;]*?'([^']+)'"),
    ('limpa', r'limpa_regras\((\w+)\)'), ('incerto', r'acesso_incerto\(([\w,]*)\)'),
    ('pasta', r"insert\s+into\s+storage\.buckets\s*\(([^)]*)\)\s*(?:values\s*)?([^;]*)"))]
FUNCTION = re.compile(r'create\s+(?:or\s+replace\s+)?function\s+' + NAME + r'\s*\(', re.I)
NOT_COLUMN = {'constraint', 'primary', 'foreign', 'unique', 'check', 'exclude', 'like'}
RPC = re.compile(r'''\.rpc\(\s*["'`](\w+)''')
BUCKET = re.compile(r'''storage\s*\.from\(\s*["'`]([\w-]+)''')
# A table read; storage buckets and class methods such as Buffer.from() are captured to be skipped.
FROM_CALL = re.compile(r'''(storage\s*|\b[A-Z]\w*)?\.from\(\s*["'](\w+)["']''')
SQL_USE = re.compile(r'\b(?:from|join|into|update)\s+(?:public\.)?"?([a-z_]\w+)"?', re.I)
CALL_FUNCTION = re.compile(r'''functions\.invoke[^("'\n]*\(\s*["'`]([\w-]+)|/functions/v1/([\w-]+)''')
CALL_API = re.compile(r'''["'`]/?api/([\w/-]+)''')


def list_files(root, hurry=None):
    """Project files git would keep (tracked or new, never ignored); a plain walk outside git.
    hurry: give up after this many seconds, because someone is waiting."""
    began = time.time()
    try:
        out = subprocess.run(['git', '-C', str(root), 'ls-files', '-coz', '--exclude-standard'], capture_output=True, timeout=hurry or 20)
        if out.returncode == 0:
            names = {n for n in out.stdout.decode('utf-8', 'replace').split('\0') if n}
            return sorted(n for n in names if not SKIP_DIRS & set(n.split('/')[:-1]))
    except (OSError, subprocess.TimeoutExpired):
        pass
    names = []
    for base, dirs, files in os.walk(root):
        if hurry and time.time() - began > hurry: raise TimeoutError
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith('.')]
        names += [os.path.relpath(os.path.join(base, f), root) for f in files if not f.startswith('.')]
    return sorted(names)


# What a screen shows, by the names of the components it declares. Order matters: the first match wins.
UI = [(k, re.compile(rx, re.I)) for k, rx in (
    ('nav', r'(bottomnav|navbar|tabbar|navigationbar|bottombar|bottomnavigation|bottomappbar|sidebar)$|^(nav|aside)$'),
    ('topo', r'(?<!card)(?<!table)(?<!dialog)(?<!sheet)(?<!section)(?<!list)(?<!form)(header|topbar|toolbar|appbar)$'), ('abas', r'(tabs|tabview|tabrow|tabslist)$'),
    ('marcar', r'(checkbox|switch|radio|radiobutton|radiogroupitem)$|^toggle$'), ('rotulo', r'label$'),
    ('botao', r'(button|pressable|cta)$|^touchable'), ('campo', r'(input|field|textarea|select|picker|searchbar|search|otp)$'),
    ('video', r'(video|player|camera|cameraview|camerapreview)$'), ('mapa', r'(map|mapview)$'), ('grafico', r'(chart|graph|sparkline|gauge)$'),
    ('imagem', r'^img$|(image|photo|avatar|gallery|logo)$'), ('lista', r'(list|grid|feed|table|foreach)$|^items(indexed)?$'),
    ('cartao', r'(card|tile)$'), ('titulo', r'^h[1-3]$|title$'), ('texto', r'^(p|text)$|description$'))]
ICONS = re.compile(r'import\s*\{([^}]*)\}\s*from\s*["\'][^"\']*(?:lucide|icon)[^"\']*["\']', re.I)
# Closed until the person asks for it, so not part of the screen at rest.
CLOSED = re.compile(r'(Dialog|Sheet|Popover|Tooltip|Menu|Drawer|Select|HoverCard)Content$|.(Dialog|Modal|Sheet|Drawer|Popup|Overlay|Lightbox|Snackbar|Tutorial|Tour|Animation)$|'
                    r'^(Modal|Popup|Toaster|Tooltip|Helmet|DropdownMenu|sheet|alert|fullScreenCover|popover|confirmationDialog)$')
# Conditions that are false when the screen opens, words that only show while waiting or after a failure.
WAITING = re.compile(r'(?<!!)\b\w*(load|carreg|error|erro\b|empty|vazi|pending|submitting|fetching|\bsent\b|success|submitted|copied|editing|expanded)|length\s*===?\s*0|!\s*[\w.?]+\.length|^\s*(show|open|isOpen)\w*\s*$', re.I)
HOLLOW = re.compile(r'Skeleton|Spinner|Loader|Empty|Nenhum|Vazi|inválid|expirad|não encontrad|not found', re.I)
PASSING = re.compile(r'(Carregando|Loading|Aguarde|Tentar (de novo|novamente|carregar)|Try again|Retry|Nenhum|Nada encontrad|Sem resultado|No results|Not found)', re.I)
QUOTED = r'"(?:\\.|[^"\\\n])*"|' r"'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"
BRACKET = re.compile(QUOTED + r'|/\*.*?\*/|(?<!:)//[^\n]*|[][(){}]', re.S)
TAG_END = re.compile(QUOTED.replace(r'\n', '') + r'|/\*.*?\*/|[][(){}>]', re.S)
CONDITION = re.compile(QUOTED + r'|[([{]|\?\.|\?\?|&&|\|\||\?|<(?=[A-Za-z>])', re.S)
PIECE = re.compile(QUOTED + '|.', re.S)
MARKUP = re.compile(r'(?<![\w)\]])<([A-Za-z][\w.]*)(?=[\s>/])|\{')
TAG = re.compile(r'</?(?:[A-Za-z][\w.]*)?(?=[\s>/])|\{')
CALL = re.compile(r'(?<![\w.])(_?[A-Z]\w*|items(?:Indexed)?)\s*(?=[({])|\.(sheet|alert|fullScreenCover|popover|confirmationDialog|navigationTitle)\s*(?=[({])|^[ \t]*([a-z]\w*)(?:\(\))?[ \t]*$', re.M)
SAID = r'''(?:"((?:\\.|[^"\\])*)"|'((?:\\.|[^'\\])*)')'''
# Shapes and layout of native screens: never a component worth looking up.
PLAIN = re.compile(r'^(Color|Modifier|Row|Column|Box|Spacer|Icon|Surface|Brush|Offset|Size|BorderStroke|TextStyle|PaddingValues|[VHZ]Stack|Group|\w+Shape|\w*Effect|Arrangement|Alignment|Scaffold)$')
BIG = re.compile(r'\.\w*([tT]itle|[hH]eading|[hH]eadline)\b|\btext-([2-9]?xl)\b|fontSize:\s*[23]\d')


def close(text, i, tag=False):
    """Where what opens at i ends: a bracket, or the opening tag that starts there. Quoted text does not count."""
    depth = 0
    for m in (TAG_END if tag else BRACKET).finditer(text, i):
        c = m.group()
        if c in ('(', '[', '{'): depth += 1
        elif c in (')', ']', '}'):
            depth -= 1
            if depth <= 0 and not tag: return m.end()
        elif c == '>' and depth <= 0: return m.end()
    return len(text)


def inner(text, i, name):
    """(start, end, after) of what the element opened at i holds."""
    start, depth = close(text, i, True), 1
    if text[start - 2:start] == '/>' or name in ('input', 'img', 'br', 'hr'): return start, start, start
    for m in re.compile(r'<(/?)%s(?=[\s/>])' % re.escape(name)).finditer(text, start):
        if m.group(1): depth -= 1
        elif text[close(text, m.start(), True) - 2] != '/': depth += 1
        if not depth: return start, m.start(), close(text, m.start(), True)
    return start, start, start


def resting(x):
    """The branch of a conditional that shows with the screen at rest: not the waiting, the error or the empty one."""
    x, i = x.strip(), 0
    if x[:1] == '(' and close(x, 0) == len(x): return resting(x[1:-1])
    while True:
        m = CONDITION.search(x, i)
        if not m or m.group() == '<': return x
        op = m.group()
        if op in ('(', '[', '{'): i = close(x, m.start()); continue
        if op == '?.' or op[0] in '"\'`': i = m.end(); continue
        cond, after = x[:m.start()], x[m.end():].lstrip()
        if op in ('||', '??'): return resting(after)
        if op == '&&': return '' if WAITING.search(cond) else resting(after)
        tag = re.match(r'<([\w.]+)', after)
        n = inner(after, 0, tag.group(1))[2] if tag else 0
        while n < len(after) and after[n] != ':': n = close(after, n) if after[n] in '([{' else PIECE.match(after, n).end()
        yes, no = after[:n], after[n + 1:]
        hollow = lambda v: re.fullmatch(r'[\s()]*(null|undefined|false|""|\'\')?[\s()]*', v)
        if hollow(no): return '' if WAITING.search(cond) else resting(yes)
        if not hollow(yes) and (re.fullmatch(r'\s*!\s*[\w.]+\s*', cond) and not HOLLOW.search(yes) or re.search(r'\.length\s*(>.*|!==?.*)?$', cond) or len(no) < len(yes) and '<' in no and HOLLOW.search(no)): return resting(yes)
        return resting(no)


def worded(x):
    """The text a value shows. What is only known when the app runs becomes \\1name\\2."""
    x = x.strip()
    if not x or x[:2] == '/*': return ''
    if re.fullmatch(QUOTED, x):
        x = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), re.sub(r'\\[nrt]', ' ', x[1:-1]))
        return re.sub(r'\$\{[^}]*\}|\$[a-z]\w*|\\\((?:[^()]|\([^()]*\))*\)', '\1\2', x).replace('\\', '')
    if re.search(r'<[A-Za-z>]', x): return visible(x)
    name = re.fullmatch(r'(?:props\.)?([a-z]\w*)', x)
    return '\1%s\2' % (name.group(1) if name else '')


def visible(x):
    """The words a piece of markup shows."""
    x, out, i = re.sub(r'<(\w+)[^<>]*\bsr-only\b[^<>]*>[^<]*</\1>', '', x), '', 0
    for m in iter(lambda: TAG.search(x, i), None):
        out += x[i:m.start()]
        i = close(x, m.start(), m.group() != '{')
        out += worded(resting(x[m.end():i - 1])) if m.group() == '{' else ' '
    return out + x[i:]


def short(s):
    """A label of at most 28 characters, or nothing when it depends on data or is not words."""
    s = re.sub(r' ([.,;:!?])', r'\1', ' '.join(unescape(s).split()))
    if re.fullmatch('\1\\w+\2', s): return s  # filled in where the component is used
    head, _, tail = s.partition('\1')
    if re.search(r'[^\W\d_]', re.sub('\1?\\w*\2', '', tail)): return ''
    s = head.strip(' ([:,–—-·"\'')
    if '\1' in head + _ and re.search(r'(^|\s)(de|por|para|com|em|a|o|e|do|da|no|na|of|for|to|by|with|the)$', s, re.I): return ''
    if not re.search(r'[^\W\d_]{2}', s) or re.search(r'=>|[{}<>;=]|\w\(|\w\.\w+\.|^[a-z]+([A-Z_.]\w*)+$|_', s): return ''
    return s if len(s) <= 28 else s[:28].rsplit(' ', 1)[0].rstrip(' ,.:;–—-') + '…'


def attr(tag, *names):
    for n in names:
        m = re.search(r'(?<![\w:.-])%s=(?:"([^"]*)"|\'([^\']*)\'|(\{))' % n, tag)
        s = short(worded(resting(tag[m.end():close(tag, m.start(3)) - 1])) if m.group(3) else m.group(1) or m.group(2) or '') if m else ''
        if s: return s
    return ''


def kind_of(name, icons=()):
    return None if name in icons else next((k for k, rx in UI if rx.search(name)), None)


def boxed(rows, label=''):
    """A box with only words in it is a card; one with controls is just the place where they are."""
    if any(r[0] in ('campo', 'lista', 'marcar', 'abas') or r[0] == 'botao' and r[2] >= 0 or r[0] == '>' and 'children' not in r[2] for r in rows): return rows
    return [['cartao', label or next((x for r in rows for x in [r[2]['children'] if r[0] == '>' else r[1]] if x and '\1' not in x), ''), 0]]


# Every row below is [kind, label, weight]: weight says how much a button looks like the main one, below 0 it is only an icon.
# A 4th value names the project's own component, where the label may be; ['>', component, props] is one opened later.
def markup(x, icons, form=False):
    """What JSX, Vue or Svelte shows, in order."""
    out, i, open_tab, steps = [], 0, True, {}
    for m in iter(lambda: MARKUP.search(x, i), None):
        if m.group() == '{':
            i = close(x, m.start())
            e = resting(x[m.end():i - 1])
            step = re.match(r'\s*([\w.]+)\s*===?\s*(["\'\w.]+)\s*(?:&&|\?)', x[m.end():i])
            if step and steps.setdefault(step.group(1), step.group(2)) != step.group(2): continue  # another step of the same screen
            if e[:5] == '#each':
                out.append(['lista', '', 0]); i = max(i, x.find('{/each}', i))
            elif re.search(r'\.(flatM|m)ap\(', re.split(r'<[A-Za-z>]', e)[0]): out += [['lista', '', 0]] if re.search(r'(?<!=)>\s*[\w{]|<[A-Z]|<img', e) and 'Skeleton' not in e else []
            elif '<' in e and not re.match(r'[\s(]*<\w[^>]{0,250}\bfixed inset-0', e): out += markup(e, icons, form)
            continue
        full, i = m.group(1), close(x, m.start(), True)
        name, tag = full.split('.')[-1], x[m.start():i]
        kind = kind_of(name, icons)
        of, css = (''.join(re.findall(rx, tag)[:1]) for rx in (r'\btype=["{\s\']*(\w+)', r'class(?:Name)?=["{`\s\']*([^"]*)'))
        plain_input = name in ('input', 'Input')
        if kind or 'v-for=' in tag or CLOSED.search(name) or name in ('form', 'Form', 'TabsContent') or re.search(r'\b(hidden|sr-only|btn)\b|\bbg-|text-\w*xl|buttonVariants', tag) or name[0].isupper():
            a, b, after = inner(x, m.start(), full)
            inside = x[a:b]
        else: continue
        if 'v-for=' in tag: out.append(['lista', '', 0]); i = after
        elif CLOSED.search(name) or re.search(r'(^|\s)(hidden|sr-only)(\s|$)', css) and not re.search(r'\b(sm|md|lg):', css) or plain_input and of in ('hidden', 'file'): i = after
        elif name in ('form', 'Form'):
            rows, i = markup(inside, icons, True), after
            first = next((r for r in rows if r[0] == 'botao' and r[2] >= 0), None)
            if first and not any(r[0] == 'botao' and r[2] > 1 for r in rows): first[2] = 2
            out += rows
        elif name in ('Tabs', 'TabsContent'):
            if name == 'TabsContent' and not open_tab: i = after  # only the first tab is open
            open_tab = name == 'Tabs'
        elif kind == 'abas':
            names = [short(visible(inside[slice(*inner(inside, t.start(), t.group(1))[:2])])) for t in re.finditer(r'<(\w*(?:Trigger|Tab|[bB]utton))(?=[\s>])', inside)]
            known = all(names) and '\1' not in ''.join(names)
            while len(' | '.join(names)) > 28: names.pop()
            out.append(['abas', ' | '.join(names) if known else '', 0]); i = after
        elif kind == 'topo':
            rows, i = markup(inside, icons), after
            out += [['topo', attr(tag, 'title', 'titulo', 'label') or next((r[1] for r in rows if r[0] in ('titulo', 'texto') and r[1]), ''), 0, name]] + [r for r in rows if r[0] in ('campo', 'abas')]
        elif kind == 'cartao': out += boxed(markup(inside, icons, form), attr(tag, 'title', 'titulo', 'label')); i = after
        elif kind == 'rotulo':
            text, rows, i = short(re.match(r'[^<{]*', inside).group()) or short(visible(re.split(r'<(?:input|select|textarea|button|Input|Select|Textarea)\b', inside)[0])) or attr(tag, 'text', 'label', 'title'), markup(inside, icons, form), after
            if 'type="file"' in inside: out.append(['botao', text, 0])
            elif any(r[0] == 'marcar' for r in rows): out.append(['marcar', text, 0])
            else: out += ([['rotulo', text, 0]] if text else []) + [r for r in rows if r[0] not in ('texto', 'titulo')]
        elif kind == 'marcar' or plain_input and of in ('checkbox', 'radio'): out.append(['marcar', attr(tag, 'label', 'title', 'aria-label') or short(visible(inside)), 0]); i = after
        elif kind == 'botao' or plain_input and of in ('submit', 'button') or name in ('a', 'Link') and re.search(r'\bbtn\b|\bbg-(?!transparent)|buttonVariants', tag):
            words, rows, i = visible(inside), markup(inside, icons, form), after
            if len(' '.join(words.split())) > 44 or sum(r[0] in ('titulo', 'texto', 'imagem', 'cartao') or r[0] == '>' and 'children' in r[2] for r in rows) > 1:
                out += boxed([r for r in rows if r[0] != 'botao']); continue
            text = short(words) or attr(tag, 'title', 'label', 'text', 'value')
            look = 3 if of == 'submit' else 2 if re.search(r'variant=["{\s\']*(primary|default|hero|cta)|\b(bg|btn)-(primary|brand|accent|gradient)[\w-]*(?!/)', tag) or re.search('primary|cta', name, re.I) else 1 if name == 'Button' and 'variant=' not in tag else 0
            if not text and '\1' not in words and (name.islower() or inside.strip() or 'icon' in tag.lower()): text, look = attr(tag, 'aria-label', 'accessibilityLabel'), -1
            out.append(['botao', text, look, name])
        elif kind == 'campo':
            t = re.search(r'<\w*Label[^>]*>([^<{]*)', tag)
            above = attr(tag, 'label', 'title') or (short(t.group(1)) if t else '')
            if above: out.append(['rotulo', above, 0])
            out.append(['campo', attr(tag, 'placeholder') or attr(inside, 'placeholder') or ('' if above else attr(tag, 'aria-label')), 0, *([] if above else [name])]); i = after
        elif kind in ('titulo', 'texto'):
            words, i = visible(inside), after
            text = short(words) or attr(tag, 'title', 'text', 'label')
            if text or '\1' in words: out.append(['titulo' if BIG.search(tag) else kind, text, 0])
        elif kind: out.append([kind, '', 0]); i = after
        elif name[0].isupper() and name not in icons and not name.endswith('Icon'):
            props = {k: attr(tag, k) for k in re.findall(r'(?<![\w.-])([a-z]\w*)=', tag) if not re.match(r'(className|id|key|type|variant|to|href|style|name|icon|size|on[A-Z]\w*)$', k)}
            if inside and '<' not in inside: props['children'] = short(visible(inside))
            if BIG.search(tag): props['\0'] = 'titulo'
            out.append(['>', name, {k: v for k, v in props.items() if v}])
            for s in re.finditer(r'\b(?!icon|fallback|render)(\w+)=(?=\{\s*\(?\s*<)', tag): out += markup(tag[s.end() + 1:close(tag, s.end()) - 1], icons, form)
        elif name in ('div', 'span', 'strong') and BIG.search(css) and '<' not in inside and short(visible(inside)): out.append(['titulo', short(visible(inside)), 0]); i = after
    return out


def native(x):
    """What SwiftUI, Compose or Flutter code shows, in order."""
    out, i = [], 0

    def said(code):
        """The words of the first Text in a piece of code."""
        t = re.search(r'\bText\(\s*(?:text\s*=\s*)?(?:if\b[^"\n]*"[^"\n]*"\s*else\s*)?(?:%s|(\w+)\s*[,)])' % SAID, code)
        return '' if not t else '\1%s\2' % t.group(3) if t.group(3) else worded('"%s"' % (t.group(1) or t.group(2) or ''))
    for m in iter(lambda: CALL.search(x, i), None):
        name, i = m.group(1) or m.group(2), m.end()
        if not name: out.append(['>', m.group(3), {}]); continue
        end, args, hold = i, '', ''
        if x[i] == '(': end = close(x, i); args = x[i + 1:end - 1]
        for rx in (r'[ \t]*\{', r'\s*label:\s*\{'):  # what follows the call: its content, or the label of a Swift button
            t = re.compile(rx).match(x, end)
            if t: end = close(x, t.end() - 1); hold = x[t.end():end - 1]
        if CLOSED.search(name) or name in ('Dialog', 'AlertDialog'): i = end; continue
        given = {k: short(worded('"%s"' % (a or b))) for k, a, b in re.findall(r'(\w+)\s*[=:]\s*' + SAID, args)}
        first = re.match(r'\s*' + SAID, args)
        label = short(worded('"%s"' % (first.group(1) or first.group(2) or ''))) if first else next((given[k] for k in ('text', 'label', 'title', 'placeholder', 'labelText', 'hintText') if given.get(k)), '')
        kind = kind_of(name)
        if name == 'Text':
            words = said('Text(' + args + ')')
            big = re.search(r'headline|display|titleLarge|fontSize\s*[=:]\s*(2[2-9]|[3-9]\d)', args) or re.match(r'\s*\.font\(\.(largeT|t)itle', x[end:])
            if words: out.append(['botao' if 'clickable' in args else 'titulo' if big else 'texto', short(words), 0])
        elif name in ('Section', 'List', 'Form'):  # only the place where the rest is
            if label: out.append(['titulo', label, 0])
            continue
        elif name == 'Image' and 'systemName' in args: pass
        elif name == 'navigationTitle': out.append(['topo', label, 0])
        elif kind == 'cartao': out += boxed(native(hold or args), label)
        elif kind == 'botao':
            words = said(hold) or said(args)
            icon = not label and not words and re.search(r'\bIcon|systemName|Image\(', args + hold)
            look = -1 if icon else 2 if re.search('primary', name, re.I) or 'borderedProminent' in x[end:end + 200] else 1 if name in ('Button', 'ElevatedButton', 'FilledButton') else 0
            out.append(['botao', label or short(words), look, name])
        elif kind in ('topo', 'campo', 'marcar', 'titulo', 'rotulo'): out.append([kind, label or short(said(args + hold)), 0, name])
        elif kind: out.append([kind, '', 0])
        else:
            if not PLAIN.search(name): out.append(['>', name, {k: v for k, v in given.items() if v}])
            continue
        i = end
    return out


TOP = re.compile(r'^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var|type|interface|enum)\s+([A-Za-z_$][\w$]*)', re.M)
# A component may be used under another name than the one its own file gives it.
RENAMED = re.compile(r'''^import\s+([A-Z]\w*)\s*(?:,[^;'"]*)?from\s*["']([^"']+)|^(?:export\s+)?const\s+([A-Z]\w*)\s*=\s*(?:React\.)?lazy\([^;]{0,60}?import\(\s*["']([^"']+)''', re.M)


def drawn(path, text):
    """{component: what it shows} for one file, and which of them is the file's own screen."""
    stem, parts, main = path.split('/')[-1].split('.')[0], {}, None
    if path.endswith(('.vue', '.svelte')):
        a = re.search(r'<template[^>]*>(.*)</template>', text, re.S)
        parts[stem] = markup(a.group(1) if a else re.sub(r'<(script|style).*?</\1>', '', text, flags=re.S), set())
    elif JS.search(path) and ('</' in text or '/>' in text):
        icons = set(re.findall(r'\w+', ' '.join(ICONS.findall(text))))
        tops = [(m.start(), m.end(), m.group(1)) for m in TOP.finditer(text)]
        for (_, a, name), (b, _, _) in zip(tops, tops[1:] + [(len(text), 0, '')]) if any(n[0].isupper() for *_, n in tops) else [((0, 0, stem), (len(text), 0, ''))]:
            code = text[a:b]
            if '<' not in code or not name[0].isupper() and name != stem: continue
            # The last return at the component's own level is the screen; the ones before it are waiting states.
            back = [(len(r.group(1)), r.end()) for r in re.finditer(r'^([ \t]*)return\b', code, re.M)]
            rows = markup(code[max(e for d, e in back if d == min(back)[0]):], icons) if back else []
            parts[name] = rows if len(rows) > 2 or any(r[0] == '>' for r in rows) else markup(code, icons) or rows
        d = re.search(r'^export\s+default\s+(?:(?:async\s+)?function\s+|\w+\()*(\w+)', text, re.M)
        main = d.group(1) if d else None
    elif path.endswith(('.kt', '.swift', '.dart')):
        owner = stem
        for m in re.finditer(r'\b(?:fun|class|struct)\s+(_?[A-Z]\w*)|\b(?:var|func)\s+(\w+)\s*(?:\([^)]*\)\s*->|:)\s*some\s+View\b', text):
            if m.group(1): owner = m.group(1)
            at = close(text, m.end()) if text[m.end():m.end() + 1] == '(' else m.end()
            brace = re.compile(r'[^{}=]{0,200}\{').match(text, at)
            if not brace or m.group(1) and path.endswith('.swift'): continue  # in Swift the content is in "body"
            parts[owner if m.group(2) in (None, 'body') else m.group(2)] = native(text[brace.end():close(text, brace.end() - 1) - 1])
    parts = {k: v[:60] for k, v in parts.items() if v}
    if main not in parts: main = stem if stem in parts else max((k for k in parts if k[0] in '_ABCDEFGHIJKLMNOPQRSTUVWXYZ'), key=lambda k: (k[:5] == stem[:5], len(parts[k])), default=None)
    return parts, main


def settle(rows):
    """At most 11 [kind, label], in the order they appear: a header first, a tab bar last, one main button."""
    rows = [r for r in rows if not PASSING.match(r[1])]
    if sum(r[0] != 'botao' or r[2] >= 0 for r in rows) > 3: rows = [r for r in rows if r[0] != 'botao' or r[2] >= 0]
    out, seen = [], set()
    best = max((r[2] for r in rows if r[0] == 'botao'), default=0)
    main = next((r for blank in (False, True) for r in rows if r[0] == 'botao' and r[2] == best > 0 and (blank or r[1][:1] not in ('', '\1'))), None)
    for r in rows:
        kind, label = 'principal' if r is main else r[0], '' if '\1' in r[1] else r[1]
        if kind == 'topo' and len(out) > 2: kind = 'titulo'  # a heading further down, not the top of the screen
        before = out[-1] if out else ['', '']
        if kind in ('rotulo', 'texto') and before == ['marcar', ''] and label: before[1] = label; continue
        if kind == 'marcar' and not label and before[0] in ('rotulo', 'texto') and before[1]: label = out.pop()[1]
        run = next((n for n, x in enumerate(reversed(out)) if x[0] != kind), len(out))
        if kind in ('nav', 'topo', 'lista') and kind in [x[0] for x in out] or kind == 'cartao' and before[0] == 'lista' or label and (kind, label) in seen or run >= (4 if label else 2): continue
        out.append([kind, label]); seen.add((kind, label))
    head = next((x[1] for x in out if x[0] == 'topo'), '')
    out = [x for x in out if not (x[0] in ('titulo', 'texto') and x[1] == head != '' or len(out) > 11 and x == ['texto', ''])]
    last = None if main else next((x for x in reversed(out) if x[0] == 'botao'), None)  # a long form still ends in its button
    keep = [x for x in out[11:] if x[0] in ('principal', 'nav') or x is last]
    return sorted(out[:11 - len(keep)] + keep, key=lambda x: (x[0] != 'topo') + (x[0] == 'nav'))


# The app's own colour, where projects declare it. The lower the weight, the surer it is.
CSS_TINT = re.compile(r'--(?:color-)?(primary|brand|accent)(?:-(?:500|600|color|main|default|background))?\s*:\s*([^;}\n]+)')
CODE_TINT = re.compile(r"""(?<![\w-])(?:color_?)?(?:primary|brand|accent|seedcolor)(?:_?(?:color|main|500|default))?\b["']?\s*(?::\s*\w+\s*)?[:=]\s*(?:\{[^{}]{0,200}?\b(?:DEFAULT|500)["']?\s*:\s*)?(?:[\w.]+\(\s*)?"""
                       r"""["']?(\#[0-9a-f]{6}\b|0x(?:ff)?[0-9a-f]{6}\b|(?<=["'])[0-9a-f]{6}(?=["'])|(?:hsl|rgb|oklch)\([^)]*\))""", re.I)
SWIFT_TINT = re.compile(r'\b\w*(?:primary|brand|accent)\w*\b[^\n=]*=\s*Color\([^)\n]*?red:\s*([\d.]+)[^)\n]*?green:\s*([\d.]+)[^)\n]*?blue:\s*([\d.]+)', re.I)
XML_TINT = re.compile(r'<color name="(?:color_?)?(?:primary|brand|accent)(?:_?color)?">\s*(#\w+)', re.I)
THEME_TINT = re.compile(r"""name=["']theme-color["'][^>]*?content=["']([^"']+)|["']?theme_color["']?\s*:\s*["']([^"']+)""")
STOCK = {'#3f51b5', '#303f9f', '#ff4081', '#6200ee', '#3700b3', '#03dac5', '#018786', '#bb86fc', '#6750a4', '#6650a4'}  # come with the template
# [what says it, whether it says dark]: an app is dark when its first screen opens dark.
DARK = [(k, re.compile(rx, re.I)) for k, rx in (
    (0, r"""<html[^>]*?(?:class(?:Name)?|data-theme)=["'{`]+[^"'`>]*?\b(?:(dark)|light)\b"""),
    (1, r"""\bdefaultTheme\s*[=:]\s*\{?["'](?:(dark)|light)|\buserInterfaceStyle["']?\s*[:=]\s*["'](?:(dark)|light)|preferredColorScheme\(\.(?:(dark)|light)|UIUserInterfaceStyle</key>\s*<string>(?:(dark)|light)|\bdark\w*\s*:\s*Boolean\s*=\s*(?:(true)|false)"""))]
GROUND = re.compile(r'--(?:color-)?(?:background|bg)\s*:\s*([^;}\n]+)|\bbody\s*\{[^}]*?\bbackground(?:-color)?\s*:\s*([^;}\n]+)')
CODE_GROUND = re.compile(r"""\bbackground["']?\s*:\s*["'](#[0-9a-f]{6})""", re.I)
PICTURE = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp', 'gif': 'image/gif', 'avif': 'image/avif', 'svg': 'image/svg+xml', 'ico': 'image/x-icon'}
# Where the app's icon usually is, best first.
ICON = [re.compile(x, re.I) for x in (
    r'(^|/)apple-(touch-)?icon[^/]*\.png$', r'(^|/)(?!ic_)[^/]*\b(icon|icone|android-chrome)\b[^/]*(180|192|256|512|1024)[^/]*\.(png|webp)$|(^|/)(app|assets|assets/images|resources|public)/[^/]*\bicon[^/]*\.(png|webp|svg)$|(^|/)icone[^/]*\.png$',
    r'\.appiconset/[^/]+\.png$|/mipmap-x*hdpi/ic_launcher(_round)?\.(png|webp)$', r'(^|/)(app-?)?icon\.(svg|png|webp)$', r'(^|/)favicon[^/]*\.(svg|png)$', r'(^|/)favicon\.ico$', r'(^|/)[^/]*\blogo\b[^/]*\.(svg|png|webp)$')]
# Icons the site builders put there: showing one would name the wrong company.
STOCK_ICONS = {'dd821076a9b03adc2173c93956226aea3d92482d7578fc4339c5d3a2e9c24586', '2b8ad2d33455a8f736fc3a8ebf8f0bdea8848ad4c0db48a2833bd0f9cd775932'}


def colour(value):
    """'#rrggbb' for a colour written as hex, hsl (also shadcn's bare "178 88% 48%"), rgb or oklch."""
    v = value.strip(' "\'').lower()
    m = re.match(r'(?:#|0x(?:ff(?=[0-9a-f]{6}\b))?)([0-9a-f]{6}|[0-9a-f]{3})(?:[0-9a-f]{2})?\b|([0-9a-f]{6})$', v)
    if m:
        h = m.group(1) or m.group(2)
        return '#' + (h if len(h) == 6 else ''.join(c * 2 for c in h))
    n = [float(x) for x in re.findall(r'-?\d*\.?\d+', v)[:3]]
    if len(n) < 3 or 'var(' in v: return None
    if 'oklch' in v:
        lum, a, b = n[0] / (100 if '%' in v.split()[0] else 1), n[1] * math.cos(math.radians(n[2])), n[1] * math.sin(math.radians(n[2]))
        l, m, s = (lum + .3963377774 * a + .2158037573 * b) ** 3, (lum - .1055613458 * a - .0638541728 * b) ** 3, (lum - .0894841775 * a - 1.291485548 * b) ** 3
        rgb = 4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s, -.0041960863 * l - .7034186147 * m + 1.707614701 * s
        rgb = [1.055 * max(x, 0) ** (1 / 2.4) - .055 if x > .0031308 else 12.92 * x for x in rgb]
    elif '%' in v: rgb = colorsys.hls_to_rgb(n[0] % 360 / 360, n[2] / 100, n[1] / 100)
    else: rgb = [x / 255 for x in n]
    return '#%02x%02x%02x' % tuple(round(255 * min(1, max(0, x))) for x in rgb)


def channels(tint): return [int(tint[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def vivid(tint):
    """Not a grey, not almost white, not almost black: a colour somebody chose."""
    c = channels(tint)
    return max(c) - min(c) >= .18 and max(c) >= .35 and min(c) <= .85 and tint not in STOCK


def paint(path, text):
    """[weight, colour] that may be the app's own, [weight, is dark] of its background, and how often each colour appears."""
    tints, ground, named = [], [], {}
    for n, v in re.findall(r'--([\w-]+)\s*:\s*([^;}\n]+)', text): named.setdefault(n, v)
    def value(v, deep=0):
        m = re.match(r'\s*(?:hsl\(|rgb\()?\s*var\(--([\w-]+)', v)
        return value(named.get(m.group(1), ''), deep + 1) if m and deep < 4 else colour(v)
    for n, v in CSS_TINT.findall(text): tints.append([{'primary': 0, 'brand': 1, 'accent': 2}[n], value(v)])
    tints += [[.5, colour(v)] for v in CODE_TINT.findall(text)] + [[.6, colour(v)] for v in XML_TINT.findall(text)]
    tints += [[.5, colour('rgb(%f %f %f)' % tuple(float(x) * (255 if float(x) <= 1 else 1) for x in v))] for v in SWIFT_TINT.findall(text)]
    if re.search(r'(accent|primary|brand)\w*\.colorset/Contents\.json$', path, re.I):
        v = [re.search(r'"%s"\s*:\s*"(0x)?([\w.]+)"' % c, text) for c in ('red', 'green', 'blue')]
        if all(v): tints.append([.5, '#%02x%02x%02x' % tuple(int(m.group(2), 16) if m.group(1) else round(float(m.group(2)) * (255 if '.' in m.group(2) else 1)) for m in v)])
    theme = [colour(a or b) for a, b in THEME_TINT.findall(text)]
    tints += [[3, c] for c in theme]
    for k, rx in DARK: ground += [[k, any(m.groups())] for m in rx.finditer(text)]
    base = [value(a or b) for a, b in GROUND.findall(text)] + ([colour(v) for v in CODE_GROUND.findall(text)] if re.search(r'theme|color|token|palette', path, re.I) else [])
    ground += [[2, sum(channels(c)) < 1] for c in base[:1] if c] + [[4, True] for c in theme if c and max(channels(c)) < .3]
    shades = {}
    for v in re.findall(r'(?:#|0x(?:FF|ff))([0-9a-fA-F]{6})\b', text): shades['#' + v.lower()] = shades.get('#' + v.lower(), 0) + 1
    out = {'cores': [x for x in tints if x[1] and vivid(x[1])][:8], 'fundo': ground[:4], 'tons': dict(sorted(((c, n) for c, n in shades.items() if vivid(c)), key=lambda x: -x[1])[:20])}
    return {k: v for k, v in out.items() if v}


PHOTO, PHOTO_BYTES = r'[0-9a-f]{16}\.(webp|png|jpe?g)', 400_000


def digest(path):
    try: return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
    except OSError: return ''


def dimensions(path):
    """(width, height) of a picture, read from its first bytes; None when it does not say."""
    try:
        with open(path, 'rb') as f: head = f.read(65536 if path.suffix.lower() in ('.jpg', '.jpeg') else 4096)
        if head[:8] == b'\x89PNG\r\n\x1a\n': return struct.unpack('>II', head[16:24])
        if head[:4] == b'GIF8': return struct.unpack('<HH', head[6:10])
        if head[:4] == b'\0\0\1\0': return max((head[6 + 16 * i] or 256, head[7 + 16 * i] or 256) for i in range(head[4]))
        if head[8:12] == b'WEBP':
            if head[12:16] == b'VP8X': return int.from_bytes(head[24:27], 'little') + 1, int.from_bytes(head[27:30], 'little') + 1
            if head[12:16] == b'VP8L': n = int.from_bytes(head[21:25], 'little'); return (n & 0x3fff) + 1, (n >> 14 & 0x3fff) + 1
            return tuple(x & 0x3fff for x in struct.unpack('<HH', head[26:30]))
        if head[:2] == b'\xff\xd8':
            i = 2
            while head[i] == 0xff:
                if 0xc0 <= head[i + 1] <= 0xcf and head[i + 1] not in (0xc4, 0xc8, 0xcc): return struct.unpack('>HH', head[i + 5:i + 9])[::-1]
                i += 2 + int.from_bytes(head[i + 2:i + 4], 'big')
        text = head.decode('utf-8', 'ignore')
        m = re.search(r'<svg[^>]*?\bviewBox=["\'][-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)', text) or re.search(r'<svg[^>]*?\bwidth=["\']([\d.]+)[^>]*?\bheight=["\']([\d.]+)', text)
        return (float(m.group(1)), float(m.group(2))) if m else None
    except (OSError, struct.error, IndexError, ValueError): return None


def services(text):
    text = COMMENT_LINE.sub('', text)
    seen = ['\n'.join(x for x in {a or b for a, b in IMPORTED.findall(text)} if not re.match(r'\.|[@~]/|src/', x)), '\n'.join(set(HOST.findall(text))), '\n'.join(set(ENV.findall(text))), text]
    other = {h.lower() for h in API.findall(text) if not re.search(r'(^|\.)(example|localhost|w3|schema)\.|exemplo|^[\d.]+$', h) and not any(p[1] and p[1].search(h) for *_, p in SERVICES)}
    return sorted('h:' + h for h in other) + [i for i, _, _, proofs in SERVICES if any(rx and any(rx.search(x) for x in (where.split('\n') if k < 3 else [where])) for k, (rx, where) in enumerate(zip(proofs, seen)))]


NO_BAR = re.compile(r"bucket_id\s*(?:=\s*'[^']*'(?:::text)?|in\s*\([^)]*\)|=\s*any\s*\(\s*array\s*\[[^\]]*\][^)]*\))|auth\.uid\(\)\s+is\s+not\s+null|auth\.role\(\)\s*=\s*'authenticated'(?:::text)?")


def who_may(rule):
    """(who a policy names, does it ask anything else of them); None for what it does not say. Naming a folder or an account is not asking."""
    rule = rule.replace('"', '')
    to = re.search(r'\bto\s+([\w\s,"]+?)\s*(?:using\b|with\b|$)', rule, re.I)
    roles = set(re.findall(r'\w+', to.group(1).lower())) if to and not re.search(r'\brename\s+$', rule[:to.start()], re.I) else None
    said = [rule[m.end():close(rule, m.end())].lower() for m in re.finditer(r'\b(?:using|check)\s*(?=\()', rule, re.I)]
    who = None if roles is None else 'servidor' if not roles & {'anon', 'public', 'authenticated'} else 'conta' if re.search(r'\bauth\.', rule) or not roles & {'anon', 'public'} else 'todos'

    def free(x):
        x = NO_BAR.sub('true', re.sub(r'\(\s*select\s+(auth\.\w+\(\))(?:\s+as\s+\w+)?\s*\)', r'\1', x))
        while (less := re.sub(r'\(\s*true\s*\)|\btrue\s+and\s+true\b', 'true', x)) != x: x = less
        return x.strip() == 'true'
    return who, not all(map(free, said)) if said else None


def sql_events(text):
    """What a migration does to the database, in the order it does it."""
    # Commands built in a loop over a written list of tables are the same as writing them out; other built commands cannot be read.
    def unroll(m):
        body = re.sub(r"'\s*\|\|\s*(?:quote_ident\([^)]*\)|\w+)\s*(?:\|\|\s*'|(?=;))", lambda x: '%I' if x.group(0)[-1] == "'" else "%I'", m.group(2))  # 'alter table ' || t || ' enable'
        if not re.search(r'\bexecute\b', body, re.I) or not re.search(r'policy|revoke|grant|row\s+level', body, re.I): return m.group(0)
        out, rest = [], body
        for f in re.finditer(r"execute\s+(?:format\s*\(\s*)?'((?:[^']|'')*)'", body, re.I):
            rest = rest.replace(f.group(0), ' ')
            out.append(f.group(1).replace("''", "'"))
        names = [n for n in dict.fromkeys(re.findall(r"'(\w+)'", rest)) if n not in ('public', 'storage')]
        done = []
        for cmd in out:
            if re.match(r'\s*alter\s+policy\b(?!.*\bto\s)', cmd, re.I | re.S): continue  # rewrites a condition, not who may enter
            if re.match(r'\s*drop\s+policy', cmd, re.I) and 'pg_policies' in rest and names and not re.search(r'policyname\s*(=|~|like|in\b|not)|\b(cmd|roles)\b', rest, re.I): done += ['limpa_regras(%s);' % n for n in names]
            elif len(re.findall(r'%[Is]', cmd)) == 1 and names: done += [re.sub(r'%[Is]', n, cmd) + ';' for n in names]
            elif '%' not in cmd and re.search(r'policy|revoke|grant|row\s+level', cmd, re.I): done.append(cmd + ';')
            elif re.search(r'policy|revoke|grant|row\s+level', cmd, re.I): done.append('acesso_incerto(%s);' % ','.join(names))
        return rest + '\n' + '\n'.join(done) if out else rest + '\nacesso_incerto(%s);' % ','.join(names)
    text = re.sub(r'\bdo\s+(\$\w*\$)(.*?)\1', unroll, text, flags=re.I | re.S)
    out = [(m.start(), k, *(g or '' for g in m.groups())) for k, rx in SQL for m in rx.finditer(text)]
    heads = list(FUNCTION.finditer(text))
    for m, after in zip(heads, heads[1:] + [None]):
        chunk = text[m.end():after.start() if after else len(text)]
        q = re.search(r'\bas\s+(\$\w*\$)(.*?)\1', chunk, re.I | re.S)
        out.append((m.start(), 'funcao', m.group(1), q.group(2) if q else ''))
    events = []
    for _, k, *a in sorted(out):
        if k == 'tabela':
            cols, depth = [''], 0
            for ch in a[1]:
                depth += (ch == '(') - (ch == ')')
                if ch == ',' and not depth: cols.append('')
                else: cols[-1] += ch
            cols = [m.group(1) for m in (re.match(r'\s*"?(\w+)"?\s+\w', c) for c in cols) if m]
            a = [a[0], [c for c in cols if c.lower() not in NOT_COLUMN]]
        elif k == 'colunas': a = [a[0], re.findall(r'add\s+column\s+(?:if\s+not\s+exists\s+)?"?(\w+)', a[1], re.I)]
        elif k == 'regra':
            verb = re.search(r'\bfor\s+(select|insert|update|delete|all)\b', a[2], re.I)
            who, cond = who_may(a[2])
            buckets = [b for x in re.findall(r"bucket_id\s*(?:=\s*|in\s*\(|=\s*any\s*\(\s*array\s*\[)([^)\]]*)", a[2], re.I) for b in re.findall(r"'([^']+)'", x)]
            limit = '' if not re.search(r'\bas\s+restrictive\b', a[2], re.I) else 'fecha' if re.search(r'using\s*\(\s*false\s*\)', a[2], re.I) else 'limita'
            a = [a[0].strip('"'), a[1], verb.group(1).lower() if verb else 'all', who or ('conta' if re.search(r'\bauth"?\.', a[2]) else 'todos'), bool(cond), buckets, limit]
        elif k == 'muda-regra': a = [a[0].strip('"'), a[1], *who_may(a[2]), (re.findall(r'\brename\s+to\s+("[^"]+"|\w+)', a[2], re.I) or [''])[0].strip('"')]
        elif k == 'sem-tabela': events += [[k, n] for n in re.findall(NAME + r'\s*(?:,|$)', a[0])]; continue
        elif k == 'sem-regra': a[0] = a[0].strip('"')
        elif k == 'gatilho': a = [a[0], a[3], sorted(set(re.findall(r'insert|update|delete', a[2].lower()))), a[4]]
        elif k == 'funcao': a = [a[0], sorted({t.lower() for t in SQL_USE.findall(a[1])}), sorted({f.lower() for f in re.findall(r'\b(\w+)\s*\(', a[1])})]
        elif k == 'agenda':
            call = re.search(r'functions/v1/([\w-]+)', a[2])
            a = [a[0], a[1], call.group(1) if call else '', '' if call else (re.findall(r'(?:select|call|perform)\s+' + NAME + r'\s*\(', a[2], re.I) or [''])[0]]
        elif k == 'concede': a = [a[0].lower() == 'revoke', sorted(set(re.findall(r'select|insert|update|delete', a[1].lower())) or ({'select', 'insert', 'update', 'delete'} if re.search(r'\ball\b', a[1], re.I) else set())),
                                  [] if re.match(r'all\s+tables', a[2], re.I) else [x.lower() for x in re.findall(NAME + r'\s*(?:,|$)', a[2])], [r for r in ('anon', 'authenticated') if r in a[3].lower()]]
        elif k == 'muda-pasta':
            to = re.search(r'\bpublic\s*=\s*(true|false)', a[0], re.I)
            if not to: continue
            a = [to.group(1).lower() == 'true', re.findall(r"'([^']+)'", a[1])]
        elif k == 'incerto': a = [[x for x in a[0].split(',') if x]]
        elif k == 'pasta':
            cols = [c.strip(' "').lower() for c in a[0].split(',')]
            for row in re.findall(r"\(?\s*('[^()]*)", a[1]):
                v = dict(zip(cols, (x.strip(" '\n") for x in row.split(','))))
                if v.get('id'): events.append(['pasta', v['id'], v.get('public', '').lower() == 'true'])
            continue
        events.append([k, *a])
    return events


def facts(path, text):
    """What one file declares and mentions. Depends only on its own text, so it is cached by mtime."""
    out = {'loc': text.count('\n') + 1, 'syms': [], 'imports': [], 'tables': [], 'defines': {}, 'calls': [], 'apis': [], 'services': []}
    js, py = bool(JS.search(path)), path.endswith('.py')
    if (js or re.search(r'\.(s?css|less|html|xml|plist|json|webmanifest|kt|swift|dart)$', path)) and not TEST.search(path): out.update(paint(path, text))
    if not TEST.search(path): out['riscos'] = risks(text)
    if not CODE.search(path):
        return out
    if path.endswith('.sql'):
        out['db'] = sql_events(re.sub(r'--[^\n]*|/\*.*?\*/', '', text, flags=re.S))
        return out
    if not TEST.search(path): out['services'] = services(text)
    if path.endswith('.prisma'):
        for name, body in re.findall(r'^model\s+(\w+)\s*\{(.*?)^\}', text, re.M | re.S):
            out['defines'][name.lower()] = re.findall(r'^\s+(\w+)\s+\w', body, re.M)
        return out
    rx = SYMBOLS['js' if js else 'py' if py else 'any']
    seen = {}
    for m in rx.finditer(text):
        seen.setdefault(m.group(1), text.count('\n', 0, m.start()) + 1)
    out['syms'] = [[n, l] for n, l in list(seen.items())[:60]]
    if js:
        out['imports'] = list(dict.fromkeys(IMPORT_JS.findall(text)))
        out['passa'] = re.findall(r'\w+', ' '.join(re.findall(r'^export\s*\{([^}]*)\}\s*from', text, re.M)))
        out['outronome'] = {a or c: b or d for a, b, c, d in RENAMED.findall(text)}
        out['rpc'], out['buckets'] = sorted(set(RPC.findall(text))), sorted(set(BUCKET.findall(text)))
        out['calls'] = sorted({a or b for a, b in CALL_FUNCTION.findall(text)})
        out['apis'] = sorted(set(CALL_API.findall(text)))
        if not TEST.search(path): out['rotas'], out['idas'] = routes(text), sorted({re.sub(r'\$\{[^}]*\}?', ':x', x) for x in GOES.findall(text)})
    if py:
        for frm, names, plain in IMPORT_PY.findall(text):
            out['imports'] += [frm + '.' + n.strip(' ()') for n in names.split(',')] + [frm] if frm else [p.split(' as ')[0].strip() for p in plain.split(',')]
        out['defines'] = {t.lower(): [] for t in re.findall(r'__tablename__\s*=\s*["\'](\w+)', text)}
    if not js and not py:  # Swift, Kotlin and the like name each other's types without importing files
        out['types'] = sorted(set(re.findall(r'\b[A-Z]\w{3,}', text)))
    if not TEST.search(path): out['desenha'], out['tela'] = drawn(path, text)
    out['tables'] = sorted({t.lower() for s, t in FROM_CALL.findall(text) if not s})
    out['sql'] = sorted({t.lower() for t in SQL_USE.findall(text)})
    return out


# What gives a stranger the keys of the app. Only what the code itself proves; the value is never kept or shown.
KEYS = re.compile(r'''\b[sr]k_live_(?!x{4})\w{10}|\bsb_secret_(?!x{4})\w{10}|\bsk-(?=[\w-]*\d)(?![\w-]*x{4})[\w-]{24}|\bgh[pousr]_\w{30}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----\s*[A-Za-z0-9+/]|\bxox[bp]-\d{8}''')
TOKEN = re.compile(r'\beyJ[\w-]+\.(eyJ[\w-]+)\.')
SHIPPED = re.compile(r'\b(?:VITE|NEXT_PUBLIC|EXPO_PUBLIC|REACT_APP)_\w*(?:SECRET|SERVICE_ROLE|PRIVATE_KEY|(?:OPENAI|ANTHROPIC|OPENROUTER|REPLICATE|GEMINI)_(?:API_)?(?:KEY|TOKEN))')
RISKS = {'chave': 'Tem uma chave secreta escrita no código. Quem tiver acesso ao código consegue usar.', 'junto': 'Uma chave secreta vai junto com o app. Qualquer pessoa que abrir o app consegue copiar.'}
PERSONAL = re.compile(r'(^|_)(e?mail|phone|telefone|celular|whatsapp|cpf|rg|cnpj|address|endereco|birth\w*|nascimento|password\w*|senha|token|secret)($|_)', re.I)


def risks(text):
    def master(part):
        try: return b'service_role' in base64.urlsafe_b64decode(part + '=' * (-len(part) % 4))
        except ValueError: return False
    return [k for k, there in (('chave', KEYS.search(text) or any(map(master, TOKEN.findall(text)))), ('junto', SHIPPED.search(COMMENT_LINE.sub('', text)))) if there]


def open_doors(x, row, tell):
    """In plain words, what the migrations leave open to who should not have it."""
    if row.get('incerta') or x.get('interna'): return []
    shut = x.get('fechado') or {}
    if row.get('protegida') is False:
        return [] if all('select' in shut.get(r, ()) for r in ('anon', 'authenticated')) else [tell('A proteção desta tabela está desligada. Quem tiver o endereço do banco, que vai junto com o app, lê e muda tudo.')]
    if row.get('protegida') is None and row['tipo'] == 'tabela': return []
    free, out = {(v, who) for v, who, cond, _ in row['regras'] if not cond}, []
    for who, say in (('todos', 'Qualquer pessoa, mesmo sem conta, pode %s.'), ('conta', 'Qualquer pessoa com conta pode %s o que é dos outros.')):
        can = [tell(w) for v, w in (('update', 'mudar'), ('delete', 'apagar')) if (v, who) in free]
        if can: out.append(tell(say) % tell(' e ').join(can)); break
    if ('select', 'todos') in free and any(PERSONAL.search(c) for c in x.get('colunas', ())): out.append(tell('Qualquer pessoa, mesmo sem conta, consegue ler, e aqui há dados pessoais.'))
    return out


GOES = re.compile(r'''(?:\b(?:navigate|redirect|push|replace|assign)\(\s*|\b(?:to|href|pathname|route|link)\s*[=:]\s*\{?\s*)["'`](/[^"'`\n?#]*)''')
ROUTE_TAG = re.compile(r'<(/?)Route(?=[\s>/])')
ROUTE_ROW = re.compile(r'''\bpath\s*:\s*["'`]([^"'`]*)["'`]''')
SHOWS = re.compile(r'''<([A-Z]\w*)|\b(?:component|Component|element)\s*[:=]\s*\{?\s*([A-Z]\w*)|import\(\s*["']([^"']+)''')


def routes(text):
    """[address, what it shows] for each route written in this file, as JSX or as a list."""
    out, base = [], []
    names = lambda x: [a or b or c for a, b, c in SHOWS.findall(x)]
    under = lambda path: path if path[:1] == '/' else (base[-1] if base else '').rstrip('/') + '/' + path
    for m in ROUTE_TAG.finditer(text):
        if m.group(1): base and base.pop(); continue
        tag = text[m.start():close(text, m.start(), True)]
        path = re.search(r'''\bpath=\{?["']([^"']*)''', tag)
        full = under(path.group(1)) if path else base[-1] if base else '/'
        if path or re.search(r'\bindex\b', tag[:40]): out.append([full, names(tag[6:])])
        if tag[-2:] != '/>': base.append(full)
    rows = list(ROUTE_ROW.finditer(text)) if re.search(r'createBrowserRouter|createRouter|useRoutes|RouteObject|RouteRecordRaw|Routes?\b.{0,40}=\s*\[', text) else []
    for m, after in zip(rows, rows[1:] + [None]): out.append([under(m.group(1)), names(text[m.end():after.start() if after else m.end() + 400])])
    return [r for r in out if r[1]][:200]


def table():
    return {'colunas': [], 'regras': {}, 'gatilhos': {}, 'protegida': False, 'fechado': {}}


def access(x):
    """[verb, who, has a condition, rule name] as they add up: a rule only counts where the role may touch the table at all."""
    out, limits = [], [r for r in x['regras'].values() if r[3]]
    for name, (verb, who, cond, limit) in x['regras'].items():
        if limit: continue
        for v in ('select', 'insert', 'update', 'delete') if verb == 'all' else (verb,):
            w, on = who, [r for r in limits if r[0] in ('all', v)]
            if w == 'todos' and v in x['fechado'].get('anon', ()): w = 'conta'
            if w == 'conta' and v in x['fechado'].get('authenticated', ()) or any(r[3] == 'fecha' for r in on): w = 'servidor'
            out.append([v, w, cond or bool(on), name])
    return out


def when(spec, tell):
    """A cron schedule in words; the odd ones are shown as written."""
    f = spec.split()
    if re.fullmatch(r'\d+ seconds?', spec): return tell('A cada %s segundos') % f[0]
    if len(f) != 5: return spec
    m, h, day, month, week = f
    if f == ['*'] * 5: return tell('A cada minuto')
    if m[:2] == '*/' and f[1:] == ['*'] * 4: return tell('A cada %s minutos') % m[2:]
    if m.isdigit() and h == '*' and day == month == week == '*': return tell('De hora em hora')
    if m.isdigit() and h[:2] == '*/' and day == month == week == '*': return tell('A cada %s horas') % h[2:]
    if m.isdigit() and h.isdigit() and month == '*':
        at = tell('às %02d:%02d (horário UTC)') % (int(h), int(m))
        if day == week == '*': return tell('Todo dia ') + at
        if day == '*' and week in list('01234567'): return '%s, %s' % (tell(('Domingo', 'Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo')[int(week)]), at)
        if day.isdigit() and week == '*': return tell('Todo dia %s do mês, %s') % (day, at)
    return tell('Horário: ') + spec


def role(path, native=()):
    top = path.split('/')[0]
    if ASSET.search(path): return 'arquivo'
    if re.search(r'(^|/)\.(?!github/|gitlab|circleci/)[^/]+/', path): return 'config'
    if TEST.search(path): return 'teste'
    if path.endswith(('.md', '.mdx', '.txt')) or top == 'docs': return 'texto'
    if top in ('android', 'ios') and top not in native: return top
    if DATA.search(path): return 'migracao'
    if DELIVERY.search(path): return 'entrega'
    if not CODE.search(path): return 'config'
    if SERVER.search(path): return 'servidor'
    if '/' not in path and re.search(r'\.config\.|rc\.', path): return 'config'
    return 'tela' if SCREEN.search(path) and not path.endswith('/index.ts') else 'codigo'  # that one only lists the others


def read_file(root, path, old=None):
    """(path, (facts, mtime, size)); what is already known is returned as it is when the file did not change."""
    full = Path(root) / path
    try: st = full.lstat()
    except OSError: return None  # listed by git but deleted on disk
    if not stat.S_ISREG(st.st_mode): return None
    if old and old[1] == st.st_mtime and old[2] == st.st_size: return path, old
    text = ''
    if not SECRET.search(path) and not ASSET.search(path) and st.st_size <= MAX_BYTES and not path.endswith(('.lock', 'lock.json', 'lock.yaml', '.min.js')):
        try: text = full.read_text('utf-8', 'ignore')
        except OSError: pass
    found = facts(path, text)
    if full.suffix.lower()[1:] in PICTURE: found['medida'] = dimensions(full)
    return path, (found, st.st_mtime, st.st_size)


def read_files(root, paths):
    return dict(r for r in (read_file(root, p) for p in paths) if r)


def key_of(root): return hashlib.sha256(str(root).encode()).hexdigest()[:16]


class Project:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir(): raise SystemExit('Pasta não encontrada: %s' % root)
        self.key = key_of(self.root)
        self.notes_path = HOME / self.key / 'notas.json'
        self.cache, self.built = self._remembered(), (None, None)
        self.lock = threading.Lock()

    def notes(self):
        try: return json.loads(self.notes_path.read_text('utf-8'))
        except (OSError, ValueError): return {}

    def photos(self):
        try: return json.loads((self.notes_path.parent / 'fotos' / 'fotos.json').read_text('utf-8'))
        except (OSError, ValueError): return {}

    def asks(self):
        """What the person asked Claude for, newest first, without the requests that changed nothing."""
        out = []
        for p in sorted((self.notes_path.parent / 'pedidos').glob('*.json'), reverse=True):
            x = recall(p)
            if x and (not x['fim'] or changed(x)): out.append({'id': p.stem, **x, 'calou': None if x['fim'] else silent(x)})
        return out

    def _remembered(self):
        """What was read the last time this project was opened, if this same version read it."""
        try: saved = json.loads((HOME / self.key / 'leitura.json').read_text('utf-8'))
        except (OSError, ValueError): return {}
        return {p: tuple(x) for p, x in saved['arquivos'].items()} if saved.get('versao') == VERSION else {}

    def read(self):
        """{path: (facts, mtime)} for every project file; unchanged files are not read again."""
        names = list_files(self.root)
        new = [p for p in names if p not in self.cache]
        if len(new) > 200:  # a first read is all processor work: share it between the cores
            try:
                with ProcessPoolExecutor(min(6, os.cpu_count() or 2)) as pool:
                    size = len(new) // 48 + 1
                    for part in pool.map(read_files, [str(self.root)] * 48, [new[i * size:(i + 1) * size] for i in range(48)]): self.cache.update(part)
            except (OSError, RuntimeError): pass  # no other processes allowed here: the lines below read what is missing, slower
        with ThreadPoolExecutor(16) as pool:  # the wait is the disk, not the processor
            fresh = dict(r for r in pool.map(lambda p: read_file(self.root, p, self.cache.get(p)), names) if r)
        self.cache = fresh
        if len(new) > 20:
            path = HOME / self.key / 'leitura.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.%d.tmp' % os.getpid())
            tmp.write_text(json.dumps({'versao': VERSION, 'arquivos': fresh}, ensure_ascii=False, separators=(',', ':')), 'utf-8')
            os.replace(tmp, path)
        return fresh

    def aliases(self, paths):
        """tsconfig path aliases ("@/*" -> "src/*"); the common one is assumed when none is declared."""
        out = []
        for p in ('tsconfig.json', 'tsconfig.app.json', 'jsconfig.json'):
            if p not in paths: continue
            text = (self.root / p).read_text('utf-8', 'ignore')
            for a, b in re.findall(r'"([^"\s]+)/\*"\s*:\s*\[\s*"(?:\./)?([^"]*?)/?\*"', text):
                out.append((a + '/', b + '/' if b else ''))
        return out or [('@/', 'src/' if any(p.startswith('src/') for p in paths) else '')]

    def build(self):
        with self.lock:
            read = self.read()
        notes, photos, self.asked = self.notes(), self.photos(), self.asks()
        stamp = (hash(tuple((p, x[1], x[2]) for p, x in read.items())), json.dumps([notes, photos, self.asked], sort_keys=True))
        if self.built[0] != stamp: self.built = (stamp, self._build(read, notes, photos))
        return self.built[1]

    def _build(self, read, notes, photos):
        paths = set(read)
        # A small android/ or ios/ folder is the shell around a web app; a big one is the app itself.
        native = {d for d in ('android', 'ios') if sum(p.startswith(d + '/') and bool(re.search(r'\.(kt|java|swift)$', p)) and not TEST.search(p) for p in paths) > 25}
        self.native, roles = native, {p: role(p, native) for p in paths}
        for p in paths:  # Expo Router: every file under app/ is a screen, except layouts and +special ones
            m = re.match(r'((?:.*/)?app/)(?:.*/)?[^/_+][^/]*\.[jt]sx$', p)
            if m and roles[p] == 'codigo' and any(m.group(1) + '_layout.' + e in paths for e in ('tsx', 'jsx')): roles[p] = 'tela'
        for p in paths:  # pages/Chat/Header.tsx beside pages/Chat.tsx is a piece of that screen
            m = re.match(r'(.*/[A-Z]\w*)/[^/]+(\.\w+)$', p)
            if m and roles[p] == 'tela' and roles.get(m.group(1) + m.group(2)) == 'tela': roles[p] = 'codigo'
        # A folder with its own package.json beside a complete app (a video, a demo) is not part of that app.
        side = tuple(os.path.dirname(p) + '/' for p in paths if p.endswith('/package.json'))
        if side and 'package.json' in paths and 'pnpm-workspace.yaml' not in paths and any(r == 'tela' and not p.startswith(side) for p, r in roles.items()) \
                and '"workspaces"' not in (self.root / 'package.json').read_text('utf-8', 'ignore'):
            for p in paths:
                if p.startswith(side) and roles[p] in ('tela', 'codigo'): roles[p] = 'apoio'
        for p in notes.get('telas') or []:  # a step or tab kept as a component is a screen for who uses the app
            if roles.get(p) == 'codigo': roles[p] = 'tela'
        links = self._links(read, paths, roles)
        return self._blocks(read, roles, links, notes, photos)

    def _links(self, read, paths, roles):
        """Set of (from, to): files, 't:<table>', 'x:<service>'. Tests and docs do not draw links."""
        aliases, links = self.aliases(paths), set()
        self.alias = aliases
        by_module = {}
        for p in paths:
            if p.endswith('.py'):
                mod = re.sub(r'(/__init__)?\.py$', '', p).split('/')
                for i in range(len(mod)): by_module.setdefault('.'.join(mod[i:]), p)
        functions = {}
        for p in sorted(paths):
            m = re.match(r'(?:.*/)?(?:supabase|netlify)/functions/([^/]+)/', p)
            if m and (m.group(1) not in functions or '/index.' in p): functions[m.group(1)] = p
        owner = {}
        for p in paths:
            if 'types' in read[p][0] and roles[p] != 'teste':
                for n, _ in read[p][0]['syms']: owner[n] = None if n in owner else p  # ambiguous names link nothing
        self.tested, self.db, self.links, self.drawn = {}, self._database(read), links, {}
        for p in paths:
            if roles[p] != 'teste':
                for n in read[p][0].get('desenha', ()): self.drawn.setdefault(n, []).append(p)
        self.tables = self.db['tabela']
        rules = self.db['funcao']
        for p, (f, _, _) in read.items():
            if roles[p] not in ('tela', 'codigo', 'servidor', 'teste', 'apoio'): continue
            hits = {self._resolve_js(p, i, aliases, paths) if JS.search(p) else self._resolve_py(p, i, by_module) for i in f['imports']}
            hits = (hits | {owner.get(t) for t in f.get('types', ())}) - {None, p}
            if roles[p] == 'teste':
                for h in hits: self.tested[h] = self.tested.get(h, 0) + 1
                continue
            links |= {(p, h) for h in hits}
            for name in f['calls']:
                if name in functions: links.add((p, functions[name]))
            for api in f['apis']:
                for base in ('app/api/%s/route', 'src/app/api/%s/route', 'pages/api/%s', 'src/pages/api/%s', 'api/%s'):
                    hit = next((base % api + e for e in ('.ts', '.js', '.tsx') if base % api + e in paths), None)
                    if hit: links.add((p, hit)); break
            for t in f['tables']:
                self.tables.setdefault(t, table())
                links.add((p, 't:' + t))
            links |= {(p, 'q:' + q) for q in f.get('rpc', ()) if q in rules} | {(p, 'b:' + b) for b in f.get('buckets', ()) if self.db['pasta'].setdefault(b, table())}
            links |= {(p, 't:' + t) for t in f.get('sql', ()) if t in self.tables and roles[p] == 'servidor'}
            links |= {(p, 'x:' + s) for s in f['services']}
        for n, q in rules.items():
            links |= {('q:' + n, 't:' + t) for t in q['tabelas'] if t in self.tables} | {('q:' + n, 'q:' + x) for x in q['chama'] if x in rules and x != n}
        for n, t in self.tables.items(): links |= {('t:' + n, 'q:' + g[1]) for g in t['gatilhos'].values() if g[1] in rules}
        for n, a in self.db['agenda'].items():
            if a['regra'] in rules: links.add(('c:' + n, 'q:' + a['regra']))
            if a['funcao'] in functions: links.add(('c:' + n, functions[a['funcao']]))
        return links

    def _routes(self, read, roles):
        """({screen: its address}, {(file, screen its buttons open)})."""
        screens, at, told = [p for p in read if roles[p] == 'tela'], {}, {}
        for p, (f, _, _) in read.items():
            for address, names in f.get('rotas', ()) if roles[p] in ('tela', 'codigo') else ():
                for n in names:
                    there = self._resolve_js(p, f.get('outronome', {}).get(n, n), self.alias, read)
                    for s in [there] if there and n not in read[there][0].get('passa', ()) else self.drawn.get(n, []):  # an index file only passes screens along
                        if roles[s] == 'tela':
                            told.setdefault(s, set()).add(p)
                            if address not in at.setdefault(s, []): at[s].append(address)
        package = lambda p: p.split('/')[:2 if p.startswith(('apps/', 'packages/')) else 1]
        written = [package(p) for p, (f, _, _) in read.items() if f.get('rotas')]
        for p in screens:  # Next, Expo, Nuxt and SvelteKit: the folder is the address, unless the code writes them down
            m = re.match(r'(?:.*/)?(?:app|pages|routes)/(.+)\.\w+$', p)
            if m and JS.search(p) and package(p) not in written:
                parts = [':x' if x[0] == '[' else x for x in m.group(1).split('/') if x[0] != '(']
                if parts and parts[-1] in ('index', 'page', '+page'): parts.pop()
                at[p] = ['/' + '/'.join(parts)]
        shape = lambda a: tuple(':' if x[0] == ':' else x for x in a.split('/') if x)
        by = {}
        for s, addresses in at.items():
            for a in addresses: by.setdefault(shape(a), []).append(s)
        def lands(p, a):  # the site and the app may share an address: stay on the side that knows this screen
            there = by.get(shape(a), by.get(shape(a)[:-1] + (':',), []))
            return [s for s in there if told.get(s, set()) & told.get(p, set())] or there
        moves = {(p, s) for p, (f, _, _) in read.items() if roles[p] in ('tela', 'codigo') for a in f.get('idas', ()) for s in lands(p, a) if s != p}
        return at, moves

    @staticmethod
    def _database(read):
        """The database as the migrations leave it: later ones win (they are named by date), drops really drop."""
        db = {'tabela': {}, 'funcao': {}, 'agenda': {}, 'pasta': {}}
        places = lambda name: [db['tabela'].get(name.lower())] if name.lower() != 'objects' else list(db['pasta'].values())
        sql = [p for p in sorted(read) if 'db' in read[p][0]]
        loose = sorted(sql, key=lambda p: not any(e[0] == 'tabela' for e in read[p][0]['db']))  # tables before the rules about them
        for p in [p for p in sql if re.search(r'(^|/)(migrations|migrate|alembic)/', p)] or loose:  # loose .sql files are copies when there are migrations
            for k, n, *a in read[p][0]['db']:
                if k == 'concede':
                    for t in (db['tabela'].get(x) for x in a[1] or list(db['tabela'])):
                        for who in a[2] if t else ():
                            t['fechado'][who] = sorted(set(t['fechado'].get(who, ())) | set(a[0]) if n else set(t['fechado'].get(who, ())) - set(a[0]))
                    continue
                if k == 'muda-pasta':
                    for b in a[0] or list(db['pasta']):
                        if b in db['pasta']: db['pasta'][b].update(publica=n, origem=p)
                    continue
                if k in ('limpa', 'incerto'):
                    for t in (db['tabela'].get(x.lower()) for x in ([n] if k == 'limpa' else n or list(db['tabela']))):
                        if t: t.update({'regras': {}} if k == 'limpa' else {'incerta': True}, origem=p)
                    continue
                n = n if k in ('agenda', 'sem-agenda', 'pasta', 'regra', 'muda-regra', 'sem-regra', 'gatilho', 'sem-gatilho') else n.lower()
                if k in ('tabela', 'colunas'):
                    t = db['tabela'].setdefault(n, table()); t['colunas'] = list(dict.fromkeys(t['colunas'] + a[0])); t['origem'] = p
                    if k == 'tabela': t.pop('interna', None)
                elif k == 'tabela-interna' and n in db['tabela']: db['tabela'][n]['interna'] = True
                elif k == 'sem-tabela': db['tabela'].pop(n, None)
                elif k == 'renomeia' and n in db['tabela']: db['tabela'][a[0].lower()] = db['tabela'].pop(n)
                elif k == 'protege' and n in db['tabela']: db['tabela'][n].update(protegida=a[0].lower() == 'enable', origem=p)
                elif k == 'funcao': db['funcao'][n] = {'tabelas': a[0], 'chama': a[1], 'origem': p}
                elif k == 'sem-funcao': db['funcao'].pop(n, None)
                elif k == 'agenda': db['agenda'][n] = {'quando': a[0], 'funcao': a[1], 'regra': a[2].lower(), 'origem': p}
                elif k == 'sem-agenda': db['agenda'].pop(n, None)
                elif k == 'pasta': db['pasta'].setdefault(n, {**table(), 'publica': a[0], 'origem': p})
                elif k in ('regra', 'gatilho'):
                    for where in [db['pasta'].get(b) for b in a[4]] if k == 'regra' and a[4] else places(a[0]):
                        if where: where['regras' if k == 'regra' else 'gatilhos'][n] = [*a[1:4], a[5]] if k == 'regra' else [a[1], a[2].lower()]; where['origem'] = p
                elif k == 'muda-regra':
                    for where in places(a[0]):
                        rule = where and where['regras'].pop(n, None)
                        if rule: where['regras'][a[3] or n] = [rule[0], a[1] or rule[1], rule[2] if a[2] is None else a[2], rule[3]]; where['origem'] = p
                elif k in ('sem-regra', 'sem-gatilho'):
                    for where in places(a[0]):
                        if where: where['regras' if k == 'sem-regra' else 'gatilhos'].pop(n, None)
        for p in read:
            for t, cols in read[p][0]['defines'].items(): db['tabela'].setdefault(t, table())['colunas'] = cols
        return db

    @staticmethod
    def _resolve_js(path, imp, aliases, paths):
        base = None
        if imp.startswith('.'): base = os.path.normpath(os.path.join(os.path.dirname(path), imp))
        else:
            for a, b in aliases:
                if imp.startswith(a): base = b + imp[len(a):]; break
        if base is None: return None
        stem = re.sub(r'\.jsx?$', '', base)
        for c in (base, *(stem + e for e in ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.vue', '.svelte', '/index.ts', '/index.tsx', '/index.js', '/index.jsx'))):
            if c in paths: return c
        return None

    @staticmethod
    def _resolve_py(path, imp, by_module):
        dots = len(imp) - len(imp.lstrip('.'))
        if dots:
            here = path.split('/')[:-dots]
            imp = '.'.join(here + [imp.lstrip('.')]) if imp.lstrip('.') else '.'.join(here)
        while imp:
            if imp in by_module and ('.' in imp or '/' not in by_module[imp] or dots or by_module[imp].endswith('/' + imp + '/__init__.py')
                                     or os.path.dirname(by_module[imp]) == os.path.dirname(path)): return by_module[imp]
            imp = imp.rpartition('.')[0]
        return None

    def _sketch(self, read, screen):
        """What a screen shows, opening the components it is made of."""
        def rows(p, name, deep):
            own = read[p][0].get('desenha') or {}
            for r in own.get(name, ()):
                if r[0] != '>' and (r[1] or len(r) < 4): yield list(r); continue
                child = r[1] if r[0] == '>' else r[3]
                there = self._resolve_js(p, read[p][0].get('outronome', {}).get(child, ''), self.alias, read)
                if there and read[there][0].get('tela'): child, homes = read[there][0]['tela'], [there]
                else: homes = [p] if child in own else self.drawn.get(child, [])
                if len(homes) > 1: homes = [h for h in homes if (p, h) in self.links] or [max(homes, key=lambda h: len(os.path.commonpath([p, h])))]  # else the nearest
                if len(homes) != 1 or deep > 3 or child == name or '/ui/' in homes[0]:
                    if r[0] != '>': yield list(r)
                    continue
                found = list(rows(homes[0], child, deep + 1))
                if r[0] != '>':  # its kind is known by the name; only the words are inside
                    want = {'botao': ('botao', 'texto'), 'campo': ('campo', 'rotulo')}.get(r[0], ('titulo', 'texto'))
                    yield [r[0], next((x[1] for k in want for x in found if x[0] == k and x[1] and '\1' not in x[1]), ''), r[2]]; continue
                for x in found:
                    if x[1][:1] == '\1': x[1] = r[2].get(x[1][1:-1], '')
                    if x[0] == 'texto' and '\0' in r[2]: x[0] = 'titulo'
                yield from found
        return settle(list(rows(screen, read[screen][0].get('tela'), 0)))

    def _areas(self, app, links, notes):
        """{path: area name}. Named areas claim their files; what only one area uses joins it; the rest is shared."""
        areas = notes.get('areas') or []
        if not areas:
            # Split the biggest folder until no single one hides half of the project.
            groups, whole = {(): list(app)}, set()
            while len(whole) < len(groups):
                g = max((x for x in groups if x not in whole), key=lambda x: len(groups[x]))
                if len(groups) >= 4 and len(groups[g]) * 2 < len(app): break
                sub = {}
                for p in groups[g]: sub.setdefault(tuple(p.split('/')[:-1][:len(g) + 1]), []).append(p)
                if g in sub: whole.add(g)
                if set(sub) != {g}: del groups[g]; groups.update(sub)
            out = {}
            for g, paths in groups.items():
                name = next((x.strip('()[]') for x in reversed(g) if x not in ('src', 'app', 'apps', 'packages', 'main', 'java', 'kotlin', 'com')), g[-1] if g and g[-1] == 'app' else 'Entrada')
                for p in paths: out[p] = FOLDER_NAMES.get(name.lower(), name[:1].upper() + name[1:])
            size = {}
            for a in out.values(): size[a] = size.get(a, 0) + 1
            keep = set(sorted(size, key=lambda a: -size[a])[:11])
            return {p: a if a in keep else 'Outras partes' for p, a in out.items()}
        seed = {}
        for a in areas:
            for pattern in a.get('arquivos') or []:
                for p in app:
                    if p == pattern or p.startswith(pattern.rstrip('/') + '/'): seed.setdefault(p, a['nome'])
        reach, uses = {}, {}
        for s, t in links: uses.setdefault(s, []).append(t)
        for a in areas:
            todo, seen = [p for p, n in seed.items() if n == a['nome']], set()
            while todo:
                p = todo.pop()
                for t in uses.get(p, ()):
                    if t in app and t not in seen and t not in seed:
                        seen.add(t); todo.append(t); reach.setdefault(t, set()).add(a['nome'])
        return {p: seed.get(p) or (next(iter(reach[p])) if len(reach.get(p, ())) == 1 else 'Base compartilhada') for p in app}

    def _face(self, read, roles):
        """(own colour, icon, opens dark) as the code declares them."""
        homes = {os.path.dirname(p) for p in read if p.endswith(('/package.json', '/index.html')) and not p.endswith('public/index.html')}
        nest = lambda p: max((h for h in homes if p.startswith(h + '/')), key=len, default='')
        count = {}
        for p in read:
            if roles[p] == 'tela': count[nest(p)] = count.get(nest(p), 0) + 1
        most = max(count.values(), default=0)
        # A site, a preview or a report beside the app only speaks for it when the app itself says nothing.
        far = lambda p: 4 * bool(re.search(r'(^|/)(\.[^/]+|docs?|artifacts|output|tests?|e2e|examples?|videos?)/', p) or nest(p) and count.get(nest(p), 0) < most)
        said, used = {}, {}  # between equals, the colour declared in more files, then the one most used
        for p in read:
            if not far(p):
                for c in {c for _, c in read[p][0].get('cores', ())}: said[c] = said.get(c, 0) + 1
                for c, n in read[p][0].get('tons', {}).items(): used[c] = used.get(c, 0) + n
        tints = [(w + far(p), -said.get(c, 0), -used.get(c, 0), p.count('/'), p, n, c) for p in read for n, (w, c) in enumerate(read[p][0].get('cores', ()))]
        ground = [(w + far(p), p.count('/'), p, n, d) for p in read for n, (w, d) in enumerate(read[p][0].get('fundo', ()))]
        icons = []
        for p in read:
            size, rank = read[p][0].get('medida'), next((n for n, rx in enumerate(ICON) if rx.search(p)), None)
            if rank is None or not size or min(size) < 24 or read[p][2] > 2_000_000: continue
            if not (.95 < size[0] / size[1] < 1.05 or rank == 6 and .7 < size[0] / size[1] < 1.4): continue
            icons.append((rank + far(p), not (p.endswith('.svg') or 120 <= size[0] <= 1024), len(p), p))
        stock = lambda p: read[p][2] < 60_000 and hashlib.sha256((self.root / p).read_bytes()).hexdigest() in STOCK_ICONS
        return min(tints)[-1] if tints else None, next((x[-1] for x in sorted(icons) if not stock(x[-1])), None), bool(ground and min(ground)[-1])

    def _blocks(self, read, roles, links, notes, photos):
        said, called = notes.get('frases') or {}, notes.get('nomes') or {}
        blocks, home, order = {}, {}, []
        lang = 'en' if notes.get('idioma') == 'en' else 'pt'
        tell = lambda x: EN.get(x, x) if lang == 'en' else x  # only for what the map says by itself: the notes stay as written, and so do the ids
        # A clone or checkout gives every file the same date; only what is newer than that has changed.
        times = sorted(x[1] for x in read.values())
        p10, p90 = (times[int(len(times) * q)] for q in (.1, .9)) if times else (0, 0)
        cloned = p90 + 30 if len(times) > 20 and p90 - p10 < 120 else 0

        def block(bid, band, title, text='', **kw):
            if bid not in blocks:
                blocks[bid] = {'id': bid, 'faixa': band, 'nome': called.get(bid) or title, 'frase': said.get(bid) or text, 'itens': [], **kw}; order.append(bid)
            return blocks[bid]

        def item(b, iid, title, files=(), **kw):
            f = [read[p] for p in files]
            row = {'id': iid, 'nome': title, 'arquivos': list(files), 'linhas': sum(x[0]['loc'] for x in f),
                   'partes': [[n, l] for x in f for n, l in x[0]['syms']][:60], **kw}
            given = next((called[x] for x in (iid, *files) if x in called), None)
            if given: row['nome'], row['bruto'] = given, title
            row['frase'] = kw.get('frase') or next((said[p] for p in files if p in said), '')
            if f and max(x[1] for x in f) > cloned: row['mexido'] = int(max(x[1] for x in f))
            risks = sorted({r for x in f for r in x[0].get('riscos', ())}) if kw.get('tipo') not in ('teste', 'texto', 'apoio') else ()
            if risks: row['alertas'] = [tell(RISKS[r]) for r in risks]
            if files and self.tested.get(files[0]): row['testes'] = max(self.tested.get(p, 0) for p in files)
            blocks[b]['itens'].append(row)
            for p in files: home[p] = iid

        by = {}
        for p in sorted(read): by.setdefault(roles[p], []).append(p)
        def label(p):
            parts = p.split('/')
            name = parts[-1] if parts[-1].startswith('.') else re.sub(r'\.\w+$', '', parts[-1])
            if name in ('index', 'page', 'route', '__init__', '_layout') or name[0] == '[':  # the folder says more than these do
                return next((x for x in reversed(parts[:-1]) if x[0] not in '[('), name)
            return name

        web = [p for p in read if p in ('index.html', 'public/index.html', 'next.config.js', 'next.config.ts', 'next.config.mjs')]
        if web: block('p:web', 'quem', 'Web', tell('No navegador')); [item('p:web', 'f:' + p, label(p), [p], tipo='config') for p in web]
        for plat, name, text in (('android', 'Android', 'App para celulares Android'), ('ios', 'iOS', 'App para iPhone')):
            if by.get(plat):
                block('p:' + plat, 'quem', name, tell(text))
                for p in by[plat]: item('p:' + plat, 'f:' + p, label(p), [p], tipo='codigo')

        app = set(by.get('tela', [])) | set(by.get('codigo', []))
        area = self._areas(app, links, notes)
        text = {a['nome']: a for a in notes.get('areas') or []}
        names = list(text) + sorted(set(area.values()) - set(text), key=lambda n: (n in ('Base compartilhada', 'Outras partes'), -sum(v == n for v in area.values())))
        flat = any(re.search(r'(^|/)app/_layout\.[jt]sx$', p) for p in read)
        phone = flat or any(re.search(r'(^|/)(android|ios|iOS)/|(^|/)(capacitor\.config\.\w+|pubspec\.yaml|AndroidManifest\.xml)$', p) for p in read)
        shots = notes.get('imagens') or {}
        for n in names:
            listed = (text.get(n) or {}).get('arquivos') or []  # the notes list the screens in the order they are used
            members = sorted((p for p in app if area[p] == n), key=lambda p: (roles[p] != 'tela', next((k for k, x in enumerate(listed) if p == x or p.startswith(x.rstrip('/') + '/')), 999), p))
            if not members: continue
            block('a:' + n, 'app', n if n in text else tell(n), (text.get(n) or {}).get('frase') or tell('Peças usadas por mais de uma área' if n == 'Base compartilhada' else ''))
            screens, said_here = [p for p in members if roles[p] == 'tela'], text.get(n) or {}
            office = 2 * sum(bool(re.search(r'(^|/)(admin|painel|dashboard|backoffice)/', p, re.I)) for p in screens) > len(screens)
            blocks['a:' + n].update(curta=said_here.get('curta') or '', aparelho=said_here.get('aparelho') or ('navegador' if office or not phone else 'celular'))
            # shortcut: only the screen's own file tells an old photo, follow its imports if that misses real changes.
            taken = lambda p: {'foto': {'nome': photos[p]['nome'], 'dia': photos[p]['dia'], 'exemplo': photos[p]['exemplo'], 'quando': photos[p].get('quando', 0), **({'antes': photos[p]['antes']} if 'antes' in photos[p] else {}), 'mudou': photos[p]['codigo'] != digest(self.root / p)}} if p in photos else {}
            for p in members: item('a:' + n, 'f:' + p, label(p), [p], tipo=roles[p], **({'ui': self._sketch(read, p), **({'imagem': shots[p]} if read.get(shots.get(p), ({},))[0].get('medida') else {}), **taken(p)} if roles[p] == 'tela' else {}))

        groups = {}
        for p in by.get('servidor', []):
            m = re.match(r'((?:.*/)?(?:supabase|netlify)/functions)/([^/]+)/', p)
            groups.setdefault(m.group(1) if m else '/'.join(p.split('/')[:-1][:2]) or 'servidor', {}).setdefault(m.group(2) if m else p, []).append(p)
        for g, items in sorted(groups.items(), key=lambda x: -len(x[1])):
            fn = g.endswith('functions')
            block('s:' + g, 'servidor', tell('Funções no servidor' if fn else FOLDER_NAMES.get(g.split('/')[-1], re.sub(r'[-_]+', ' ', g.split('/')[-1]).capitalize())), tell('Regras que rodam fora do aparelho' if fn else ''))
            for k, files in sorted(items.items()): item('s:' + g, 'f:' + files[0], k if fn else label(k), files, tipo='servidor')

        use, born = {}, {}
        for s, t in links: use[t] = use.get(t, 0) + 1
        # Rules only matter where the app talks to the database by itself, as Supabase apps do.
        direct = 'x:supabase' in {t for _, t in links} and any(t[:2] == 't:' and roles.get(s) in ('tela', 'codigo') for s, t in links)
        secured = direct or any(t['regras'] or t['protegida'] for t in self.tables.values())

        def stored(b, prefix, kind, rows, **more):
            """Items that live in the database: they come from migrations, but do not own those files."""
            for n in sorted(rows, key=lambda n: (-use.get(prefix + n, 0), n)):
                x = rows[n]
                item(b, prefix + n, n, tipo=kind, **{k: f(x) for k, f in more.items()})
                row = blocks[b]['itens'][-1]
                if x.get('origem') in read and read[x['origem']][1] > cloned: row['mexido'] = int(read[x['origem']][1])
                row['partes'] = [[c, 0] for c in x.get('colunas', ())][:60]
                alerts = open_doors(x, row, tell) if kind in ('tabela', 'pasta') else ()
                if alerts: row['alertas'] = alerts
                if x.get('origem'): born.setdefault(x['origem'], []).append(prefix + n)

        guard = {'regras': access}
        if self.db['funcao']: stored(block('s:banco', 'servidor', tell('Regras dentro do banco'), tell('Contas e checagens que o próprio banco faz'))['id'], 'q:', 'regra', self.db['funcao'])
        if self.db['agenda']: stored(block('s:agenda', 'servidor', tell('Tarefas agendadas'), tell('Rodam sozinhas, sem ninguém abrir o app'))['id'], 'c:', 'agenda', self.db['agenda'], frase=lambda x: when(x['quando'], tell))
        idle = not any(t[:2] == 't:' and s[:2] not in ('q:', 't:') for s, t in links)
        if self.tables: stored(block('d:tabelas', 'dados', tell('Banco de dados'), tell('Não encontrei tela nem servidor usando' if idle else 'O que o sistema guarda'))['id'], 't:', 'tabela', self.tables, **guard,
                               protegida=lambda x: x['protegida'] if secured and x.get('origem') else None, incerta=lambda x: bool(x.get('incerta')), gatilhos=lambda x: list(x['gatilhos'].values()))
        if self.db['pasta']: stored(block('d:arquivos', 'dados', tell('Fotos e arquivos'), tell('O que as pessoas enviam'))['id'], 'b:', 'pasta', self.db['pasta'], **guard, publica=lambda x: x.get('publica'))
        # A service that only side tools call (a video script, a test helper) is not part of the app.
        alive, todo = set(), [p for p in read if roles[p] in ('tela', 'servidor') or roles[p] == 'codigo' and re.search(r'(^|/)(main|app|index|cli|__main__|bot|server)\.\w+$', p, re.I)] + ['c:' + n for n in self.db['agenda']]
        out_of = {}
        for s, t in links: out_of.setdefault(s, []).append(t)
        while todo:
            p = todo.pop()
            if p not in alive: alive.add(p); todo += out_of.get(p, ())
        used = {t[2:] for s, t in links if t.startswith('x:')}
        svc_text = notes.get('servicos') or {}
        for i, n, t, _ in SERVICES:
            if i not in used: continue
            if 'x:' + i in alive or not alive: block('x:' + i, 'fora', tell(n), svc_text.get(i) or tell(t))
            else: block('x:' + i, 'entrega', tell(n), tell('Está no código, mas nenhuma tela nem o servidor usa'))
        for h in sorted(u for u in used if u[:2] == 'h:' and self.root.name.lower() not in u):
            words = h[2:].split('.')[:-1]
            while len(words) > 1 and words[-1] in ('com', 'gov', 'org', 'net', 'dot', 'co'): words.pop()
            if 'x:' + h in alive: block('x:' + h, 'fora', words[-1].capitalize(), svc_text.get(h) or tell('Serviço chamado pela internet, em ') + h[2:])
        for p, i, n, t in HOSTING:
            if p in read: block('x:' + i, 'fora', n, svc_text.get(i) or tell(t))

        for r, bid, n, t in (('migracao', 'e:migracoes', 'Mudanças do banco', 'Histórico de como o banco foi montado'),
                             ('teste', 'e:testes', 'Testes', 'Conferem se o sistema funciona'),
                             ('apoio', 'e:apoio', 'Projetos de apoio', 'Vídeos e ferramentas guardados junto, fora do app'),
                             ('entrega', 'e:entrega', 'Publicação e automação', 'Constrói, confere e publica o app'),
                             ('texto', 'e:textos', 'Documentação', ''), ('config', 'e:config', 'Configuração', ''),
                             ('arquivo', 'e:arquivos', 'Imagens e mídia', '')):
            left = [p for p in by.get(r, []) if p not in home]
            if left:
                block(bid, 'entrega', tell(n), tell(t))
                for p in left: item(bid, 'f:' + p, label(p), [p], tipo=r)

        ids = {i['id'] for b in blocks.values() for i in b['itens']} | set(blocks)
        end = lambda x: x if x[:2] in ('t:', 'x:', 'q:', 'c:', 'b:') else home.get(x)
        at, moves = self._routes(read, roles)
        self.addresses = at
        for b in blocks.values():
            for i in b['itens']:
                plain = next((a for a in at.get(i['arquivos'][0], ()) if ':' not in a and '*' not in a), None) if i['tipo'] == 'tela' else None
                if plain: i['rota'] = plain
        out = sorted({(end(s), end(t)) for s, t in links if end(s) in ids and end(t) in ids and end(s) != end(t)})
        tours = []
        for j in notes.get('jornadas') or []:
            steps = [{'nome': s['nome'], 'itens': list(dict.fromkeys(home.get(p, p) for p in s.get('arquivos') or [] if p in home or p in ids))} for s in j.get('passos') or []]
            steps = [s for s in steps if s['itens']]
            if steps: tours.append({'nome': j['nome'], 'passos': steps})
        # The main path: what the notes say, else where the first journey goes; short ones get the next areas with screens.
        shown = ['a:' + n for n in names if n not in ('Base compartilhada', 'Outras partes') and any(i['tipo'] == 'tela' for i in blocks.get('a:' + n, {'itens': ()})['itens'])]
        place = {i['id']: b for b in shown for i in blocks[b]['itens'] if i['tipo'] == 'tela'}
        path = ['a:' + n for n in notes.get('caminho') or [] if 'a:' + n in blocks] or [place[i] for s in (tours[0]['passos'] if tours else ()) for i in s['itens'] if i in place]
        path = list(dict.fromkeys(path))
        path = (path + [b for b in shown if b not in path][:max(0, (3 if path else 5) - len(path))])[:6]
        asks = []
        for a in self.asked[:40]:
            files = a['mudou'] + a['novo'] if a['fim'] else [p for p, x in read.items() if a['inicio'] <= x[1] <= (a['calou'] or x[1])]
            a['fim'] = a['fim'] or a['calou']
            touched = list(dict.fromkeys(i for p in files for i in (home.get(p), *born.get(p, ())) if i in ids))
            gone = [called.get(p) or label(p) for p in a['saiu'] if role(p, self.native) in ('tela', 'codigo', 'servidor')]
            if touched or gone or not a['fim']:
                asks.append({**{k: a[k] for k in ('id', 'texto', 'inicio', 'fim', 'resposta')}, 'itens': touched, 'novos': [home[p] for p in a['novo'] if home.get(p) in ids], 'saiu': gone})
        tint, icon, dark = self._face(read, roles)
        about = notes.get('resumo') or ''
        first = re.split(r'[:.](?:\s|$)', about)[0]
        return {'idioma': lang, 'nome': self.root.name, 'titulo': notes.get('titulo') or (first if len(first) <= 60 else ''), 'resumo': about, 'cor': notes.get('cor') or tint, 'escuro': notes.get('escuro', dark), 'icone': icon,
                'pasta': str(self.root), 'nomeado': bool(notes.get('areas')), 'arquivos': len(read), 'celular': flat, 'caminho': path, 'blocos': [blocks[b] for b in order], 'ligacoes': out, 'idas': sorted({(home[s], home[t]) for s, t in moves if s in home and t in home}), 'jornadas': tours, 'pedidos': asks}


def skeleton(project):
    """What Claude needs to name the areas, in as few tokens as possible: no source code."""
    m = project.build()
    lines = ['# %s (%d arquivos)' % (m['nome'], m['arquivos'])]
    for name in ('README.md', 'readme.md'):
        if (project.root / name).is_file():
            lines += ['## README (início)', (project.root / name).read_text('utf-8', 'ignore')[:1500]]; break
    screens, folders, db = [], {}, {}
    for b in m['blocos']:
        for i in b['itens']:
            if b['faixa'] not in ('app', 'servidor', 'dados'): continue
            if i['id'][1] == ':' and i['id'][0] in 'tqcb': db.setdefault(b['nome'], []).append(i['id'] + (' (%s)' % i['frase'] if i['tipo'] == 'agenda' else '')); continue
            path = i['arquivos'][0]
            stem = path.split('/')[-1].split('.')[0].lower()
            names = [n for n, _ in i['partes'] if n.lower() != stem and len(n) > 3][:3]
            entry = path if i['tipo'] == 'tela' else path.split('/')[-1]
            entry += ' (%s)' % ', '.join(names) if names else ''
            if i['tipo'] == 'tela': screens.append(entry)
            else: folders.setdefault(os.path.dirname(path) + '/', []).append(entry)
        if b['id'][:2] == 'x:': lines.append('## serviço externo: %s (%s)' % (b['nome'], b['id'][2:]))
        elif b['faixa'] == 'quem': lines.append('## plataforma: ' + b['nome'])
    if screens: lines += ['## telas'] + screens
    lines.append('## aparência encontrada no código: cor %s, tela %s, ícone %s' % (m['cor'] or 'nenhuma', 'escura' if m['escuro'] else 'clara', m['icone'] or 'nenhum'))
    shots = []
    for p, (f, _, _) in project.cache.items():
        w, h = f.get('medida') or (0, 1)
        if w >= 300 and 1.6 <= h / w <= 2.4 and not re.search(r'(^|/)(\.[^/]+|res|Assets\.xcassets)/|splash', p, re.I) and not p.endswith('.svg'):
            shots.append((not re.search(r'screen|captur|print|tela|store|marketing|mobile', p, re.I), bool(re.search(r'(^|/)(tests?|e2e|output|artifacts|qa)/|baseline|diff', p, re.I)), p.count('/'), p, '%s (%dx%d)' % (p, w, h)))
    if shots: lines += ['## capturas possíveis'] + [x[-1] for x in sorted(shots)[:40]]
    lines += ['## demais arquivos, por pasta'] + ['%s: %s' % (d, ', '.join(f)) for d, f in sorted(folders.items())]
    for n, rows in db.items(): lines += ['## %s: %s' % (n, ', '.join(rows))]
    asked = {}
    for a, b in m['ligacoes']:
        if b[:2] == 't:' and a[:2] == 'f:': asked[b[2:]] = asked.get(b[2:], 0) + 1
    main = [(t, [c for c in project.tables[t]['colunas'] if not re.search(r'(^|_)(id|at|by)$', c)][:12]) for t in sorted(asked, key=lambda t: (-asked[t], t))[:10] if t in project.tables]
    if main: lines += ['## colunas das tabelas mais usadas, para os exemplos'] + ['t:%s: %s' % (t, ', '.join(c)) for t, c in main if c]
    return '\n'.join(lines)


def gaps(project):
    """What still shows a raw code name where the person looks first, one line per kind."""
    m = project.build()
    used = {}
    for a, b in m['ligacoes']: used.setdefault(b, set()).add(a)
    out, big = {}, []
    for b in m['blocos']:
        raw = [i for i in b['itens'] if 'bruto' not in i]
        if b['faixa'] == 'app':
            if b['id'] in ('a:Base compartilhada', 'a:Outras partes'): out['telas fora de qualquer área'] = [i['arquivos'][0] for i in b['itens'] if i['tipo'] == 'tela']
            elif len(b['itens']) > 70: big.append('%s (%d)' % (b['nome'], len(b['itens'])))
            out.setdefault('telas sem nome', []).extend(i['arquivos'][0] for i in raw if i['tipo'] == 'tela')
            if b['id'] in ('a:Base compartilhada', 'a:Outras partes'): continue  # buttons and helpers: nobody looks there first
            top = sorted((i for i in b['itens'] if i['tipo'] != 'tela'), key=lambda i: -len(used.get(i['id'], ())))[:8]
            out.setdefault('peças mais usadas sem nome', []).extend(i['arquivos'][0] for i in top if 'bruto' not in i)
        elif b['faixa'] in ('servidor', 'dados'):
            called = [i for i in raw if i['id'][:2] in ('f:', 'c:', 'b:') or any(x[:2] in ('f:', 'c:') for x in used.get(i['id'], ()))]
            out.setdefault('sem nome em ' + b['nome'], []).extend(i['id'] if i['id'][0] != 'f' else i['arquivos'][0] for i in called)
    out['áreas grandes demais, divida'] = big
    notes = project.notes()
    if not notes.get('titulo'): out['título do app ("titulo")'] = ['nenhum']
    out['áreas sem frase curta ("curta")'] = [a['nome'] for a in notes.get('areas') or [] if not a.get('curta')]
    if not m['jornadas']: out['jornadas'] = ['nenhuma']
    return ['%s: %s%s' % (k, ', '.join(v[:60]), ' e mais %d' % (len(v) - 60) if len(v) > 60 else '') for k, v in out.items() if v]


def merge(old, new):
    """Add to the notes already saved: same area or journey is updated, the rest stays."""
    out = {**old, **{k: v for k, v in new.items() if not isinstance(v, (dict, list))}}
    for k, v in new.items():
        if isinstance(v, dict): out[k] = {**(old.get(k) or {}), **v}
        elif k in ('caminho', 'telas'): out[k] = v
        elif isinstance(v, list):
            rows = {x['nome']: x for x in old.get(k) or []}
            for x in v: rows[x['nome']] = {**rows.get(x['nome'], {}), **x, **({'arquivos': list(dict.fromkeys((rows.get(x['nome'], {}).get('arquivos') or []) + (x.get('arquivos') or [])))} if k == 'areas' else {})}
            out[k] = list(rows.values())
    return out


def save_notes(project, raw, add=False):
    """Validate notes against the real files and save them. Returns the problems found; raises when unusable."""
    notes, before = json.loads(raw), project.notes() if add else {}
    if add and isinstance(notes, dict):
        try: notes = merge(project.notes(), notes)
        except (KeyError, TypeError, AttributeError): raise ValueError('Cada área e cada jornada precisa de "nome".')
    if not isinstance(notes, dict) or not isinstance(notes.get('areas'), list) or not 1 <= len(notes['areas']) <= 12:
        raise ValueError('Envie um objeto com "areas": de 1 a 12 áreas.')
    paths, problems, names = set(project.read()), [], set()
    ids = {x['id'] for b in project.build()['blocos'] for x in [b, *b['itens']]}
    known = lambda x: x in paths or any(p.startswith(x.rstrip('/') + '/') for p in paths)
    for a in notes['areas']:
        if not isinstance(a, dict) or not str(a.get('nome') or '').strip() or not a.get('arquivos'): raise ValueError('Cada área precisa de "nome" e "arquivos".')
        if a['nome'] in names: raise ValueError('Área repetida: ' + a['nome'])
        names.add(a['nome'])
        problems += ['área "%s": não existe %s' % (a['nome'], x) for x in a['arquivos'] if not known(x)]
    for j in notes.get('jornadas') or []:
        for s in j.get('passos') or []:
            problems += ['jornada "%s": não existe %s' % (j.get('nome'), x) for x in s.get('arquivos') or [] if x not in paths and x not in ids]
    # What does not fit is left out and said, so the page never has to deal with it.
    def refuse(where, key, why):
        problems.append('%s%s: %s' % ('área "%s", ' % where['nome'] if where is not notes else '', key, why))
        old = before if where is notes else next((a for a in before.get('areas') or [] if a.get('nome') == where['nome']), {})
        where.pop(key)
        if key in old: where[key] = old[key]
    for key, limit, places in (('titulo', 60, [notes]), ('curta', 32, notes['areas'])):
        for where in places:
            if key in where and not (isinstance(where[key], str) and 0 < len(where[key].strip()) <= limit): refuse(where, key, 'texto de até %d caracteres, veio "%s"' % (limit, where[key]))
    for a in notes['areas']:
        if 'aparelho' in a and a['aparelho'] not in ('celular', 'navegador'): refuse(a, 'aparelho', 'use celular ou navegador')
    if 'idioma' in notes and notes['idioma'] not in ('pt', 'en'): refuse(notes, 'idioma', 'use pt ou en')
    if 'cor' in notes and not re.fullmatch(r'#[0-9a-fA-F]{6}', str(notes['cor'])): refuse(notes, 'cor', 'use #rrggbb')
    if 'escuro' in notes and not isinstance(notes['escuro'], bool): refuse(notes, 'escuro', 'use true ou false')
    if 'caminho' in notes and not (isinstance(notes['caminho'], list) and 3 <= len(notes['caminho']) <= 6 and all(isinstance(x, str) and x in names for x in notes['caminho'])): refuse(notes, 'caminho', 'de 3 a 6 nomes de áreas, na ordem')
    if 'telas' in notes:
        kinds, asked = {i['arquivos'][0]: i['tipo'] for b in project.build()['blocos'] for i in b['itens'] if i['arquivos']}, notes['telas'] if isinstance(notes['telas'], list) else []
        notes['telas'] = [p for p in asked if isinstance(p, str) and kinds.get(p) in ('codigo', 'tela')]
        problems += ['telas: %s não é uma tela do app' % p for p in asked if p not in notes['telas']]
    if 'imagens' in notes:
        shots = notes['imagens'] if isinstance(notes['imagens'], dict) else {}
        screens = {i['arquivos'][0] for b in project.build()['blocos'] for i in b['itens'] if i['tipo'] == 'tela'} | set(notes.get('telas') or [])
        bad = [k for k, v in shots.items() if k not in screens or not isinstance(v, str) or not project.cache.get(v, ({},))[0].get('medida')]
        problems += ['imagens: não existe a tela %s ou a imagem %s' % (k, shots[k]) for k in bad]
        notes['imagens'] = {k: v for k, v in shots.items() if k not in bad}
    if 'exemplos' in notes:
        given = notes['exemplos'] if isinstance(notes['exemplos'], dict) else {}
        bad = [k for k, v in given.items() if k[:1] != '/' and (k not in ids or k[:2] not in ('t:', 'q:') or k[:2] == 't:' and not (isinstance(v, list) and all(isinstance(r, dict) for r in v)))]
        problems += ['exemplos: %s precisa ser uma tabela (t:) com lista de linhas, uma regra (q:) ou um endereço do servidor (/api/...)' % k for k in bad]
        notes['exemplos'] = {k: v for k, v in given.items() if k not in bad}
    problems += ['nome: não existe %s' % x for x in notes.get('nomes') or {} if x not in paths and x not in ids]
    problems += ['frase: não existe %s' % x for x in notes.get('frases') or {} if x not in paths and x not in ids]
    project.notes_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = project.notes_path.with_suffix('.tmp')
    tmp.write_text(json.dumps(notes, ensure_ascii=False, indent=1), 'utf-8')
    os.replace(tmp, project.notes_path)
    return problems


def save_photos(project, raw, made=None, when=None, seen=None):
    """Keep a copy of each picture beside the notes, never in the project. Returns the problems found.
    made: when the site in the pictures was built; a screen changed after that is already old.
    when: the moment the pictures stand for. seen: the screens that look different now; their last picture stays as the before."""
    sent = json.loads(raw)
    asked = sent.get('telas') if isinstance(sent, dict) else None
    if not isinstance(asked, dict): raise ValueError('Envie {"exemplo": true, "telas": {"arquivo da tela": "arquivo da foto"}}.')
    screens = {i['arquivos'][0] for b in project.build()['blocos'] for i in b['itens'] if i['tipo'] == 'tela'}
    folder, kept, problems = project.notes_path.parent / 'fotos', project.photos(), []
    folder.mkdir(parents=True, exist_ok=True)
    for screen, source in asked.items():
        if source is None: kept.pop(screen, None); continue
        picture = Path(str(source)).expanduser()
        kind = picture.suffix.lower()[1:]
        if screen not in screens: problems.append('não existe a tela %s' % screen)
        elif kind not in ('webp', 'jpg', 'jpeg', 'png') or not dimensions(picture): problems.append('%s: a foto precisa ser webp, jpg ou png' % source)
        elif picture.stat().st_size > PHOTO_BYTES: problems.append('%s: passa de %d KB, reduza antes' % (source, PHOTO_BYTES // 1000))
        else:
            name = digest(picture) + '.' + kind
            (folder / name).write_bytes(picture.read_bytes())
            old = kept.get(screen)
            kept[screen] = {'nome': name, 'quando': when or time.time(), 'dia': time.strftime('%Y-%m-%d'), 'exemplo': sent.get('exemplo') is True, 'codigo': '' if made and (project.root / screen).stat().st_mtime > made else digest(project.root / screen)}
            if old:  # a picture that looks the same still belongs to the request that made it so
                same = old['nome'] == name or seen is not None and screen not in seen
                if same: kept[screen]['quando'] = old.get('quando', 0)
                before = old.get('antes') if same else {k: old.get(k) for k in ('nome', 'quando')}
                if before: kept[screen]['antes'] = before
    tmp = folder / 'fotos.tmp'
    tmp.write_text(json.dumps(kept, ensure_ascii=False, indent=1), 'utf-8')
    os.replace(tmp, folder / 'fotos.json')
    for old in folder.iterdir():
        if re.fullmatch(PHOTO, old.name) and old.name not in {x['nome'] for k in kept.values() for x in (k, k.get('antes')) if x}: old.unlink()
    return problems


# ---------- what the person asks Claude for ----------
ROBOT = re.compile(r'\s*<(task-notification|side-sessions-event|ci-monitor-event|system-reminder)\b')


NAMED = r'(?:senha|passw(?:or)?d|pwd|token|secret|chave|bearer|api[ _-]?key|[_-]key)'
HIDE = [(re.compile(x), to) for x, to in (
    (r'(?s)-----BEGIN[^-]*PRIVATE KEY-----.*?(?:-----END[^-]*-----|\Z)', '•••'),
    (r'(?:%s)[\w+/=-]*' % KEYS.pattern, '•••'),
    (r'(://[^\s:/@]*:)[^\s@]+@', r'\1•••@'),
    (r'\b(?=[\w-]*\d)(?=[\w-]*[a-z])(?=[\w-]*[A-Z])[\w-]{24,}|\b[0-9a-f]{32,}\b|(?<![\w/+])(?=\S*\d)(?=\S*[a-z])(?=\S*[A-Z])[\w/+]{40}(?![\w/+])', '•••'),
    (r'(?i)((?<![\w-])[\w-]*%s\w*["\']?\s*[:=]+\s*)(?:"[^"\n]+"|\'[^\'\n]+\'|\S{3,})' % NAMED, r'\1•••'),  # DB_PASSWORD=..., "senha": "..."
    (r'(?i)(\b%ss?\b\W{1,3}(?:[^\W\d]+\s+){0,4}?["\'(]?)(?!\S*\.(?:[jt]sx?|py|sql|css|json|md)\b)(?=\S*(?:\d|[@#$%%&*!]\w))[^\s"\']{4,}' % NAMED, r'\1•••'),  # a senha do banco é Abc@1234
    (r'(?i)(\b(?:senha|password)\s+(?:é|is|era|será)\s+)(?!\w*(?:ad|id|[óo]ri)[ao]s?\b|\w*(?:[áaíi]vel|nal|ed)\b|(?:muito|fraca|forte|curta|longa|errada|igual|a|o|de|que|para|por|s[óo]|not|too|weak|wrong|the)\b)[^\s.,;]{3,}', r'\1•••'))]


def tame(text, size):
    """Short, and without what looks like a password or a key."""
    text = re.sub(r'</?[a-z]+[_-][a-z_-]+(?: [^>]*)?>', '', text[:5000]).strip()  # the marks the app puts around what was pasted
    for rx, to in HIDE: text = rx.sub(to, text)
    return text[:size].rsplit(' ', 1)[0] + '…' if len(text) > size else text


def present(root, hurry=None):
    out = {}
    for n in list_files(root, hurry):
        try: out[n] = (Path(root) / n).lstat().st_mtime
        except OSError: pass  # git still lists it, but it is gone
    return out


def recall(path):
    """A request as it was kept; None when the file is not one."""
    try: x = json.loads(path.read_text('utf-8'))
    except (OSError, ValueError): return None
    if not isinstance(x, dict) or not isinstance(x.get('inicio'), (int, float)): return None
    number, texts, lists = x.get('fim'), ('texto', 'resposta', 'conversa'), ('mudou', 'novo', 'saiu')
    return {'inicio': x['inicio'], 'fim': number if isinstance(number, (int, float)) else None, **{k: x[k] if isinstance(x.get(k), str) else '' for k in texts}, **{k: x[k] if isinstance(x.get(k), list) else [] for k in lists}}


def changed(ask): return bool(ask['mudou'] or ask['novo'] or ask['saiu'])


def silent(ask):
    """When the conversation stopped, if it has been quiet for long: nobody tells the hooks about an Esc or a closed app."""
    try: at = max(ask['inicio'], os.stat(ask['conversa']).st_mtime)
    except OSError: at = ask['inicio']
    return at if time.time() - at > QUIET_SECONDS else None


def tally(root, ask, before, until):
    """Fill in what changed in the project since the request began."""
    # shortcut: whatever else changed the project meanwhile (another conversation, an editor) counts too; separate them if people run several at once.
    now = present(root, HURRY)
    ask.update(fim=until, novo=sorted(n for n, at in now.items() if n not in before and at <= until), saiu=sorted(before - set(now)), mudou=sorted(n for n, at in now.items() if n in before and ask['inicio'] <= at <= until))


def mapped(start):
    """The folder with a map that holds this one, without leaving the repository or the person's own folder."""
    for d in (start, *start.parents):
        if (HOME / key_of(d)).is_dir(): return d
        if (d / '.git').exists() or d == Path.home(): return None


def heard(event):
    """Called by the hooks when the person sends a request and when Claude finishes. Writes only beside the notes, and only for a project that has a map."""
    root = mapped(Path(os.environ.get('CLAUDE_PROJECT_DIR') or event['cwd']).resolve())
    if not root: return
    folder, said, now = HOME / key_of(root) / 'pedidos', event.get('prompt') or '', time.time()
    folder.mkdir(mode=0o700, exist_ok=True)
    who = re.sub(r'\W', '', str(event.get('session_id')))[:12]
    path = max(folder.glob('*-%s.json' % who), default=None)
    last = path and recall(path)
    # The names the project had when the request began live beside it, and only while it may still go on.
    try: names = set(path.with_suffix('.nomes').read_text('utf-8').split('\0')) - {''} if last else None
    except OSError: names = None

    def keep(path, text):
        path.with_suffix('.tmp').write_text(text, 'utf-8')
        os.replace(path.with_suffix('.tmp'), path)

    def drop(path): path.unlink(missing_ok=True); path.with_suffix('.nomes').unlink(missing_ok=True)
    if event['hook_event_name'] != 'UserPromptSubmit':  # it finished, or an error ended it
        if names is None: return
        tally(root, last, names, now)
        last['resposta'] = tame(event.get('last_assistant_message') or '', 700) or last['resposta']
        keep(path, json.dumps(last, ensure_ascii=False))
        if (last['mudou'] or last['novo']) and running(key_of(root)):  # someone is looking at the map: take the new pictures too
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '_refazer', str(root), str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    elif ROBOT.match(said):  # Claude goes on with the same request
        if names is not None: keep(path, json.dumps({**last, 'fim': None}, ensure_ascii=False))
    else:
        if names is not None:
            if not last['fim']: tally(root, last, names, silent(last) or now); keep(path, json.dumps(last, ensure_ascii=False))  # it was interrupted, and nobody told the end
            path.with_suffix('.nomes').unlink()
            if not changed(last): drop(path)
        new = folder / ('%d-%s.json' % (now * 1000, who))
        keep(new.with_suffix('.nomes'), '\0'.join(present(root, HURRY)))
        keep(new, json.dumps({'texto': tame(said, 280), 'inicio': time.time(), 'fim': None, 'resposta': '', 'conversa': str(event.get('transcript_path') or ''), 'mudou': [], 'novo': [], 'saiu': []}, ensure_ascii=False))
        for p in folder.glob('*.json'):  # what changed nothing goes first, or a day of questions would push the real requests out
            x = recall(p)
            if not x or x['fim'] and not changed(x) and now - x['fim'] > 3600: drop(p)
        for p in sorted(folder.glob('*.json'))[:-60]: drop(p)


def serve(project, port):
    last = [time.time()]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, code, body=b'', kind='application/json; charset=utf-8', etag=None, policy="default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; font-src 'self'; frame-ancestors 'self'"):
            self.send_response(code)
            self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache'); self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', policy)
            if etag: self.send_header('ETag', etag)
            self.end_headers(); self.wfile.write(body)

        def do_GET(self):
            # Only this machine's own page may ask: a foreign Host means DNS rebinding.
            if self.headers.get('Host', '').rsplit(':', 1)[0] not in ('127.0.0.1', 'localhost'): return self.send(403)
            path = self.path.split('?')[0]
            if path != '/id': last[0] = time.time()  # asking who is here is not looking at the map
            if path == '/': return self.send(200, PAGE, 'text/html; charset=utf-8')
            if path == '/id': return self.send(200, json.dumps({'mapa': project.key + VERSION}).encode())
            if path == '/fonte.ttf' and (HERE / 'web' / 'fonte.ttf').is_file(): return self.send(200, (HERE / 'web' / 'fonte.ttf').read_bytes(), 'font/ttf')
            if path.startswith('/arquivo/'):
                # Only the pictures the map is showing now; an SVG opened by itself may not run anything.
                name, model = unquote(path[9:]), project.build()
                if name not in {model['icone'], *(i['imagem'] for b in model['blocos'] for i in b['itens'] if 'imagem' in i)}: return self.send(404)
                try: return self.send(200, (project.root / name).read_bytes(), PICTURE[name.rsplit('.', 1)[-1].lower()], policy="default-src 'none'; style-src 'unsafe-inline'; sandbox")
                except OSError: return self.send(404)
            if path.startswith('/foto/'):
                name = path[6:]
                if not re.fullmatch(PHOTO, name): return self.send(404)
                try: return self.send(200, (project.notes_path.parent / 'fotos' / name).read_bytes(), PICTURE[name.rsplit('.', 1)[-1]])
                except OSError: return self.send(404)
            if path != '/mapa.json': return self.send(404)
            body = json.dumps(project.build(), ensure_ascii=False, separators=(',', ':')).encode()
            etag = '"%s"' % hashlib.sha256(body).hexdigest()[:20]
            if self.headers.get('If-None-Match') == etag: return self.send(304, etag=etag)
            self.send(200, body, etag=etag)

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)

    def stop_when_idle():
        while time.time() - last[0] < IDLE_SECONDS: time.sleep(30)
        server.shutdown()
    threading.Thread(target=stop_when_idle, daemon=True).start()
    server.serve_forever()


def owner(url):
    try: return json.loads(urlopen(url + 'id', timeout=2).read()).get('mapa')
    except ValueError: return 'outro'
    except OSError: return None


def doors(key):
    base = 49200 + int(key[:8], 16) % 9000
    return ['http://127.0.0.1:%d/' % port for port in range(base, base + 20)]


def running(key):
    """Is the map of this project open now?"""
    for url in doors(key):
        who = owner(url)
        if not who: return False
        if who == key + VERSION: return True


def open_map(project):
    """URL of the running page for this project; starts it in the background when needed."""
    for url in doors(project.key):
        who = owner(url)
        if who == project.key + VERSION: return url
        if who: continue  # another program, project or older version holds this port
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '_servir', str(project.root), url.rsplit(':', 1)[1].strip('/')],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(50):
            time.sleep(0.1)
            if owner(url) == project.key + VERSION: return url
    raise SystemExit('Não consegui abrir uma porta local para o mapa.')


def sent(argv):
    """What Claude sends: a draft file or stdin. Shells in ask mode refuse JSON written in the command."""
    if not argv[2:]: return sys.stdin.read()
    draft = Path(argv[2])
    try: raw = draft.read_text('utf-8')
    except OSError: raise SystemExit('Não achei o rascunho %s.' % draft)
    return raw


def read(argv):
    """The draft was accepted, so it can go."""
    if argv[2:] and Path(argv[2]).name == 'rascunho.json': Path(argv[2]).unlink(missing_ok=True)


def main(argv):
    if len(argv) < 2: raise SystemExit(__doc__)
    sys.dont_write_bytecode = True
    cmd = argv[0]
    if cmd == '_ouvir':
        try: heard(json.load(sys.stdin))
        except Exception: pass  # whatever goes wrong here must never get in the way of the conversation
        return
    project = Project(argv[1])
    if cmd == 'abrir':
        if argv[2:] == ['en'] and not project.notes_path.exists():  # the map is seen before Claude names it
            project.notes_path.parent.mkdir(parents=True, exist_ok=True); project.notes_path.write_text('{"idioma": "en"}', 'utf-8')
        print(open_map(project))
        missing = gaps(project) if project.notes().get('areas') else None
        print('sem nomes ainda' if missing is None else 'nomeado' + (', mas falta:\n' + '\n'.join(missing) if missing else ''))
        import foto
        left = len(foto.pending(project))
        if left: print('telas sem foto em dia: %d' % left)
        loose = [(i['nome'], a) for b in project.build()['blocos'] for i in b['itens'] for a in i.get('alertas', ())]
        if loose: print('alertas de segurança: %d\n' % len(loose) + '\n'.join('  %s: %s' % x for x in loose[:5]))
        project.notes_path.parent.mkdir(parents=True, exist_ok=True)
        print('rascunho: %s' % (project.notes_path.parent / 'rascunho.json'))
    elif cmd == 'esqueleto': print(skeleton(project))
    elif cmd == 'onde': print(project.notes_path)
    elif cmd == 'json': print(json.dumps(project.build(), ensure_ascii=False))
    elif cmd == '_servir': serve(project, int(argv[2]))
    elif cmd in ('notas', 'completar'):
        try: problems = save_notes(project, sent(argv), cmd == 'completar')
        except ValueError as e: raise SystemExit('Notas recusadas: %s' % e)
        read(argv)
        print('Notas salvas.' + (' Corrija:\n' + '\n'.join(problems[:40]) if problems else ''))
        missing = gaps(project)
        print('Falta:\n' + '\n'.join(missing) if missing else 'Nada falta.')
    elif cmd == 'fotos':
        try: problems = save_photos(project, sent(argv))
        except ValueError as e: raise SystemExit('Fotos recusadas: %s' % e)
        read(argv)
        print('Fotos guardadas: %d.' % len(project.photos()) + (' Corrija:\n' + '\n'.join(problems[:40]) if problems else ''))
    elif cmd == 'fotografar':
        import foto
        try: print(foto.take(project, 'todas' in argv[2:]))
        except (ValueError, OSError, subprocess.TimeoutExpired) as e: print('Sem fotos novas: %s. O mapa segue com os desenhos.' % e)
    elif cmd == '_refazer':
        import foto
        foto.again(project, json.loads(Path(argv[2]).read_text('utf-8')))
    else: raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
