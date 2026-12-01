"""Deterministic android identities, diplomatic contracts and agreements.
Trusted Frontier adapter only; no network endpoint or real-time scheduling.
All mutating helpers run inside the caller's existing transaction.
"""
import json
from hashlib import sha256
from types import MappingProxyType

CONTRACT_TTL = 12
CONTRACT_COOLDOWN = 18
PACT_DURATION = 24
PACT_MIN_SCORE = 40
ENCOUNTER_INTERVAL = 6
RESERVE = 200
MAX_AI_ORE = 10000
# One finite ore delivery, no resource creation: reward is diplomatic trust.
TERMS = MappingProxyType({
    'scientist': ('research_supply', 25, 30, 'Научное сотрудничество'),
    'merchant': ('industrial_supply', 30, 25, 'Промышленный контракт'),
    'expansionist': ('frontier_support', 40, 30, 'Снабжение экспедиции'),
    'guardian': ('defensive_supply', 35, 35, 'Поддержка гарнизона'),
})
SCHEMA = '''
CREATE TABLE IF NOT EXISTS frontier_contracts (
 id TEXT PRIMARY KEY, galaxy TEXT NOT NULL, player TEXT NOT NULL,
 android TEXT NOT NULL, kind TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0),
 trust INTEGER NOT NULL CHECK(trust>0), created INTEGER NOT NULL, expires INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('open','completed','expired')), result TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS frontier_contract_open ON frontier_contracts(galaxy,player) WHERE state='open';
CREATE INDEX IF NOT EXISTS frontier_contract_pair ON frontier_contracts(galaxy,player,android,created);
CREATE TABLE IF NOT EXISTS frontier_pacts (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, android TEXT NOT NULL, expires INTEGER NOT NULL,
 PRIMARY KEY(galaxy,player,android));
CREATE TABLE IF NOT EXISTS frontier_pact_requests (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, request TEXT NOT NULL, android TEXT NOT NULL,
 expires INTEGER NOT NULL, PRIMARY KEY(galaxy,player,request));
CREATE TABLE IF NOT EXISTS frontier_ai_relations (
 galaxy TEXT NOT NULL, actor_a TEXT NOT NULL, actor_b TEXT NOT NULL,
 score INTEGER NOT NULL CHECK(score BETWEEN -100 AND 100), pact_until INTEGER NOT NULL,
 PRIMARY KEY(galaxy,actor_a,actor_b), CHECK(actor_a<actor_b));
CREATE TABLE IF NOT EXISTS frontier_ai_encounters (
 galaxy TEXT NOT NULL, turn INTEGER NOT NULL, actor_a TEXT NOT NULL, actor_b TEXT NOT NULL,
 kind TEXT NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(galaxy,turn,actor_a,actor_b));
'''


def _hash(*parts):
    return sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def identity(galaxy, actor, style):
    """Stable visual/narrative profile, not a random name regenerated each launch."""
    if style not in TERMS:
        raise ValueError('unknown android archetype')
    h = _hash('android-identity-v1',galaxy,actor)
    prefix,traits = {
        'scientist': ('AEON', ('любознательный','методичный','аналитический')),
        'merchant': ('VECTRA', ('прагматичный','общительный','расчётливый')),
        'expansionist': ('NOVA', ('инициативный','решительный','амбициозный')),
        'guardian': ('AEGIS', ('осторожный','дисциплинированный','принципиальный')),
    }[style]
    return {'id':actor,'name':prefix+'-'+h[:6].upper(),'style':style,
            'trait':traits[int(h[6:8],16)%len(traits)],'identity_version':1}


def contacted(db, galaxy, player, android):
    """Require current ownership of a discovered body; no hidden faction probing."""
    return db.execute('''SELECT a.style FROM frontier_actors a
        WHERE a.galaxy=? AND a.actor=? AND a.kind='android' AND EXISTS(
        SELECT 1 FROM frontier_sites s JOIN player_discoveries d
        ON d.galaxy=s.galaxy AND d.object_id=s.body
        WHERE s.galaxy=a.galaxy AND s.owner=a.actor AND d.player=?)''',
        (galaxy,android,player)).fetchone()


def pact_until(db, galaxy, player, android):
    row = db.execute('SELECT expires FROM frontier_pacts WHERE galaxy=? AND player=? AND android=?',
                     (galaxy,player,android)).fetchone()
    return row[0] if row else 0


def fighting(db, galaxy, player, android):
    return db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND player=? AND defender=? AND state='active'",
                      (galaxy,player,android)).fetchone() is not None


def contract_view(row):
    cid,android,kind,amount,trust,created,expires,state=row[:8]
    title=next(v[3] for v in TERMS.values() if v[0]==kind)
    return {'id':cid,'android':android,'kind':kind,'title':title,'amount':amount,
            'resource':'ore','trust_reward':trust,'created':created,'expires':expires,'state':state}


def offer_contract(db, galaxy, player, android, turn):
    style=contacted(db,galaxy,player,android)
    if not style or fighting(db,galaxy,player,android):raise ValueError('diplomatic contact unavailable')
    db.execute("UPDATE frontier_contracts SET state='expired' WHERE galaxy=? AND player=? AND state='open' AND expires<=?",(galaxy,player,turn))
    fields='id,android,kind,amount,trust,created,expires,state'
    row=db.execute(f"SELECT {fields} FROM frontier_contracts WHERE galaxy=? AND player=? AND state='open'",(galaxy,player)).fetchone()
    if row:
        if row[1]!=android:raise ValueError('another contract active')
        return contract_view(row)
    last=db.execute('SELECT max(created) FROM frontier_contracts WHERE galaxy=? AND player=? AND android=?',(galaxy,player,android)).fetchone()[0]
    if last is not None and turn-last<CONTRACT_COOLDOWN:raise ValueError('contract cooldown')
    kind,amount,trust,_=TERMS[style[0]]
    cid='contract-'+_hash(galaxy,player,android,turn)[:32]
    row=(cid,android,kind,amount,trust,turn,turn+CONTRACT_TTL,'open')
    db.execute('INSERT INTO frontier_contracts VALUES(?,?,?,?,?,?,?,?,?,?,NULL)',(cid,galaxy,player,android,kind,amount,trust,turn,turn+CONTRACT_TTL,'open'))
    return contract_view(row)


def complete_contract(db, galaxy, player, cid, turn, balance, relation):
    row=db.execute('SELECT android,amount,trust,expires,state,result FROM frontier_contracts WHERE id=? AND galaxy=? AND player=?',(cid,galaxy,player)).fetchone()
    if not row:raise ValueError('unknown contract')
    android,amount,trust,expires,state,result=row
    if state=='completed':return json.loads(result)
    if state!='open' or turn>=expires:raise ValueError('contract expired')
    if not contacted(db,galaxy,player,android) or fighting(db,galaxy,player,android):raise ValueError('diplomatic contact unavailable')
    if balance(db,player,'ore')<amount:raise ValueError('insufficient ore')
    if db.execute("UPDATE frontier_actors SET ore=ore+? WHERE galaxy=? AND actor=? AND kind='android' AND ore<=?",(amount,galaxy,android,MAX_AI_ORE-amount)).rowcount!=1:
        raise ValueError('android storage full')
    db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='ore'",(amount,player))
    score=relation(db,galaxy,player,android,trust)
    result={'contract':cid,'android':android,'delivered':amount,'relation':score}
    db.execute("UPDATE frontier_contracts SET state='completed',result=? WHERE id=?",(json.dumps(result,sort_keys=True),cid))
    return result


def sign_pact(db, galaxy, player, android, request, turn, relation):
    prior=db.execute('SELECT android,expires FROM frontier_pact_requests WHERE galaxy=? AND player=? AND request=?',(galaxy,player,request)).fetchone()
    if prior:
        if prior[0]!=android:raise ValueError('pact request conflict')
        return prior[1]
    if not contacted(db,galaxy,player,android) or fighting(db,galaxy,player,android):raise ValueError('diplomatic contact unavailable')
    if relation(db,galaxy,player,android)<PACT_MIN_SCORE:raise ValueError('insufficient diplomatic trust')
    expires=pact_until(db,galaxy,player,android)
    if expires<=turn:
        expires=turn+PACT_DURATION
        db.execute('INSERT INTO frontier_pacts VALUES(?,?,?,?) ON CONFLICT(galaxy,player,android) DO UPDATE SET expires=excluded.expires',(galaxy,player,android,expires))
    db.execute('INSERT INTO frontier_pact_requests VALUES(?,?,?,?,?)',(galaxy,player,request,android,expires))
    return expires


def known_androids(db,galaxy,player,turn,relation):
    rows=db.execute('''SELECT DISTINCT a.actor,a.style FROM frontier_actors a JOIN frontier_sites s
        ON s.galaxy=a.galaxy AND s.owner=a.actor JOIN player_discoveries d
        ON d.galaxy=s.galaxy AND d.object_id=s.body
        WHERE a.galaxy=? AND a.kind='android' AND d.player=? ORDER BY a.actor''',(galaxy,player)).fetchall()
    return [{**identity(galaxy,a,style),'relation':relation(db,galaxy,player,a),
             'pact_until':pact_until(db,galaxy,player,a),'pact_active':pact_until(db,galaxy,player,a)>turn} for a,style in rows]


def player_view(db,galaxy,player,turn,relation):
    """Contacts and public relationships between *known* contacts only."""
    contacts=known_androids(db,galaxy,player,turn,relation)
    known={c['id'] for c in contacts}
    network=[{'a':a,'b':b,'relation':score,'pact_active':until>turn}
             for a,b,score,until in db.execute('SELECT actor_a,actor_b,score,pact_until FROM frontier_ai_relations WHERE galaxy=? ORDER BY actor_a,actor_b',(galaxy,))
             if a in known and b in known]
    contract=db.execute("SELECT id,android,kind,amount,trust,created,expires,state FROM frontier_contracts WHERE galaxy=? AND player=? AND state='open' AND expires>?",(galaxy,player,turn)).fetchone()
    return {'contacts':contacts,'network':network,'active_contract':contract_view(contract) if contract and contract[1] in known else None}


def round_pairs(actors, round_index):
    """Circle schedule: each actor meets at most one peer per round, no repeats
    until the round robin finishes. Odd populations get one rotating bye."""
    order=sorted(actors)
    if len(order)%2:order.append(None)
    if len(order)<2:return ()
    k=round_index%(len(order)-1)
    tail=order[1:];tail=tail[k:]+tail[:k];order=order[:1]+tail
    return tuple(tuple(sorted((a,b))) for a,b in zip(order[:len(order)//2],reversed(order[len(order)//2:])) if a is not None and b is not None)


def advance_android_diplomacy(db,galaxy,turn,log):
    """Peer relations and modest relief transfers, never colonies, tech or fleet minting.
    Called after the existing budget-limited world loop in the same transaction.
    No attack on human colonies, no hidden actor data in a player's view.
    """
    if turn%ENCOUNTER_INTERVAL:return
    rows=db.execute("SELECT actor,style,ore FROM frontier_actors WHERE galaxy=? AND kind='android' ORDER BY actor",(galaxy,)).fetchall()
    actors={a:(style,ore) for a,style,ore in rows}
    for a,b in round_pairs(actors,turn//ENCOUNTER_INTERVAL-1):
        sa,oa=actors[a];sb,ob=actors[b]
        if db.execute('SELECT 1 FROM frontier_ai_encounters WHERE galaxy=? AND turn=? AND actor_a=? AND actor_b=?',(galaxy,turn,a,b)).fetchone():continue
        old=db.execute('SELECT score,pact_until FROM frontier_ai_relations WHERE galaxy=? AND actor_a=? AND actor_b=?',(galaxy,a,b)).fetchone()
        score,until=old or (0,0)
        # Distinct behavior: trading/science cooperation, guardian/expansionist rivalry.
        rival={sa,sb}=={'guardian','expansionist'}
        delta=-8 if rival else 10 if 'merchant' in (sa,sb) else 6
        score=max(-100,min(100,score+delta));amount=0;kind='rivalry' if rival else 'contact'
        if score>=20 and not rival:
            if until<=turn:until=turn+PACT_DURATION;kind='agreement'
            donor,recipient,high,low=(a,b,oa,ob) if oa>ob else (b,a,ob,oa)
            if high>=RESERVE+10 and low<80:
                amount=min(10,high-RESERVE,MAX_AI_ORE-low)
                db.execute('UPDATE frontier_actors SET ore=ore-? WHERE galaxy=? AND actor=?',(amount,galaxy,donor))
                db.execute('UPDATE frontier_actors SET ore=ore+? WHERE galaxy=? AND actor=?',(amount,galaxy,recipient))
                kind='relief'
        db.execute('INSERT INTO frontier_ai_relations VALUES(?,?,?,?,?) ON CONFLICT(galaxy,actor_a,actor_b) DO UPDATE SET score=excluded.score,pact_until=excluded.pact_until',(galaxy,a,b,score,until))
        db.execute('INSERT INTO frontier_ai_encounters VALUES(?,?,?,?,?,?)',(galaxy,turn,a,b,kind,amount))
        log(db,galaxy,turn,a,'diplomatic_'+kind,None,{'partner':b,'amount':amount,'relation':score})
