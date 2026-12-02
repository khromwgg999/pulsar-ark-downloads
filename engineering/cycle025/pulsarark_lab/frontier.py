"""Persistent living-galaxy vertical slice: settlements, androids, director and RTS.
All entry points require trusted server callers. No public RPC, production migration,
seat allocation, fleet-location check or real-time scheduling is implemented here.
"""
import json
from hashlib import sha256
from .economy import MAX_AMOUNT
from .universe import VERSION, generate_system
from .battle_state import encode, decode
from .living_world import STYLES, WEIGHTS
from . import diplomacy, colony_specialization as special, story, tactical_groups, orbital_stations as stations
from .planetary_terrain import operation_for
from . import planetary_autopilot, rts_rules, planetary_factions
from .android_policy import (can_expand, world_colony_limit, EXPANSION_COST,
    MAX_NEW_COLONIES_PER_TICK, MAX_INFRASTRUCTURE, infrastructure_cost)

RULESET = 1
SITE_SYSTEMS = 300
MAX_BATTLE_TICKS = 400


def battle_tick_limit(op):
    """Large v10 maps need travel time; old saved rules retain their exact cap."""
    return max(MAX_BATTLE_TICKS,op.size*16) if op.ruleset>=rts_rules.WORLD_VERSION else MAX_BATTLE_TICKS


COMMANDS_PER_TICK = 16
COLONY_COST, DIPLOMACY_COST, BATTLE_COST = 80, 20, 100
SCHEMA = '''
CREATE TABLE IF NOT EXISTS frontier_worlds (
 galaxy TEXT PRIMARY KEY, config TEXT NOT NULL, turn INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS frontier_actors (
 galaxy TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('human','android')),
 style TEXT NOT NULL, home INTEGER NOT NULL, ore INTEGER NOT NULL, tech INTEGER NOT NULL,
 fleet INTEGER NOT NULL, next_offer INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(galaxy,actor));
CREATE TABLE IF NOT EXISTS frontier_sites (
 galaxy TEXT NOT NULL, body TEXT NOT NULL, system_index INTEGER NOT NULL, planet_index INTEGER NOT NULL,
 x INTEGER NOT NULL, y INTEGER NOT NULL, z INTEGER NOT NULL, resource INTEGER NOT NULL,
 protected INTEGER NOT NULL, owner TEXT, revision INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(galaxy,body));
CREATE INDEX IF NOT EXISTS frontier_sites_owner ON frontier_sites(galaxy,owner);
CREATE TABLE IF NOT EXISTS frontier_relations (
 galaxy TEXT NOT NULL, human TEXT NOT NULL, android TEXT NOT NULL,
 score INTEGER NOT NULL CHECK(score BETWEEN -100 AND 100), PRIMARY KEY(galaxy,human,android));
CREATE TABLE IF NOT EXISTS frontier_offers (
 id TEXT PRIMARY KEY, galaxy TEXT NOT NULL, player TEXT NOT NULL, body TEXT NOT NULL,
 revision INTEGER NOT NULL, defender TEXT, created INTEGER NOT NULL, expires INTEGER NOT NULL,
 state TEXT NOT NULL, choice TEXT, result TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS frontier_one_offer ON frontier_offers(galaxy,player) WHERE state='open';
CREATE TABLE IF NOT EXISTS frontier_battles (
 id TEXT PRIMARY KEY, galaxy TEXT NOT NULL, player TEXT NOT NULL, body TEXT NOT NULL,
 defender TEXT NOT NULL, site_revision INTEGER NOT NULL, state TEXT NOT NULL,
 revision INTEGER NOT NULL, tick INTEGER NOT NULL, snapshot TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS frontier_one_battle ON frontier_battles(galaxy,player) WHERE state='active';
CREATE UNIQUE INDEX IF NOT EXISTS frontier_site_lock ON frontier_battles(galaxy,body) WHERE state='active';
CREATE TABLE IF NOT EXISTS frontier_battle_control (
 battle TEXT PRIMARY KEY NOT NULL, mode TEXT NOT NULL CHECK(mode IN ('manual','assist','auto')));
CREATE TABLE IF NOT EXISTS frontier_commands (
 battle TEXT NOT NULL, request TEXT NOT NULL, payload TEXT NOT NULL,
 tick INTEGER NOT NULL, result INTEGER NOT NULL, PRIMARY KEY(battle,request));
CREATE INDEX IF NOT EXISTS frontier_command_tick ON frontier_commands(battle,tick);
CREATE TABLE IF NOT EXISTS frontier_history (
 id INTEGER PRIMARY KEY, galaxy TEXT NOT NULL, turn INTEGER NOT NULL, actor TEXT NOT NULL,
 kind TEXT NOT NULL, body TEXT, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS frontier_history_actor ON frontier_history(galaxy,actor,id);
CREATE INDEX IF NOT EXISTS frontier_expansion_history ON frontier_history(galaxy,actor,kind,turn);
CREATE TABLE IF NOT EXISTS frontier_infrastructure (
 galaxy TEXT NOT NULL, body TEXT NOT NULL,
 level INTEGER NOT NULL CHECK(typeof(level)='integer' AND level BETWEEN 1 AND 3),
 PRIMARY KEY(galaxy,body));
CREATE TABLE IF NOT EXISTS frontier_upgrades (
 galaxy TEXT NOT NULL, player TEXT NOT NULL, request TEXT NOT NULL, body TEXT NOT NULL,
 level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 3), PRIMARY KEY(galaxy,player,request));
'''

ENDGAME_SCHEMA = '''
CREATE TABLE IF NOT EXISTS frontier_battle_results (
 battle TEXT PRIMARY KEY NOT NULL, report TEXT NOT NULL);
'''


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _key(*parts):
    return sha256(_json(parts).encode()).hexdigest()


class Frontier:
    def __init__(self, economy, *, operation_ruleset=1,operation_profile=None,operation_size=None,operation_factions=None):
        self.operation_ruleset=rts_rules.validate_version(operation_ruleset)
        if self.operation_ruleset<rts_rules.WORLD_VERSION and any(
                item is not None for item in (operation_profile,operation_size,operation_factions)):
            raise ValueError('legacy rules cannot select a surface or factions')
        if operation_size is not None and (type(operation_size) is not int or operation_size not in (64,96,128,192)):
            raise ValueError('unsupported battlefield size')
        if operation_profile is not None:
            from .planetary_battlefield import PROFILES
            if not isinstance(operation_profile,str) or operation_profile not in PROFILES:
                raise ValueError('unsupported battlefield profile')
        self.operation_profile=operation_profile
        self.operation_size=operation_size
        self.operation_factions=(planetary_factions.validate_assignment(operation_factions)
                                 if self.operation_ruleset>=rts_rules.WORLD_VERSION else None)
        self.e = economy
        endgame_schema=ENDGAME_SCHEMA if self.operation_ruleset>=rts_rules.ENDGAME_VERSION else ''
        self.e.install_schema(SCHEMA + diplomacy.SCHEMA + special.SCHEMA + story.SCHEMA + stations.SCHEMA + endgame_schema)

    def _world(self, db, galaxy):
        row = db.execute('SELECT turn FROM frontier_worlds WHERE galaxy=?', (galaxy,)).fetchone()
        if row is None:
            raise ValueError('frontier not initialized')
        return row[0]

    def _actor(self, db, galaxy, player, kind='human'):
        row = db.execute('SELECT kind,next_offer FROM frontier_actors WHERE galaxy=? AND actor=?', (galaxy,player)).fetchone()
        if not row or row[0]!=kind:
            raise ValueError('actor not registered')
        return row[1]

    @staticmethod
    def _log(db, galaxy, turn, actor, kind, body=None, detail=None):
        db.execute('INSERT INTO frontier_history(galaxy,turn,actor,kind,body,detail) VALUES(?,?,?,?,?,?)', (galaxy,turn,actor,kind,body,_json(detail or {})))

    def bootstrap(self, galaxy, androids=12, protected_systems=()):
        """Bounded initial frontier (first 300 systems). Preserve generator IDs.
        Trusted caller supplies protected starter-system indices; defaults to none.
        """
        self.e._ids(galaxy)
        protected_systems=tuple(protected_systems)
        if type(androids) is not int or not 1<=androids<=50 or any(type(i) is not int or not 0<=i<SITE_SYSTEMS for i in protected_systems):
            raise ValueError('invalid frontier configuration')
        protected = sorted(set(protected_systems))
        with self.e.transaction() as db:
            world = db.execute('SELECT seed,count,generator_version FROM discovery_worlds WHERE galaxy=?',(galaxy,)).fetchone()
            if not world or world[1]<SITE_SYSTEMS or world[2]!=VERSION:
                raise ValueError('registered current-version world with 300 systems required')
            config = _json([RULESET,world[0],androids,protected])
            old = db.execute('SELECT config FROM frontier_worlds WHERE galaxy=?',(galaxy,)).fetchone()
            if old:
                if old[0]!=config: raise ValueError('frontier configuration conflict')
                return False
            db.execute('INSERT INTO frontier_worlds VALUES(?,?,0)',(galaxy,config))
            sites=[]
            for i in range(SITE_SYSTEMS):
                s=generate_system(world[0],i)
                for j,p in enumerate(s.planets):
                    if p.kind in ('rocky','ice'):
                        sites.append((galaxy,p.id,i,j,*s.position,p.resource_index,int(i in protected),None,0))
            db.executemany('INSERT INTO frontier_sites VALUES(?,?,?,?,?,?,?,?,?,?,?)', sites)
            # At most one starting colony per system, no protected starting worlds.
            candidates = sorted((s for s in sites if not s[8]),key=lambda s:_key(galaxy,s[1]))
            used=set()
            for i in range(androids):
                site=next((s for s in candidates if s[2] not in used),None)
                if site is None: raise ValueError('not enough distinct unprotected systems')
                used.add(site[2]); aid='ai-'+_key(galaxy,i)[:24]
                db.execute('INSERT INTO frontier_actors VALUES(?,?,?,?,?,?,?,?,0)',(galaxy,aid,'android',STYLES[i%len(STYLES)],site[2],100,0,1))
                db.execute('UPDATE frontier_sites SET owner=?,revision=1 WHERE galaxy=? AND body=?',(aid,galaxy,site[1]))
                self._log(db,galaxy,0,aid,'founded',site[1])
            return True

    def register_human(self, galaxy, player):
        """Trusted identity/seat adapter; no account or seat created by this call."""
        self.e._ids(galaxy,player)
        with self.e.transaction() as db:
            self._world(db,galaxy)
            old=db.execute('SELECT kind FROM frontier_actors WHERE galaxy=? AND actor=?',(galaxy,player)).fetchone()
            if old:
                if old[0]!='human':raise ValueError('actor identity conflict')
                return False
            if db.execute("SELECT count(*) FROM frontier_actors WHERE galaxy=? AND kind='human'",(galaxy,)).fetchone()[0]>=100:raise ValueError('frontier human limit')
            db.execute("INSERT INTO frontier_actors VALUES(?,?,'human','human',-1,0,0,0,0)",(galaxy,player))
            return True

    def advance_world(self, galaxy, expected_turn):
        """One trusted logical tick, not wall-clock time; retries cannot mint twice."""
        self.e._ids(galaxy)
        if type(expected_turn) is not int or expected_turn<0:raise ValueError('invalid turn')
        with self.e.transaction() as db:
            turn=self._world(db,galaxy)
            if expected_turn<turn:return turn
            if expected_turn!=turn:raise ValueError('future turn')
            actors=db.execute("SELECT actor,style,home,ore,tech,fleet FROM frontier_actors WHERE galaxy=? AND kind='android' ORDER BY actor",(galaxy,)).fetchall()
            # The entire budget check + mutation is serialized by the economy
            # transaction. Old over-limit colonies remain owned, never deleted.
            if actors:
                shift=turn%len(actors); actors=actors[shift:]+actors[:shift]
            global_limit=world_colony_limit(len(actors))
            global_owned=db.execute("""SELECT count(*) FROM frontier_sites s
                JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner
                WHERE s.galaxy=? AND a.kind='android'""",(galaxy,)).fetchone()[0]
            expanded=0
            for aid,style,home,ore,tech,fleet in actors:
                owned=db.execute("""SELECT s.body,s.x,s.y,s.z,s.resource,coalesce(i.level,0),
                    EXISTS(SELECT 1 FROM frontier_battles b WHERE b.galaxy=s.galaxy
                           AND b.body=s.body AND b.state='active')
                    FROM frontier_sites s LEFT JOIN frontier_infrastructure i
                    ON i.galaxy=s.galaxy AND i.body=s.body
                    WHERE s.galaxy=? AND s.owner=? ORDER BY s.body""",(galaxy,aid)).fetchall()
                # Add roles to existing developed android colonies without resetting
                # ownership, levels or active battle state (old saves included).
                for body,_,_,_,_,level,locked in owned:
                    if level>=2 and not locked and not db.execute('SELECT 1 FROM frontier_specializations WHERE galaxy=? AND body=?',(galaxy,body)).fetchone():
                        role=special.AI_ROLES[style];special.assign(db,galaxy,body,role)
                        self._log(db,galaxy,turn+1,aid,'specialized',body,{'role':role})
                # Infrastructure adds one ore per level, per tick, instead of
                # granting extra territory. It remains attached to the planet.
                income=sum(3+r//20+level for _,_,_,_,r,level,_ in owned)+(len(owned) if style=='merchant' else 0)
                ore=min(10000,max(0,ore+income-fleet));w=WEIGHTS[style]
                last=db.execute("""SELECT coalesce(max(turn),0) FROM frontier_history
                    WHERE galaxy=? AND actor=? AND kind IN ('founded','expanded')""",(galaxy,aid)).fetchone()[0]
                targets=[]
                if (global_owned<global_limit and expanded<MAX_NEW_COLONIES_PER_TICK
                        and can_expand(style,len(owned),turn+1,last)):
                    # Respect outstanding player colonization offers until expiry.
                    targets=db.execute("""SELECT s.body,s.x,s.y,s.z,s.resource FROM frontier_sites s
                        WHERE s.galaxy=? AND s.owner IS NULL AND s.protected=0
                        AND NOT EXISTS (SELECT 1 FROM frontier_offers o WHERE o.galaxy=s.galaxy
                            AND o.body=s.body AND o.state='open' AND o.defender IS NULL AND o.expires>?)
                        AND NOT EXISTS (SELECT 1 FROM frontier_battles b WHERE b.galaxy=s.galaxy
                            AND b.body=s.body AND b.state='active')""",(galaxy,turn)).fetchall()
                upgrade=min((o for o in owned if o[5]<MAX_INFRASTRUCTURE and not o[6]),
                            key=lambda o:(o[5],-o[4],o[0]),default=None)
                options=[]
                if tech<20 and owned:options.append((w[0]*10000//(tech+1),'research',60+20*tech))
                if fleet<100 and fleet+1<=income:options.append((w[1]*10000//(fleet+1),'fleet',45))
                if targets:options.append((w[2]*7000//max(1,len(owned)),'expand',EXPANSION_COST))
                if upgrade:options.append((w[2]*6500//(upgrade[5]+1),'develop',infrastructure_cost(upgrade[5])))
                if fleet>income and fleet>0:
                    fleet-=1
                elif options:
                    _,kind,cost=max(options)
                    cost-=special.android_discount(db,galaxy,aid,kind)
                    if ore>=cost:
                        if kind=='research':tech+=1
                        elif kind=='fleet':fleet+=1
                        elif kind=='develop':
                            body=upgrade[0]; level=upgrade[5]+1
                            self._set_infrastructure(db,galaxy,body,level)
                            if level>=2 and not db.execute('SELECT 1 FROM frontier_specializations WHERE galaxy=? AND body=?',(galaxy,body)).fetchone():
                                role=special.AI_ROLES[style];special.assign(db,galaxy,body,role)
                                self._log(db,galaxy,turn+1,aid,'specialized',body,{'role':role})
                            self._log(db,galaxy,turn+1,aid,'developed',body,{'level':level,'cost':cost})
                        else:
                            def rank(t):
                                body,x,y,z,r=t
                                dist=min(((x-a)**2+(y-b)**2+(z-c)**2 for _,a,b,c,_,_,_ in owned),default=0)
                                return (dist,-r,_key(galaxy,aid,body))
                            target=min(targets,key=rank)[0]
                            if db.execute('UPDATE frontier_sites SET owner=?,revision=revision+1 WHERE galaxy=? AND body=? AND owner IS NULL AND protected=0',(aid,galaxy,target)).rowcount!=1:
                                raise ValueError('settlement changed; tick rolled back')
                            global_owned+=1; expanded+=1
                            self._log(db,galaxy,turn+1,aid,'expanded',target)
                        ore-=cost
                db.execute('UPDATE frontier_actors SET ore=?,tech=?,fleet=? WHERE galaxy=? AND actor=?',(ore,tech,fleet,galaxy,aid))
            diplomacy.advance_android_diplomacy(db,galaxy,turn+1,self._log)
            db.execute("UPDATE frontier_contracts SET state='expired' WHERE galaxy=? AND state='open' AND expires<=?",(galaxy,turn+1))
            # Human settlements now have real economic value. Explicit ore source,
            # bounded by balance capacity; no automatic credits or repeat payout.
            incomes=db.execute("SELECT s.owner,sum(1+s.resource/25+coalesce(i.level,0)) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner LEFT JOIN frontier_infrastructure i ON i.galaxy=s.galaxy AND i.body=s.body WHERE s.galaxy=? AND a.kind='human' GROUP BY s.owner",(galaxy,)).fetchall()
            for player,income in incomes:
                amount=min(int(income),MAX_AMOUNT-self.e._balance(db,player,'ore'))
                self._credit(db,player,'ore',amount)
            for (player,resource),income in special.outputs(db,galaxy).items():
                self._credit(db,player,resource,min(income,MAX_AMOUNT-self.e._balance(db,player,resource)))
            for (player,resource),income in stations.advance(db,galaxy,turn+1,self._log).items():
                self._credit(db,player,resource,min(income,MAX_AMOUNT-self.e._balance(db,player,resource)))
            db.execute('UPDATE frontier_worlds SET turn=turn+1 WHERE galaxy=?',(galaxy,))
            db.execute("UPDATE frontier_offers SET state='expired' WHERE galaxy=? AND state='open' AND expires<=?",(galaxy,turn+1))
            return turn+1

    @staticmethod
    def _set_infrastructure(db, galaxy, body, level):
        db.execute("""INSERT INTO frontier_infrastructure VALUES(?,?,?)
            ON CONFLICT(galaxy,body) DO UPDATE SET level=excluded.level""",(galaxy,body,level))

    def upgrade_colony(self, galaxy, player, body, request):
        """Trusted identity/ownership adapter; costs ore, not client-set prices.
        Retry returns the recorded level, even after a later upgrade.
        A new request may not improve another owner's site or an active battlefield.
        """
        self.e._ids(galaxy,player,body,request)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy); self._actor(db,galaxy,player)
            prior=db.execute('SELECT body,level FROM frontier_upgrades WHERE galaxy=? AND player=? AND request=?',(galaxy,player,request)).fetchone()
            if prior:
                if prior[0]!=body:raise ValueError('upgrade request conflict')
                return prior[1]
            site=db.execute("""SELECT s.owner,coalesce(i.level,0) FROM frontier_sites s
                LEFT JOIN frontier_infrastructure i ON i.galaxy=s.galaxy AND i.body=s.body
                WHERE s.galaxy=? AND s.body=?""",(galaxy,body)).fetchone()
            if not site or site[0]!=player:raise ValueError('colony not owned')
            if db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND body=? AND state='active'",(galaxy,body)).fetchone():
                raise ValueError('colony locked by battle')
            cost=infrastructure_cost(site[1])
            if self.e._balance(db,player,'ore')<cost:raise ValueError('insufficient ore')
            level=site[1]+1
            db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='ore'",(cost,player))
            self._set_infrastructure(db,galaxy,body,level)
            db.execute('INSERT INTO frontier_upgrades VALUES(?,?,?,?,?)',(galaxy,player,request,body,level))
            self._log(db,galaxy,turn,player,'developed',body,{'level':level,'cost':cost})
            return level

    def specialize_colony(self,galaxy,player,body,role,request):
        self.e._ids(galaxy,player,body,role,request)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            result,new=special.specialize(db,galaxy,player,body,role,request,self.e._balance)
            if new:self._log(db,galaxy,turn,player,'specialized',body,{'role':result})
            return result

    def build_station(self,galaxy,player,body,kind,request):
        self.e._ids(galaxy,player,body,kind,request)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            result,new=stations.start(db,galaxy,player,body,kind,request,turn,self.e._balance)
            if new:self._log(db,galaxy,turn,player,'station_started',body,result)
            return result

    def station_view(self,galaxy,player):
        self.e._ids(galaxy,player)
        with self.e.transaction() as db:
            self._world(db,galaxy);self._actor(db,galaxy,player)
            return stations.owned(db,galaxy,player)

    def begin_campaign(self,galaxy,player,body):
        self.e._ids(galaxy,player,body)
        with self.e.transaction() as db:
            self._world(db,galaxy);self._actor(db,galaxy,player)
            return story.begin(db,galaxy,player,body)

    def advance_campaign(self,galaxy,player,request,choice):
        self.e._ids(galaxy,player,request,choice)
        with self.e.transaction() as db:
            self._world(db,galaxy);self._actor(db,galaxy,player)
            return story.advance(db,galaxy,player,request,choice,self.e._balance,self._credit)

    def campaign_view(self,galaxy,player):
        self.e._ids(galaxy,player)
        with self.e.transaction() as db:
            self._world(db,galaxy);self._actor(db,galaxy,player)
            return story.view(db,galaxy,player)

    @staticmethod
    def _credit(db, player, resource, amount):
        if amount:
            db.execute('INSERT INTO balances VALUES(?,?,?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount',(player,resource,amount))

    def _charge(self,db,player,amount):
        if self.e._balance(db,player,'credits')<amount:raise ValueError('insufficient credits')
        db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='credits'",(amount,player))

    @staticmethod
    def _relation(db,galaxy,player,android,delta=0):
        row=db.execute('SELECT score FROM frontier_relations WHERE galaxy=? AND human=? AND android=?',(galaxy,player,android)).fetchone()
        score=row[0] if row else 0
        if delta:
            score=max(-100,min(100,score+delta))
            db.execute('INSERT INTO frontier_relations VALUES(?,?,?,?) ON CONFLICT(galaxy,human,android) DO UPDATE SET score=excluded.score',(galaxy,player,android,score))
        return score

    def _offer_view(self,db,row):
        oid,g,p,body,rev,defender,created,expires=row
        options=['colonize'] if defender is None else ['negotiate','operation']
        score=self._relation(db,g,p,defender) if defender else None
        if score is not None and score>=20:options=['negotiate','trade','operation']
        if score is not None and score>=60:options=['trade'] # friendly factions do not offer conquest
        if defender and diplomacy.pact_until(db,g,p,defender)>self._world(db,g):
            options=[o for o in options if o!='operation']
        return {'id':oid,'body':body,'defender':defender,'expires':expires,'relation':score,'options':options+['decline'],
                'title':'Новый горизонт' if defender is None else 'Переговоры на границе'}

    def offer(self,galaxy,player):
        """Director: only already discovered, eligible surface bodies are offered."""
        self.e._ids(galaxy,player)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);next_offer=self._actor(db,galaxy,player)
            if db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND player=? AND state='active'",(galaxy,player)).fetchone():return None
            old=db.execute("SELECT id,galaxy,player,body,revision,defender,created,expires FROM frontier_offers WHERE galaxy=? AND player=? AND state='open'",(galaxy,player)).fetchone()
            if old:
                site=db.execute('SELECT owner,revision FROM frontier_sites WHERE galaxy=? AND body=?',(galaxy,old[3])).fetchone()
                if site==(old[5],old[4]) and turn<old[7]:
                    # Do not silently rotate a valid offer during a competing battle.
                    if db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND body=? AND state='active'",(galaxy,old[3])).fetchone():return None
                    return self._offer_view(db,old)
                db.execute("UPDATE frontier_offers SET state='expired' WHERE id=?",(old[0],))
            if turn<next_offer:return None
            owned=db.execute('SELECT count(*) FROM frontier_sites WHERE galaxy=? AND owner=?',(galaxy,player)).fetchone()[0]
            choices=db.execute("""SELECT s.body,s.owner,s.revision,s.resource FROM frontier_sites s
                JOIN player_discoveries d ON d.galaxy=s.galaxy AND d.object_id=s.body AND d.player=?
                LEFT JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner
                WHERE s.galaxy=? AND (s.owner IS NULL OR a.kind='android')
                AND NOT EXISTS (SELECT 1 FROM frontier_battles b WHERE b.galaxy=s.galaxy AND b.body=s.body AND b.state='active')""",(player,galaxy)).fetchall()
            if not choices:return None
            # Prefer peaceful founding for a newcomer, then contact with androids.
            body,defender,rev,_=min(choices,key=lambda s:(int((s[1] is not None)!=(owned>0)),_key(galaxy,player,turn,s[0])))
            oid='offer-'+_key(galaxy,player,turn,body,rev)[:32]
            # A stale offer can be regenerated only when its revision changes.
            db.execute("INSERT INTO frontier_offers VALUES(?,?,?,?,?,?,?,?, 'open',NULL,NULL)",(oid,galaxy,player,body,rev,defender,turn,turn+4))
            return self._offer_view(db,(oid,galaxy,player,body,rev,defender,turn,turn+4))

    def choose(self,galaxy,player,offer_id,choice):
        """Trusted arrival/permission validated by caller; choice and target fenced."""
        self.e._ids(galaxy,player,offer_id,choice)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            row=db.execute('SELECT id,galaxy,player,body,revision,defender,created,expires,state,choice,result FROM frontier_offers WHERE id=? AND galaxy=? AND player=?',(offer_id,galaxy,player)).fetchone()
            if not row:raise ValueError('unknown offer')
            if row[8]=='used':
                if row[9]!=choice:raise ValueError('choice already committed')
                return json.loads(row[10])
            if row[8]!='open' or turn>=row[7]:raise ValueError('offer expired')
            body,rev,defender=row[3:6]
            if choice not in self._offer_view(db,row[:8])['options']:raise ValueError('choice unavailable')
            if choice!='decline':
                site=db.execute('SELECT owner,revision FROM frontier_sites WHERE galaxy=? AND body=?',(galaxy,body)).fetchone()
                if site!=(defender,rev) or db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND body=? AND state='active'",(galaxy,body)).fetchone():raise ValueError('site changed or locked')
            result={'choice':choice,'body':body}
            if choice=='colonize':
                self._charge(db,player,COLONY_COST)
                db.execute('UPDATE frontier_sites SET owner=?,revision=revision+1 WHERE galaxy=? AND body=?',(player,galaxy,body))
            elif choice=='negotiate':
                self._charge(db,player,DIPLOMACY_COST)
                result['relation']=self._relation(db,galaxy,player,defender,20)
            elif choice=='trade':
                if self.e._balance(db,player,'ore')>MAX_AMOUNT-10:raise ValueError('ore capacity')
                if db.execute('UPDATE frontier_actors SET ore=ore-10 WHERE galaxy=? AND actor=? AND kind=\'android\' AND ore>=10',(galaxy,defender)).rowcount!=1:raise ValueError('android lacks stock')
                self._charge(db,player,30);self._credit(db,player,'ore',10)
                # Prototype: credits are a sink; no cross-currency exchange yet.
            elif choice=='operation':
                if db.execute("SELECT 1 FROM frontier_battles WHERE galaxy=? AND player=? AND state='active'",(galaxy,player)).fetchone():raise ValueError('battle already active')
                self._charge(db,player,BATTLE_COST)
                bid='battle-'+_key(offer_id)[:32]
                si,pi,seed=db.execute('SELECT s.system_index,s.planet_index,w.seed FROM frontier_sites s JOIN discovery_worlds w ON w.galaxy=s.galaxy WHERE s.galaxy=? AND s.body=?',(galaxy,body)).fetchone()
                planet=generate_system(seed,si).planets[pi]
                if planet.id!=body:raise ValueError('catalogue conflict')
                if self.operation_ruleset>=rts_rules.WORLD_VERSION:
                    op=operation_for(body,planet.kind,ruleset=self.operation_ruleset,
                                     profile=self.operation_profile,size=self.operation_size,
                                     factions=self.operation_factions)
                else:
                    op=operation_for(body,planet.kind,ruleset=self.operation_ruleset)
                db.execute("INSERT INTO frontier_battles VALUES(?,?,?,?,?,?,'active',0,0,?)",(bid,galaxy,player,body,defender,rev,encode(op)))
                result['battle']=bid
            db.execute("UPDATE frontier_offers SET state='used',choice=?,result=? WHERE id=?",(choice,_json(result),offer_id))
            db.execute('UPDATE frontier_actors SET next_offer=? WHERE galaxy=? AND actor=?',(turn+2,galaxy,player))
            self._log(db,galaxy,turn,player,choice,body,result)
            return result

    @staticmethod
    def _battle(db,battle):
        row=db.execute('SELECT galaxy,player,body,defender,site_revision,state,revision,tick,snapshot FROM frontier_battles WHERE id=?',(battle,)).fetchone()
        if not row:raise ValueError('unknown battle')
        return row

    def battle_view(self,galaxy,player,battle):
        self.e._ids(galaxy,player,battle)
        with self.e.transaction() as db:
            row=self._battle(db,battle)
            if row[:2]!=(galaxy,player):raise ValueError('unknown battle')
            op=decode(row[8])
            owner=db.execute('SELECT owner FROM frontier_sites WHERE galaxy=? AND body=?',(galaxy,row[2])).fetchone()[0]
            result={**op.view('human'),'state':row[5],'revision':row[6],'control_mode':self._control_mode(db,battle),
                    'size':op.size,'blocked':sorted(op.blocked),'deposits':sorted(op.deposits),'capture':op.capture['human'],
                    'biome':getattr(op,'biome','training'),
                    'frontier':{'body':row[2],'owner':owner,'player':player,'credits':self.e._balance(db,player,'credits')}}
            if op.ruleset>=rts_rules.ENDGAME_VERSION:
                result['result']=self._battle_result(db,battle,row,op)
            return result

    @staticmethod
    def _battle_result(db,battle,row,op):
        """Read a frozen v9 settlement report; never reconstruct it from current ownership."""
        saved=db.execute('SELECT report FROM frontier_battle_results WHERE battle=?',(battle,)).fetchone()
        if row[5]=='active':
            if saved is not None or op.winner is not None:
                raise ValueError('active battle cannot contain a settlement result')
            return None
        if saved is None:raise ValueError('missing saved battle result')
        report=json.loads(saved[0])
        reason='safety_tick_limit' if row[5]=='timeout' else op.outcome_reason
        winner={'won':'human','lost':'android','draw':'draw','timeout':None}.get(row[5])
        if (row[5] not in ('won','lost','draw','timeout')
                or not isinstance(report,dict)
                or set(report)!={'state','winner','reason','tick','owner_before','owner_after'}
                or report['state']!=row[5] or report['winner']!=winner
                or winner!=op.winner or report['reason']!=reason
                or type(report['tick']) is not int or report['tick']!=row[7] or report['tick']!=op.tick
                or any(value is not None and (not isinstance(value,str) or not 0<len(value)<=128)
                       for value in (report['owner_before'],report['owner_after']))
                or report['owner_after']!=(row[1] if row[5]=='won' else report['owner_before'])
                or (row[5]=='timeout' and (op.winner is not None or op.tick<battle_tick_limit(op)))):
            raise ValueError('invalid saved battle result')
        return report

    @staticmethod
    def _control_mode(db,battle):
        row=db.execute('SELECT mode FROM frontier_battle_control WHERE battle=?',(battle,)).fetchone()
        return row[0] if row else 'manual'

    def set_battle_control(self,galaxy,player,battle,request,revision,mode):
        """Change control only; never tick, reset units or settle ownership."""
        self.e._ids(galaxy,player,battle,request)
        if type(revision) is not int or revision<0 or not isinstance(mode,str) or mode not in planetary_autopilot.MODES:
            raise ValueError('invalid control mode')
        payload=_json([revision,'control',mode])
        with self.e.transaction() as db:
            row=self._battle(db,battle)
            if row[:2]!=(galaxy,player):raise ValueError('unknown battle')
            prior=db.execute('SELECT payload,result FROM frontier_commands WHERE battle=? AND request=?',(battle,request)).fetchone()
            if prior:
                if prior[0]!=payload:raise ValueError('request conflict')
                return prior[1]
            if row[5]!='active' or revision!=row[6]:raise ValueError('stale battle revision')
            if self._command_cost(db,battle,row[7])+1>COMMANDS_PER_TICK:raise ValueError('command budget')
            db.execute('INSERT INTO frontier_battle_control VALUES(?,?) ON CONFLICT(battle) DO UPDATE SET mode=excluded.mode',(battle,mode))
            new=revision+1
            db.execute('UPDATE frontier_battles SET revision=? WHERE id=?',(new,battle))
            db.execute('INSERT INTO frontier_commands VALUES(?,?,?,?,?)',(battle,request,payload,row[7],new))
            return new

    def command(self,galaxy,player,battle,request,revision,action,subject,target):
        """Only human intents, no client-provided tick, damage, price or outcome."""
        self.e._ids(galaxy,player,battle,request,action,subject)
        if type(revision) is not int or revision<0:raise ValueError('invalid revision')
        if action in ('build','move','harvest','attack_move','investigate') or (action=='rally' and target is not None):
            if not isinstance(target,(list,tuple)) or len(target)!=2 or any(type(v) is not int or not 0<=v<192 for v in target):raise ValueError('invalid coordinate')
            target=tuple(target)
        elif action in ('train','attack','repair','return'):self.e._ids(target)
        elif action in ('stop','hold','rally'):
            if target is not None:raise ValueError('stationary orders do not accept a target')
        else:raise ValueError('unknown action')
        payload=_json([revision,action,subject,target])
        with self.e.transaction() as db:
            row=self._battle(db,battle)
            if row[:2]!=(galaxy,player):raise ValueError('unknown battle')
            prior=db.execute('SELECT payload,result FROM frontier_commands WHERE battle=? AND request=?',(battle,request)).fetchone()
            if prior:
                if prior[0]!=payload:raise ValueError('request conflict')
                return prior[1]
            if row[5]!='active' or revision!=row[6]:raise ValueError('stale battle revision')
            if self._control_mode(db,battle)=='auto':raise ValueError('take manual or assist control first')
            if self._command_cost(db,battle,row[7])+1>COMMANDS_PER_TICK:raise ValueError('command budget')
            op=decode(row[8])
            if isinstance(target,tuple) and not op._inside(target):raise ValueError('invalid coordinate')
            if action=='build':op.build('human',subject,target)
            elif action=='train':op.train('human',subject,target)
            else:op.command('human',subject,action,target)
            new=revision+1
            db.execute('UPDATE frontier_battles SET revision=?,snapshot=? WHERE id=?',(new,encode(op),battle))
            db.execute('INSERT INTO frontier_commands VALUES(?,?,?,?,?)',(battle,request,payload,row[7],new))
            return new

    @staticmethod
    def _command_cost(db,battle,tick):
        # Existing single commands cost one; a group costs one per unit.
        payloads=db.execute('SELECT payload FROM frontier_commands WHERE battle=? AND tick=?',(battle,tick)).fetchall()
        group_actions=('group_move','group_attack','group_stop','group_hold','group_attack_move','group_investigate')
        return sum(len(p[2]) if p[1] in group_actions else 1 for p in (json.loads(row[0]) for row in payloads))

    def command_group(self,galaxy,player,battle,request,revision,units,kind,target):
        self.e._ids(galaxy,player,battle,request,kind)
        if type(revision) is not int or revision<0:raise ValueError('invalid revision')
        ids=tactical_groups.normalize_units(units)
        if kind in ('move','attack_move','investigate'):
            if not isinstance(target,(list,tuple)) or len(target)!=2 or any(type(v) is not int or not 0<=v<192 for v in target):raise ValueError('invalid coordinate')
            target=tuple(target)
        elif kind=='attack':self.e._ids(target)
        elif kind in ('stop','hold'):
            if target is not None:raise ValueError('stationary orders do not accept a target')
        else:raise ValueError('unknown group command')
        payload=_json([revision,'group_'+kind,ids,target])
        with self.e.transaction() as db:
            row=self._battle(db,battle)
            if row[:2]!=(galaxy,player):raise ValueError('unknown battle')
            prior=db.execute('SELECT payload,result FROM frontier_commands WHERE battle=? AND request=?',(battle,request)).fetchone()
            if prior:
                if prior[0]!=payload:raise ValueError('request conflict')
                return prior[1]
            if row[5]!='active' or revision!=row[6]:raise ValueError('stale battle revision')
            if self._control_mode(db,battle)=='auto':raise ValueError('take manual or assist control first')
            if self._command_cost(db,battle,row[7])+len(ids)>COMMANDS_PER_TICK:raise ValueError('command budget')
            op=decode(row[8])
            if isinstance(target,tuple) and not op._inside(target):raise ValueError('invalid coordinate')
            tactical_groups.apply(op,'human',ids,kind,target)
            new=revision+1
            db.execute('UPDATE frontier_battles SET revision=?,snapshot=? WHERE id=?',(new,encode(op),battle))
            db.execute('INSERT INTO frontier_commands VALUES(?,?,?,?,?)',(battle,request,payload,row[7],new))
            return new

    def advance_battle(self,battle,expected_tick):
        """Trusted simulation scheduler. Persist checkpoint and settlement atomically."""
        self.e._ids(battle)
        if type(expected_tick) is not int or expected_tick<0:raise ValueError('invalid tick')
        with self.e.transaction() as db:
            row=self._battle(db,battle);g,p,body,defender,site_rev,state,rev,tick,blob=row
            if expected_tick>tick:raise ValueError('future tick')
            if state!='active' or expected_tick<tick:return state
            op=decode(blob)
            mode=self._control_mode(db,battle)
            if mode!='manual':
                remaining=max(0,COMMANDS_PER_TICK-self._command_cost(db,battle,tick))
                planetary_autopilot.apply(op,mode,remaining)
            op.android_turn();op.step()
            status=('active' if op.winner is None and op.tick<battle_tick_limit(op)
                    else 'won' if op.winner=='human' else 'lost' if op.winner=='android'
                    else 'draw' if op.ruleset>=rts_rules.TACTICAL_VERSION and op.winner=='draw'
                    else 'timeout')
            if status!='active':
                if op.ruleset>=rts_rules.ENDGAME_VERSION:
                    owner_before=db.execute('SELECT owner FROM frontier_sites WHERE galaxy=? AND body=?',(g,body)).fetchone()[0]
                if status=='won':
                    updated=db.execute('UPDATE frontier_sites SET owner=?,revision=revision+1 WHERE galaxy=? AND body=? AND owner=? AND revision=?',(p,g,body,defender,site_rev)).rowcount
                    if updated!=1:raise ValueError('site ownership conflict; settlement rolled back')
                self._relation(db,g,p,defender,-20)
                detail={'battle':battle}
                if op.ruleset>=rts_rules.ENDGAME_VERSION:
                    detail['reason']='safety_tick_limit' if status=='timeout' else op.outcome_reason
                self._log(db,g,self._world(db,g),p,'battle_'+status,body,detail)
                if op.ruleset>=rts_rules.ENDGAME_VERSION:
                    report={'state':status,'winner':op.winner,'reason':detail['reason'],'tick':op.tick,
                            'owner_before':owner_before,'owner_after':p if status=='won' else owner_before}
                    db.execute('INSERT INTO frontier_battle_results VALUES(?,?)',(battle,_json(report)))
            db.execute('UPDATE frontier_battles SET state=?,revision=?,tick=?,snapshot=? WHERE id=?',(status,rev+1,op.tick,encode(op),battle))
            return status

    def diplomatic_contact(self,galaxy,player):
        self.e._ids(galaxy,player)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            return diplomacy.known_androids(db,galaxy,player,turn,self._relation)

    def offer_contract(self,galaxy,player,android):
        self.e._ids(galaxy,player,android)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            return diplomacy.offer_contract(db,galaxy,player,android,turn)

    def complete_contract(self,galaxy,player,contract):
        self.e._ids(galaxy,player,contract)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            prior=db.execute('SELECT state FROM frontier_contracts WHERE id=? AND galaxy=? AND player=?',(contract,galaxy,player)).fetchone()
            result=diplomacy.complete_contract(db,galaxy,player,contract,turn,self.e._balance,self._relation)
            if prior and prior[0]=='open':self._log(db,galaxy,turn,player,'contract_completed',None,result)
            return result

    def sign_pact(self,galaxy,player,android,request):
        self.e._ids(galaxy,player,android,request)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            return diplomacy.sign_pact(db,galaxy,player,android,request,turn,self._relation)

    def overview(self,galaxy,player):
        """Only player-known colonies and the player's own history; no hidden AI stock."""
        self.e._ids(galaxy,player)
        with self.e.transaction() as db:
            turn=self._world(db,galaxy);self._actor(db,galaxy,player)
            rows=db.execute('SELECT s.body,s.owner,s.revision,coalesce(i.level,0),sp.role FROM frontier_sites s JOIN player_discoveries d ON d.galaxy=s.galaxy AND d.object_id=s.body LEFT JOIN frontier_infrastructure i ON i.galaxy=s.galaxy AND i.body=s.body LEFT JOIN frontier_specializations sp ON sp.galaxy=s.galaxy AND sp.body=s.body WHERE s.galaxy=? AND d.player=? ORDER BY s.body',(galaxy,player)).fetchall()
            history=db.execute('SELECT turn,kind,body,detail FROM frontier_history WHERE galaxy=? AND actor=? ORDER BY id DESC LIMIT 50',(galaxy,player)).fetchall()
            return {'turn':turn,'stations':stations.owned(db,galaxy,player),'diplomacy':diplomacy.player_view(db,galaxy,player,turn,self._relation),'known_sites':[{'body':b,'owner':o,'revision':r,'infrastructure_level':level,'specialization':role} for b,o,r,level,role in rows], 'history':[{'turn':t,'kind':k,'body':b,'detail':json.loads(d)} for t,k,b,d in history]}
