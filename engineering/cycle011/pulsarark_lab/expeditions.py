"""Persistent branching exploration campaigns with target-bound trusted events.
Uses the existing Economy transaction boundary. No client-facing RPC.
"""
from dataclasses import dataclass
import json
from hashlib import sha256
from .economy import MAX_AMOUNT
from .celestial_profiles import BodyProfile

SCHEMA='''
CREATE TABLE IF NOT EXISTS expeditions (
 owner TEXT NOT NULL, galaxy TEXT NOT NULL, campaign TEXT NOT NULL, body TEXT NOT NULL,
 rules TEXT NOT NULL, stage TEXT NOT NULL, PRIMARY KEY(owner,galaxy,campaign));
CREATE TABLE IF NOT EXISTS expedition_events (
 owner TEXT NOT NULL, galaxy TEXT NOT NULL, event TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(owner,galaxy,event));
'''
@dataclass(frozen=True)
class Campaign:
    id: str
    body: str
    title: str
    objective: str
    alternate: str
    reward: int
    version: int=1

# A safe immutable authored template is selected by type of body.
def campaign_for(profile: BodyProfile) -> Campaign:
    options={'surface':('survey_surface','restore_beacon'), 'platform':('sample_ocean','rescue_station'), 'orbital':('scan_orbit','assist_probe')}
    primary,alternate=options[profile.operations]
    key=sha256(('expedition-v1:'+profile.body_id+':'+profile.family).encode()).hexdigest()[:24]
    return Campaign('exp-'+key,profile.body_id,'Отголоски горизонта',primary,alternate,40+profile.hazard_grade*20)

class Expeditions:
    def __init__(self,economy):
        self.e=economy;self.e.install_schema(SCHEMA)
    def offer(self,owner,galaxy,campaign:Campaign):
        self.e._ids(owner,galaxy,campaign.id,campaign.body)
        if type(campaign.reward) is not int or not 1<=campaign.reward<=10000 or campaign.version!=1:
            raise ValueError('invalid campaign')
        if campaign.objective==campaign.alternate or campaign.objective in ('scan','claim') or campaign.alternate in ('scan','claim'):
            raise ValueError('invalid branches')
        rules=json.dumps([campaign.version,campaign.objective,campaign.alternate,campaign.reward],separators=(',',':'))
        with self.e.transaction() as db:
            row=db.execute('SELECT body,rules,stage FROM expeditions WHERE owner=? AND galaxy=? AND campaign=?',(owner,galaxy,campaign.id)).fetchone()
            if row:
                if row[:2]!=(campaign.body,rules):raise ValueError('campaign version conflict')
                return row[2]
            db.execute("INSERT INTO expeditions VALUES(?,?,?,?,?,'scan')",(owner,galaxy,campaign.id,campaign.body,rules))
            return 'scan'
    def record(self,owner,galaxy,campaign_id,event,kind,body):
        self.e._ids(owner,galaxy,campaign_id,event,kind,body)
        payload=json.dumps([campaign_id,kind,body],separators=(',',':'))
        with self.e.transaction() as db:
            previous=db.execute('SELECT payload FROM expedition_events WHERE owner=? AND galaxy=? AND event=?',(owner,galaxy,event)).fetchone()
            if previous:
                if previous[0]!=payload:raise ValueError('event conflict')
                return 'already_applied'
            row=db.execute('SELECT body,rules,stage FROM expeditions WHERE owner=? AND galaxy=? AND campaign=?',(owner,galaxy,campaign_id)).fetchone()
            if not row or body!=row[0]:raise ValueError('unknown expedition target')
            _,primary,alternate,reward=json.loads(row[1]);stage=row[2]
            if stage=='scan' and kind=='scan': next_stage='choice'
            elif stage=='choice' and kind in (primary,alternate): next_stage='complete:'+kind
            else:raise ValueError('invalid stage transition')
            db.execute('INSERT INTO expedition_events VALUES(?,?,?,?)',(owner,galaxy,event,payload))
            db.execute('UPDATE expeditions SET stage=? WHERE owner=? AND galaxy=? AND campaign=?',(next_stage,owner,galaxy,campaign_id))
            return next_stage
    def claim(self,owner,galaxy,campaign_id):
        self.e._ids(owner,galaxy,campaign_id)
        with self.e.transaction() as db:
            row=db.execute('SELECT rules,stage FROM expeditions WHERE owner=? AND galaxy=? AND campaign=?',(owner,galaxy,campaign_id)).fetchone()
            if not row:raise ValueError('unknown expedition')
            if row[1].startswith('claimed:'):return False
            if not row[1].startswith('complete:'):raise ValueError('not complete')
            reward=json.loads(row[0])[3]
            if self.e._balance(db,owner,'credits')+reward>MAX_AMOUNT:raise ValueError('reward overflow')
            db.execute("INSERT INTO balances VALUES(?,'credits',?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount",(owner,reward))
            db.execute('UPDATE expeditions SET stage=? WHERE owner=? AND galaxy=? AND campaign=?',('claimed:'+row[1].split(':',1)[1],owner,galaxy,campaign_id))
            return True
