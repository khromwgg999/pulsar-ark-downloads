"""Validate and render the same public planetary fixtures and original assets.

Native means Godot headless scene-contract validation, never pixels. Godot mode
requires a real existing DISPLAY and refuses dummy rendering. Blender is an
explicit CPU material/geometry preview of the same GLBs, textures and public map,
not a Godot screenshot or an Android performance claim. Output must be new.
"""
import argparse
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
PROFILES = (
    ('earthlike_valley', 'rocky'), ('desert_badlands', 'rocky'),
    ('volcanic_caldera', 'volcanic'), ('ice_shelf', 'ice'),
    ('ocean_platform', 'ocean'), ('lunar_crater', 'moon'),
)
FACTIONS = ('ark', 'meridian', 'concord', 'frontier', 'mycel')
ERROR = re.compile(r'(^|\n)(?:SCRIPT |SHADER )?ERROR:|Parse Error', re.I)


def public_snapshot(op):
    """Project only through the same authorized human view as the live adapter."""
    return {**op.view('human'), 'size': op.size, 'blocked': sorted(op.blocked),
            'deposits': sorted(op.deposits), 'capture': op.capture['human'],
            'biome': getattr(op, 'biome', 'training'), 'control_mode': 'manual',
            'state': 'active', 'revision': 0}


def prepared_base(op):
    """Explicit unpaid visual fixture: static ready base and role silhouettes."""
    for kind, pos in (('generator', (4, 2)), ('refinery', (7, 2)), ('factory', (10, 2)),
                      ('scout', (3, 6)), ('rover', (6, 6)), ('harvester', (9, 6)),
                      ('warden', (12, 6))):
        uid = op._add('human', kind, pos)
        op.entities[uid].ready = 0
        if kind in ('scout', 'rover', 'harvester', 'warden'):
            op.command('human', uid, 'hold', None)


def make_fixtures(size=128):
    from pulsarark_lab.planetary_operations import Operation
    from pulsarark_lab.planetary_terrain import operation_for
    maps = []
    captures = []
    for index, (profile, kind) in enumerate(PROFILES):
        op = operation_for('pulsar-ark-world-024-' + profile, kind,
                           ruleset=10, profile=profile, size=size)
        prepared_base(op)
        maps.append(public_snapshot(op))
        captures.append({'name': profile, 'source': 'maps', 'index': index,
                         'focus': [size // 2, size // 2], 'span': size * 0.78})
    captures.append({'name': 'earthlike_base_detail', 'source': 'maps', 'index': 0,
                     'focus': [7, 4], 'span': 20})
    landmarks = maps[0]['surface'].get('landmarks', [])
    settlements = [p for p in landmarks if p.get('kind') in ('settlement', 'habitat', 'town', 'outpost')]
    infrastructure = [p for p in maps[0]['surface'].get('props', [])
                      if p['kind'] in ('habitat', 'container', 'antenna', 'ruin')]
    # Frame an actual surviving public settlement, not just its abstract marker.
    settlement = max(settlements, key=lambda site: sum(
        abs(prop['pos'][0]-site['pos'][0]) <= 11 and abs(prop['pos'][1]-site['pos'][1]) <= 11
        for prop in infrastructure), default=None)
    if settlement:
        captures.append({'name': 'earthlike_infrastructure_detail', 'source': 'maps', 'index': 0,
                         'focus': settlement['pos'], 'span': 22})
    factions = []
    for index, faction in enumerate(FACTIONS):
        op = Operation(64, ruleset=10, factions={'human': faction, 'android': 'ark'})
        prepared_base(op)
        factions.append(public_snapshot(op))
        captures.append({'name': 'faction_' + faction, 'source': 'factions', 'index': index,
                         'focus': [7, 4], 'span': 20})
    return {'scope': 'Public human-view projections of prepared unpaid visual fixtures. Not ordinary paid matches.',
            'maps': maps, 'factions': factions, 'legacy': public_snapshot(Operation(ruleset=8)),
            'captures': captures}


def copy_project(target):
    source = ROOT / 'godot_addon/pulsarark_visuals'
    shutil.copytree(source, target / 'addons/pulsarark_visuals',
                    ignore=shutil.ignore_patterns('.godot', '*.import'))
    for name in ('worlds_smoke.gd', 'capture_worlds.gd'):
        shutil.copy2(ROOT / 'tools/godot_validation' / name, target / name)
    (target / 'project.godot').write_text('''config_version=5
[application]
config/name="PulsarArk world asset validation"
[display]
window/size/viewport_width=1200
window/size/viewport_height=800
[rendering]
renderer/rendering_method="gl_compatibility"
textures/default_filters/use_nearest_mipmap_filter=false
''', encoding='utf-8')


def write_gallery(output, fixtures, evidence):
    """Local review page referencing only the raw, explicitly labelled PNGs."""
    titles = {
        'earthlike_valley': 'Землеподобная долина',
        'desert_badlands': 'Пустынные земли',
        'volcanic_caldera': 'Вулканическая кальдера',
        'ice_shelf': 'Ледяной шельф',
        'ocean_platform': 'Океаническая платформа',
        'lunar_crater': 'Лунный кратер',
        'earthlike_base_detail': 'Землеподобная планета: база',
        'earthlike_infrastructure_detail': 'Землеподобная планета: поселение и инфраструктура',
    }
    for snapshot in fixtures['factions']:
        faction = snapshot['faction']
        titles['faction_' + faction['id']] = faction['name']
    groups = [('Планетарные карты', []), ('Локальная детализация', []), ('Пять фракций', [])]
    for item in evidence['files']:
        group = 2 if item['name'].startswith('faction_') else (1 if item['name'].endswith('_detail') else 0)
        groups[group][1].append(item)
    sections = []
    for title, items in groups:
        figures = []
        for item in items:
            caption = escape(titles.get(item['name'], item['name']))
            path = escape(item['file'], quote=True)
            counts = ('8 оригинальных моделей ролей' if item['name'].startswith('faction_') else
                      str(item['instanced_props']) + ' объектов окружения в сцене')
            figures.append(f'<figure><a href="{path}"><img src="{path}" width="960" height="640" '
                           f'loading="lazy" alt="{caption}: рендер Blender из игровых ассетов"></a>'
                           f'<figcaption><strong>{caption}</strong><span>{counts} · открыть исходный PNG</span></figcaption></figure>')
        sections.append('<section><h2>' + title + '</h2><div class="grid">' + ''.join(figures) + '</div></section>')
    first = evidence['files'][0]
    render_note = (evidence['renderer'] + ' · ' + str(evidence['samples']) + ' samples · '
                   + str(first['width']) + ' × ' + str(first['height']) + '. ')
    render_note += ('OpenImageDenoise включён.' if evidence.get('denoising') else
                    'Сглаживание шума отключено: установленная сборка Cycles не включает OpenImageDenoise.')
    document = '''<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pulsar Ark — карты и фракции, цикл 024</title>
<style>
:root{color-scheme:dark;background:#0d1721;color:#e3edf0;font:16px/1.55 system-ui,sans-serif}
body{margin:0}main{max-width:1440px;margin:auto;padding:36px 24px 60px}
h1{font-size:clamp(28px,4vw,48px);line-height:1.1;margin:8px 0 24px}h2{font-size:27px;margin:42px 0 18px}
p{max-width:1000px;color:#bdccd3}a{color:#7ee0eb}.eyebrow{color:#83e2de;font-weight:650;letter-spacing:.08em}
.notice{border-left:4px solid #dfb35b;background:#172632;padding:16px 22px;max-width:1100px}
.notice strong{color:#f3d492}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}
figure{margin:0;background:#172632;border:1px solid #2b424f;border-radius:8px;overflow:hidden}
img{display:block;width:100%;height:auto}figcaption{padding:14px 18px}figcaption span{display:block;color:#96b0bd;font-size:14px}
footer{border-top:1px solid #2b424f;margin-top:40px;padding-top:20px}footer a{margin-right:18px}
@media(max-width:760px){main{padding:24px 14px}.grid{grid-template-columns:1fr}}
</style><main><header><div class="eyebrow">PULSAR ARK · CYCLE 024</div>
<h1>Карты, материалы и армии</h1>
<div class="notice"><strong>Blender asset / layout preview. Это не кадры Godot.</strong><br>
Ниже показан CPU-рендер исходных игровых GLB, PBR-текстур и публичной планетарной карты.
Каждый исходный PNG содержит эту маркировку. Здесь нет сгенерированных макетов интерфейса.</div>
<p>Шесть типов поверхности, два крупных плана землеподобной планеты и пять стендов с восемью ролями.
Базы и стенды подготовлены для визуальной проверки: они не являются оплаченной игровой партией.
Невидимые противники не добавлялись; набор динамических моделей взят из human-view snapshot.</p>
<p>''' + escape(render_note) + '''
GPU-рендер Godot, игровой HUD и производительность Android этими изображениями не проверяются.</p>
</header>''' + ''.join(sections) + '''
<footer><h2>Исходные данные проверки</h2><p>
<a href="blender-render-evidence.json">Рендер и SHA-256 ассетов</a>
<a href="worlds-validation024.json">Отчёт запуска</a>
<a href="public-world-fixtures.json">Публичные подготовленные snapshots</a>
</p><p>Названия фракций — рабочие предложения текущего цикла. Художественное качество остаётся предметом дальнейшей доработки;
эта галерея фиксирует проверяемое состояние реальных ассетов.</p></footer></main></html>
'''
    (output / 'gallery.html').write_text(document, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--mode', choices=('native', 'godot', 'blender', 'fixtures'), default='native')
    parser.add_argument('--size', choices=(64, 96, 128, 192), type=int, default=128)
    parser.add_argument('--samples', type=int, default=24)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--resolution', type=int, default=960)
    args = parser.parse_args()
    if not 1 <= args.threads <= 8 or not 4 <= args.samples <= 64 or not 640 <= args.resolution <= 1600:
        parser.error('bounded render settings required')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    fixtures = make_fixtures(args.size)
    fixture_path = output / 'public-world-fixtures.json'
    fixture_path.write_text(json.dumps(fixtures, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    report = {'status': 'failed', 'mode': args.mode, 'size': args.size,
              'fixture_sha256': hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
              'fixture_scope': fixtures['scope'], 'stages': [],
              'not_verified': ['Godot rendered pixels', 'Android device performance', 'Production or network load']}

    def run(name, command, env=None, marker=None, timeout=300):
        start = monotonic()
        completed = subprocess.run(command, capture_output=True, text=True, env=env, timeout=timeout)
        text = completed.stdout + completed.stderr
        (output / (name + '.log')).write_text(text, encoding='utf-8')
        match = next((line[len(marker):] for line in text.splitlines() if line.startswith(marker)), None) if marker else None
        ok = completed.returncode == 0 and not ERROR.search(text) and (not marker or match is not None)
        report['stages'].append({'name': name, 'returncode': completed.returncode,
                                 'status': 'passed' if ok else 'failed', 'seconds': round(monotonic()-start, 3)})
        if not ok:
            raise RuntimeError(name + ' failed; inspect its log')
        return json.loads(match) if marker else None

    try:
        if args.mode in ('native', 'godot'):
            godot = shutil.which('godot')
            if not godot:
                raise RuntimeError('Godot is unavailable')
            if args.mode == 'godot' and not os.environ.get('DISPLAY'):
                raise RuntimeError('A working graphical DISPLAY is required. Headless/dummy images are not accepted.')
            with tempfile.TemporaryDirectory(prefix='pulsarark-worlds-godot-') as directory:
                project = Path(directory)
                copy_project(project)
                run('godot-import', [godot, '--headless', '--path', str(project), '--editor', '--quit'])
                environment = {**os.environ, 'PULSAR_WORLDS_FIXTURE': str(fixture_path),
                               'PULSAR_WORLDS_OUTPUT': str(output)}
                if args.mode == 'native':
                    report['native'] = run('godot-worlds-contract', [godot, '--headless', '--path', str(project),
                        '--script', 'res://worlds_smoke.gd'], environment, 'PULSAR_WORLDS_SMOKE_OK ', 180)
                else:
                    report['capture'] = run('godot-worlds-capture', [godot, '--display-driver', 'x11',
                        '--rendering-method', 'gl_compatibility', '--audio-driver', 'Dummy', '--path', str(project),
                        '--script', 'res://capture_worlds.gd'], environment, 'PULSAR_WORLDS_CAPTURE_OK ', 300)
                    report['not_verified'].remove('Godot rendered pixels')
        elif args.mode == 'blender':
            blender = shutil.which('blender')
            if not blender:
                raise RuntimeError('Blender is unavailable')
            report['capture'] = run('blender-worlds-capture', [blender, '--background', '--factory-startup',
                '--threads', str(args.threads), '--python', str(ROOT / 'tools/render_worlds_blender.py'), '--',
                '--fixtures', str(fixture_path), '--assets', str(ROOT / 'godot_addon/pulsarark_visuals/assets/worlds'),
                '--output', str(output), '--samples', str(args.samples), '--resolution', str(args.resolution)],
                marker='PULSAR_BLENDER_WORLDS_OK ', timeout=1800)
            write_gallery(output, fixtures, report['capture'])
        report['status'] = 'passed'
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        report['error'] = str(error)
    (output / 'worlds-validation024.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
