"""Trusted event-driven quests with deduplicated events and atomic rewards."""
from .economy import MAX_AMOUNT
SCHEMA='''
CREATE TABLE IF NOT EXISTS quest_state(owner TEXT, quest TEXT, target INTEGER NOT NULL, progress INTEGER NOT NULL DEFAULT 0, reward INTEGER NOT NULL, kind TEXT NOT NULL, claimed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner,quest));
CREATE TABLE IF NOT EXISTS quest_events(owner TEXT,event TEXT,kind TEXT NOT NULL, PRIMARY KEY(owner,event));
'''
KINDS={'scan','trade','defend','research','colonize'}
class Quests:
    def __init__(self,economy):
        self.e=economy; self.e.install_schema(SCHEMA)
    def assign(self,owner,quest,kind,target,reward):
        self.e._ids(owner,quest)
        if kind not in KINDS or type(target) is not int or not 1<=target<=1000 or type(reward) is not int or not 1<=reward<=10000: raise ValueError('invalid quest')
        with self.e.transaction() as db:
            db.execute('INSERT INTO quest_state(owner,quest,target,reward,kind) VALUES(?,?,?,?,?)',(owner,quest,target,reward,kind))
    def record(self,owner,event,kind):
        self.e._ids(owner,event)
        if kind not in KINDS: raise ValueError('invalid event')
        with self.e.transaction() as db:
            old=db.execute('SELECT kind FROM quest_events WHERE owner=? AND event=?',(owner,event)).fetchone()
            if old:
                if old[0]!=kind: raise ValueError('event conflict')
                return False
            db.execute('INSERT INTO quest_events VALUES(?,?,?)',(owner,event,kind))
            db.execute('UPDATE quest_state SET progress=min(target,progress+1) WHERE owner=? AND kind=? AND claimed=0',(owner,kind))
            return True
    def claim(self,owner,quest):
        self.e._ids(owner,quest)
        with self.e.transaction() as db:
            row=db.execute('SELECT target,progress,reward,claimed FROM quest_state WHERE owner=? AND quest=?',(owner,quest)).fetchone()
            if not row or row[1]<row[0]: raise ValueError('quest incomplete')
            if row[3]: return False
            if self.e._balance(db,owner,'credits')+row[2]>MAX_AMOUNT: raise ValueError('reward overflow')
            db.execute("INSERT INTO balances VALUES(?,'credits',?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount",(owner,row[2]))
            db.execute('UPDATE quest_state SET claimed=1 WHERE owner=? AND quest=?',(owner,quest));return True
