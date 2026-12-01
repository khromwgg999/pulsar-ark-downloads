"""One persistent, owner-bound narrative per galaxy. No arbitrary client events.
Chapters advance from actual colony state and trusted frontier history.
The two routes let a solo player choose peaceful or conquest progression.
"""
from .economy import MAX_AMOUNT

CAMPAIGN = 'ark-horizon-v1'
REWARD = 120
STAGES = ('development','specialization','choose_route','route','complete','claimed')
ROUTES = {'diplomacy':'contract_completed','operations':'battle_won'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS frontier_campaigns (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, campaign TEXT NOT NULL, body TEXT NOT NULL,
 stage TEXT NOT NULL CHECK(stage IN ('development','specialization','choose_route','route','complete','claimed')),
 route TEXT CHECK(route IN ('diplomacy','operations')), cursor INTEGER NOT NULL,
 PRIMARY KEY(galaxy,player,campaign));
CREATE TABLE IF NOT EXISTS frontier_campaign_requests (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, request TEXT NOT NULL, choice TEXT NOT NULL,
 stage TEXT NOT NULL, route TEXT, PRIMARY KEY(galaxy,player,request));
'''


def _site(db,g,p,b):
    row=db.execute('''SELECT s.owner,coalesce(i.level,0),sp.role FROM frontier_sites s
        LEFT JOIN frontier_infrastructure i ON i.galaxy=s.galaxy AND i.body=s.body
        LEFT JOIN frontier_specializations sp ON sp.galaxy=s.galaxy AND sp.body=s.body
        WHERE s.galaxy=? AND s.body=?''',(g,b)).fetchone()
    if not row or row[0]!=p:raise ValueError('campaign colony not owned')
    return row


def _cursor(db,g,p):
    return db.execute('SELECT coalesce(max(id),0) FROM frontier_history WHERE galaxy=? AND actor=?',(g,p)).fetchone()[0]


def view(db,g,p):
    row=db.execute('SELECT body,stage,route,cursor FROM frontier_campaigns WHERE galaxy=? AND player=? AND campaign=?',(g,p,CAMPAIGN)).fetchone()
    if not row:return None
    body,stage,route,cursor=row
    return {'campaign':CAMPAIGN,'title':'За горизонтом ковчега','body':body,'stage':stage,'route':route,'reward':REWARD,
            'chapter':{'development':'I. Первые огни','specialization':'II. Сердце колонии','choose_route':'III. Развилка горизонта','route':'IV. Новые союзники' if route=='diplomacy' else 'IV. Планетарный рубеж','complete':'V. Новый горизонт','claimed':'V. Новый горизонт'}[stage],
            'brief':{'development':'Ковчег обрёл новый дом. Подними устойчивую инфраструктуру, чтобы поселение пережило долгую ночь.','specialization':'Поселенцы спорят о будущем: промышленность, наука или логистика. Выбери путь, который определит их вклад в цивилизацию.','choose_route':'Андроиды соседних систем уже заметили твоё присутствие. Начать с сотрудничества или доказать свою самостоятельность в планетарной операции?','route':'Доставь снабжение известной цивилизации андроидов и установи первые связи.' if route=='diplomacy' else 'Подготовь новую операцию и установи контроль над территорией противника.','complete':'Колония стала центром самостоятельной цивилизации. Доступна награда.','claimed':'Начальный путь завершён; дальнейшая история остаётся открытой.'}[stage],
            'objective':{'development':'Развить инфраструктуру до уровня 2','specialization':'Выбрать специализацию колонии','choose_route':'Выбрать дипломатический или оперативный путь','route':'Выполнить новый контракт снабжения' if route=='diplomacy' else 'Выиграть новую планетарную операцию','complete':'Получить награду','claimed':'Кампания завершена'}[stage]}


def begin(db,g,p,body):
    existing=view(db,g,p)
    if existing:
        if existing['body']!=body:raise ValueError('campaign colony conflict')
        return existing
    _site(db,g,p,body)
    db.execute('INSERT INTO frontier_campaigns VALUES(?,?,?,?,\'development\',NULL,?)',(g,p,CAMPAIGN,body,_cursor(db,g,p)))
    return view(db,g,p)


def advance(db,g,p,request,choice,balance,credit):
    if choice not in ('continue','diplomacy','operations','claim'):raise ValueError('unknown campaign choice')
    prior=db.execute('SELECT choice,stage,route FROM frontier_campaign_requests WHERE galaxy=? AND player=? AND request=?',(g,p,request)).fetchone()
    if prior:
        if prior[0]!=choice:raise ValueError('campaign request conflict')
        return {'stage':prior[1],'route':prior[2]}
    row=db.execute('SELECT body,stage,route,cursor FROM frontier_campaigns WHERE galaxy=? AND player=? AND campaign=?',(g,p,CAMPAIGN)).fetchone()
    if not row:raise ValueError('campaign not started')
    body,stage,route,cursor=row
    _,level,role=_site(db,g,p,body)
    if stage=='development' and choice=='continue' and level>=2:stage='specialization'
    elif stage=='specialization' and choice=='continue' and role is not None:stage='choose_route'
    elif stage=='choose_route' and choice in ROUTES:stage='route';route=choice;cursor=_cursor(db,g,p)
    elif stage=='route' and choice=='continue':
        if not db.execute('SELECT 1 FROM frontier_history WHERE galaxy=? AND actor=? AND kind=? AND id>? LIMIT 1',(g,p,ROUTES[route],cursor)).fetchone():raise ValueError('route objective incomplete')
        stage='complete'
    elif stage=='complete' and choice=='claim':
        if balance(db,p,'credits')>MAX_AMOUNT-REWARD:raise ValueError('reward overflow')
        credit(db,p,'credits',REWARD);stage='claimed'
    else:raise ValueError('campaign objective or choice unavailable')
    db.execute('UPDATE frontier_campaigns SET stage=?,route=?,cursor=? WHERE galaxy=? AND player=? AND campaign=?',(stage,route,cursor,g,p,CAMPAIGN))
    db.execute('INSERT INTO frontier_campaign_requests VALUES(?,?,?,?,?,?)',(g,p,request,choice,stage,route))
    return {'stage':stage,'route':route}
