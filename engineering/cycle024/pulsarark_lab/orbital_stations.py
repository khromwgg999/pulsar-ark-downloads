"""Colony-bound orbital infrastructure and shipyard access for the local lab.
All writes occur within the caller's trusted frontier/economy transaction.
Prices, yields and duration are versioned experimental game units, not live rules.
"""
from dataclasses import dataclass
from types import MappingProxyType
from hashlib import sha256
import json
from .universe import generate_system

@dataclass(frozen=True)
class StationType:
    ore: int
    credits: int
    duration: int
    output: str | None
    rate: int

TYPES = MappingProxyType({
    'observatory': StationType(140,80,6,'data',3),
    'logistics_hub': StationType(160,100,8,'fuel',3),
    'shipyard': StationType(220,120,10,None,0),
})
MIN_LEVEL=2
SCHEMA='''
CREATE TABLE IF NOT EXISTS frontier_stations (
 galaxy TEXT NOT NULL, body TEXT NOT NULL, id TEXT NOT NULL UNIQUE,
 kind TEXT NOT NULL CHECK(kind IN ('observatory','logistics_hub','shipyard')),
 ready_turn INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('building','active')),
 resource TEXT, rate INTEGER NOT NULL CHECK(rate>=0), PRIMARY KEY(galaxy,body));
CREATE TABLE IF NOT EXISTS frontier_station_requests (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, request TEXT NOT NULL,
 body TEXT NOT NULL, kind TEXT NOT NULL, response TEXT NOT NULL,
 PRIMARY KEY(galaxy,player,request));
'''


def locked(db,galaxy,body):
    return db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND body=? AND state='active'",(galaxy,body)).fetchone() is not None


def start(db,galaxy,player,body,kind,request,turn,balance):
    if kind not in TYPES:raise ValueError('unknown station type')
    old=db.execute('SELECT body,kind,response FROM frontier_station_requests WHERE galaxy=? AND player=? AND request=?',(galaxy,player,request)).fetchone()
    if old:
        if old[:2]!=(body,kind):raise ValueError('station request conflict')
        return json.loads(old[2]),False
    site=db.execute('''SELECT s.owner,coalesce(i.level,0) FROM frontier_sites s
        LEFT JOIN frontier_infrastructure i ON i.galaxy=s.galaxy AND i.body=s.body
        WHERE s.galaxy=? AND s.body=?''',(galaxy,body)).fetchone()
    if not site or site[0]!=player:raise ValueError('colony not owned')
    if site[1]<MIN_LEVEL:raise ValueError('station requires infrastructure level 2')
    if locked(db,galaxy,body):raise ValueError('colony locked by battle')
    if db.execute('SELECT 1 FROM frontier_stations WHERE galaxy=? AND body=?',(galaxy,body)).fetchone():raise ValueError('orbital slot occupied')
    spec=TYPES[kind]
    for resource,cost in (('ore',spec.ore),('credits',spec.credits)):
        if balance(db,player,resource)<cost:raise ValueError('insufficient '+resource)
    for resource,cost in (('ore',spec.ore),('credits',spec.credits)):
        db.execute('UPDATE balances SET amount=amount-? WHERE owner=? AND resource=?',(cost,player,resource))
    sid='station-'+sha256(json.dumps([galaxy,body],separators=(',',':')).encode()).hexdigest()[:32]
    ready=turn+spec.duration
    response={'id':sid,'body':body,'kind':kind,'state':'building','ready_turn':ready}
    db.execute("INSERT INTO frontier_stations VALUES(?,?,?,?,?,'building',?,?)",(galaxy,body,sid,kind,ready,spec.output,spec.rate))
    db.execute('INSERT INTO frontier_station_requests VALUES(?,?,?,?,?,?)',(galaxy,player,request,body,kind,json.dumps(response,sort_keys=True)))
    return response,True


def advance(db,galaxy,turn,log):
    """Activate at or after deadline; do not activate or pay out during battle.
    Absolute deadline continues to elapse; pending construction resumes after lock.
    A captured station follows its planet, not its original builder.
    """
    rows=db.execute('''SELECT t.body,t.id,t.kind,s.owner FROM frontier_stations t
        JOIN frontier_sites s ON s.galaxy=t.galaxy AND s.body=t.body
        WHERE t.galaxy=? AND t.state='building' AND t.ready_turn<=? AND s.owner IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM frontier_battles b WHERE b.galaxy=t.galaxy AND b.body=t.body AND b.state='active')
        ORDER BY t.body''',(galaxy,turn)).fetchall()
    for body,sid,kind,owner in rows:
        db.execute("UPDATE frontier_stations SET state='active' WHERE galaxy=? AND body=?",(galaxy,body))
        log(db,galaxy,turn,owner,'station_completed',body,{'station':sid,'kind':kind})
    result={}
    for owner,resource,amount in db.execute('''SELECT s.owner,t.resource,sum(t.rate)
        FROM frontier_stations t JOIN frontier_sites s ON s.galaxy=t.galaxy AND s.body=t.body
        JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner
        WHERE t.galaxy=? AND t.state='active' AND a.kind='human' AND t.resource IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM frontier_battles b WHERE b.galaxy=t.galaxy AND b.body=t.body AND b.state='active')
        GROUP BY s.owner,t.resource''',(galaxy,)):
        result[(owner,resource)]=amount
    return result


def owned(db,galaxy,player):
    return [{'body':body,'id':sid,'kind':kind,'state':state,'ready_turn':ready,'resource':resource,'rate':rate}
        for body,sid,kind,state,ready,resource,rate in db.execute('''SELECT t.body,t.id,t.kind,t.state,t.ready_turn,t.resource,t.rate
        FROM frontier_stations t JOIN frontier_sites s ON s.galaxy=t.galaxy AND s.body=t.body
        WHERE t.galaxy=? AND s.owner=? ORDER BY t.body''',(galaxy,player))]


def shipyard_system(db,galaxy,player,body):
    row=db.execute('''SELECT s.system_index,w.seed FROM frontier_stations t
        JOIN frontier_sites s ON s.galaxy=t.galaxy AND s.body=t.body
        JOIN discovery_worlds w ON w.galaxy=t.galaxy
        WHERE t.galaxy=? AND t.body=? AND t.kind='shipyard' AND t.state='active' AND s.owner=?''',(galaxy,body,player)).fetchone()
    if not row or locked(db,galaxy,body):raise ValueError('active owned shipyard required')
    return generate_system(row[1],row[0]).id
