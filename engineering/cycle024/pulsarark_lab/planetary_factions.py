"""Five original, versioned ground-force identities for opt-in ruleset 10.

Names are working author proposals. Political allegiance, human/android
controller and viral infection are separate concepts; a controller does not
select a faction implicitly. Values are provisional game balance, not science.
All factions use the same paid production, combat, visibility and saving APIs.
"""
from copy import deepcopy

from . import rts_rules

VERSION = 1
FACTION_IDS = ('ark', 'meridian', 'concord', 'frontier', 'mycel')
ROLES = ('hq', 'generator', 'refinery', 'factory', 'scout', 'rover', 'harvester', 'warden')
DEFAULT_ASSIGNMENT = {'human': 'ark', 'android': 'meridian'}

# cost, hp, range, base damage, cooldown, sight, production ticks
_UNITS = {
    'ark': {'scout': (30,60,2,8,2,6,2), 'rover': (55,120,3,18,3,4,3),
            'harvester': (35,90,0,0,1,3,2), 'warden': (80,180,4,26,4,4,4)},
    'meridian': {'scout': (34,70,2,8,2,5,2), 'rover': (65,155,3,21,4,4,4),
                 'harvester': (40,115,0,0,1,3,3), 'warden': (96,225,4,30,5,4,5)},
    'concord': {'scout': (32,52,3,9,3,8,2), 'rover': (58,105,4,20,4,5,3),
                'harvester': (32,80,0,0,1,4,2), 'warden': (84,160,5,28,5,5,4)},
    'frontier': {'scout': (26,50,2,7,2,6,2), 'rover': (48,105,3,16,3,4,3),
                 'harvester': (30,100,0,0,1,3,2), 'warden': (74,165,4,23,4,4,4)},
    'mycel': {'scout': (24,42,1,9,2,5,2), 'rover': (50,115,2,17,2,4,3),
              'harvester': (33,85,0,0,1,3,2), 'warden': (88,190,3,29,4,4,4)},
}
# cost, hp, power supply, power draw. Headquarters remains a bootstrap asset.
_BUILDINGS = {
    'ark': {'hq': (0,350,10,0), 'generator': (40,100,15,0),
            'refinery': (60,150,0,5), 'factory': (85,180,0,8)},
    'meridian': {'hq': (0,440,10,0), 'generator': (45,130,17,0),
                 'refinery': (70,190,0,5), 'factory': (96,230,0,9)},
    'concord': {'hq': (0,310,10,0), 'generator': (35,85,18,0),
                'refinery': (62,130,0,5), 'factory': (90,155,0,9)},
    'frontier': {'hq': (0,330,10,0), 'generator': (32,90,14,0),
                 'refinery': (52,140,0,5), 'factory': (78,170,0,8)},
    'mycel': {'hq': (0,370,10,0), 'generator': (38,110,16,0),
              'refinery': (58,135,0,5), 'factory': (86,185,0,8)},
}
_PROFILES = {
    'ark': {
        'name': 'Содружество Ковчегов', 'name_status': 'working_proposal',
        'doctrine': 'Сбалансированная экспедиционная армия и устойчивое снабжение.',
        'tradeoff': 'Универсальные подразделения без узкой специализации соперников.',
        'colors': ['#D5D9CD','#17334B','#42D8ED'], 'silhouette': 'Модульные корпуса, колёсное шасси, радиаторные секции.',
        'names': dict(zip(ROLES, ('Узел Ковчега','Энергоблок «Рассвет»','Переработка «Поток»','Сборочный комплекс «Путь»',
                                'Разведчик «Искра»','Бронемашина «Рубеж»','Добытчик «Рейс»','Осадная машина «Оплот»'))),
        'army_weights': {'scout':2,'rover':2,'warden':1},
    },
    'meridian': {
        'name': 'Меридианная империя', 'name_status': 'working_proposal',
        'doctrine': 'Бронированное наступление и тяжёлое осадное вооружение.',
        'tradeoff': 'Больше прочности и силы выстрела; дороже производство и медленнее цикл огня.',
        'colors': ['#34383D','#731D32','#B79A59'], 'silhouette': 'Клинья, толстые гусеницы, бастионы и вертикальные пилоны.',
        'names': dict(zip(ROLES, ('Цитадель командования','Реактор «Престол»','Плавильный двор','Арсенал Когорт',
                                'Дозорный «Вектор»','Танк «Легат»','Добытчик «Дань»','Осадная машина «Бастион»'))),
        'army_weights': {'scout':1,'rover':3,'warden':2},
    },
    'concord': {
        'name': 'Конкорд автономных', 'name_status': 'working_proposal',
        'doctrine': 'Дальний обзор, дистанционный огонь и точная координация машин.',
        'tradeoff': 'Выше дальность; меньше прочности и более длинный цикл огня.',
        'colors': ['#D9E4E1','#222C3B','#9B7BEA'], 'silhouette': 'Симметричные кольца, раздельные опоры, открытые технические сердечники.',
        'names': dict(zip(ROLES, ('Кворум','Индукционный узел','Сепаратор материи','Матрица сборки',
                                'Наблюдатель «Линза»','Платформа «Секущая»','Сборщик «Контур»','Осадная платформа «Параллакс»'))),
        'army_weights': {'scout':2,'rover':3,'warden':1},
    },
    'frontier': {
        'name': 'Союз Пограничья', 'name_status': 'working_proposal',
        'doctrine': 'Доступная промышленность, быстрый набор сил и защищённая добыча.',
        'tradeoff': 'Ниже цены и меньше прочность боевых машин; требуется численность и снабжение.',
        'colors': ['#AA773E','#236F73','#737E82'], 'silhouette': 'Внешние рамы, контейнерные модули, крупные колёса, ремонтные площадки.',
        'names': dict(zip(ROLES, ('Посадочный узел','Турбинная станция','Обогатительная артель','Модульная верфь техники',
                                'Рейдер «След»','Броневик «Клин»','Комбайн «Старатель»','Самоходная установка «Гром»'))),
        'army_weights': {'scout':3,'rover':2,'warden':1},
    },
    'mycel': {
        'name': 'Вирусный киберразум', 'name_status': 'working_proposal',
        'doctrine': 'Дешёвое ближнее давление и плотный огонь заражённых машин.',
        'tradeoff': 'Укороченная дальность требует сближения; лёгкие носители уязвимы.',
        'colors': ['#242923','#6D7753','#E87C65'], 'silhouette': 'Асимметричные рёбра, механические сухожилия, заражённые индустриальные корпуса.',
        'names': dict(zip(ROLES, ('Синаптический узел','Тепловой орган','Узел ассимиляции','Инкубатор носителей',
                                'Носитель «Шип»','Пробойник «Жало»','Сборщик «Поглотитель»','Осадный носитель «Разлом»'))),
        'army_weights': {'scout':4,'rover':2,'warden':1},
    },
}


def validate_assignment(value=None):
    if value is None:
        return dict(DEFAULT_ASSIGNMENT)
    if (not isinstance(value,dict) or set(value) != {'human','android'}
            or any(not isinstance(f,str) or f not in FACTION_IDS for f in value.values())):
        raise ValueError('invalid ground faction assignment')
    return dict(value)


def faction_for(op, side):
    if side not in ('human','android'):
        raise ValueError('unknown side')
    if op.ruleset < rts_rules.WORLD_VERSION:
        return None
    return op.factions[side]


def unit_values(op, side, kind):
    from .planetary_operations import UNITS
    if kind not in UNITS:
        raise ValueError('unknown unit role')
    faction = faction_for(op,side)
    return _UNITS[faction][kind] if faction else UNITS[kind]


def building_values(op, side, kind):
    from .planetary_operations import BUILDINGS
    if kind not in BUILDINGS:
        raise ValueError('unknown building role')
    faction = faction_for(op,side)
    return _BUILDINGS[faction][kind] if faction else BUILDINGS[kind]


def entity_values(op, entity):
    from .planetary_operations import UNITS
    return (unit_values(op,entity.side,entity.kind) if entity.kind in UNITS
            else building_values(op,entity.side,entity.kind))


def damage(op, attacker, target_kind):
    if op.ruleset < rts_rules.WORLD_VERSION:
        return rts_rules.damage(attacker.kind,target_kind)
    base=unit_values(op,attacker.side,attacker.kind)[3]
    role=rts_rules.UNITS[attacker.kind]
    percentage=rts_rules.EFFECTIVENESS[role.weapon][rts_rules.ARMOR[target_kind]]
    return max(1,base*percentage//100) if base else 0


def display_name(op,side,kind):
    faction=faction_for(op,side)
    return _PROFILES[faction]['names'][kind] if faction else rts_rules.NAMES[kind]


def army_weights(op,side):
    faction=faction_for(op,side)
    return dict(_PROFILES[faction]['army_weights']) if faction else {'scout':2,'rover':2,'warden':1}


def profile(faction):
    if not isinstance(faction,str) or faction not in FACTION_IDS:
        raise ValueError('unknown faction')
    return {'id':faction,'version':VERSION,**deepcopy(_PROFILES[faction])}


def chain(faction):
    """Complete implemented eight-role chain; future technologies are not invented."""
    data=profile(faction)
    nodes=[]
    for role in ROLES:
        building=role in _BUILDINGS[faction]
        values=(_BUILDINGS if building else _UNITS)[faction][role]
        requirements=list(rts_rules.BUILD_REQUIREMENTS[role]) if building else ['factory']
        nodes.append({'id':f'{faction}:{role}','role':role,'name':data['names'][role],
                      'category':'building' if building else 'unit','cost':values[0],'hp':values[1],
                      'requires':[f'{faction}:{r}' for r in requirements],
                      'asset':f'worlds/{faction}/{role}.glb',
                      'implemented':True})
    links=[{'from':f'{faction}:{source}','to':f'{faction}:{target}','kind':kind}
           for source,target,kind in (
               ('hq','generator','unlocks'),('generator','refinery','powers_and_unlocks'),
               ('refinery','factory','funds_and_unlocks'),('factory','harvester','produces'),
               ('harvester','refinery','delivers_ore'),('factory','scout','produces'),
               ('factory','rover','produces'),('factory','warden','produces'))]
    return {'faction':data,'nodes':nodes,'links':links,
            'scope':'Playable current ground production chain; provisional balance.'}
