"""Persistent colony roles; additive lab data, no production migration.
Prices, outputs and the simplified android equivalents are provisional game rules.
"""
from types import MappingProxyType

SPECIALIZATION_COST = 90
MIN_LEVEL = 1
ROLES = MappingProxyType({'industry': ('ore', 2), 'science': ('data', 1), 'logistics': ('fuel', 1)})
AI_DISCOUNT = 5  # fixed, never applies to territory acquisition
AI_ROLES = MappingProxyType({'scientist':'science','merchant':'industry','expansionist':'logistics','guardian':'logistics'})
SCHEMA = '''
CREATE TABLE IF NOT EXISTS frontier_specializations (
 galaxy TEXT NOT NULL, body TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('industry','science','logistics')),
 PRIMARY KEY(galaxy,body));
CREATE TABLE IF NOT EXISTS frontier_specialization_requests (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, request TEXT NOT NULL,
 body TEXT NOT NULL, role TEXT NOT NULL, PRIMARY KEY(galaxy,player,request));
'''


def assign(db, galaxy, body, role):
    if not isinstance(role,str) or role not in ROLES: raise ValueError('unknown colony specialization')
    db.execute('INSERT INTO frontier_specializations VALUES(?,?,?)',(galaxy,body,role))


def specialize(db,galaxy,player,body,role,request,balance):
    if not isinstance(role,str) or role not in ROLES:raise ValueError('unknown colony specialization')
    prior=db.execute('SELECT body,role FROM frontier_specialization_requests WHERE galaxy=? AND player=? AND request=?',(galaxy,player,request)).fetchone()
    if prior:
        if prior!=(body,role):raise ValueError('specialization request conflict')
        return role,False
    row=db.execute('''SELECT s.owner,coalesce(i.level,0),p.role FROM frontier_sites s
        LEFT JOIN frontier_infrastructure i ON i.galaxy=s.galaxy AND i.body=s.body
        LEFT JOIN frontier_specializations p ON p.galaxy=s.galaxy AND p.body=s.body
        WHERE s.galaxy=? AND s.body=?''',(galaxy,body)).fetchone()
    if not row or row[0]!=player:raise ValueError('colony not owned')
    if row[2] is not None:raise ValueError('colony already specialized')
    if row[1]<MIN_LEVEL:raise ValueError('infrastructure level required')
    if db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND body=? AND state='active'",(galaxy,body)).fetchone():raise ValueError('colony locked by battle')
    if balance(db,player,'ore')<SPECIALIZATION_COST:raise ValueError('insufficient ore')
    db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='ore'",(SPECIALIZATION_COST,player))
    assign(db,galaxy,body,role)
    db.execute('INSERT INTO frontier_specialization_requests VALUES(?,?,?,?,?)',(galaxy,player,request,body,role))
    return role,True


def outputs(db,galaxy):
    """Only human-owned colonies; additive to the preexisting base income."""
    rows=db.execute('''SELECT s.owner,p.role,i.level FROM frontier_specializations p
        JOIN frontier_sites s ON s.galaxy=p.galaxy AND s.body=p.body
        JOIN frontier_infrastructure i ON i.galaxy=p.galaxy AND i.body=p.body
        JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner
        WHERE p.galaxy=? AND a.kind='human' ORDER BY s.owner,p.body''',(galaxy,)).fetchall()
    result={}
    for owner,role,level in rows:
        resource,rate=ROLES[role];key=(owner,resource)
        result[key]=result.get(key,0)+rate*level
    return result


def android_discount(db,galaxy,actor,action):
    """The ore-only AI model uses a small equivalent cost reduction, not minting fuel/data."""
    role={'research':'science','fleet':'logistics','develop':'industry'}.get(action)
    if role is None:return 0
    return AI_DISCOUNT if db.execute('''SELECT 1 FROM frontier_specializations p JOIN frontier_sites s ON s.galaxy=p.galaxy AND s.body=p.body WHERE p.galaxy=? AND s.owner=? AND p.role=? LIMIT 1''',(galaxy,actor,role)).fetchone() else 0
