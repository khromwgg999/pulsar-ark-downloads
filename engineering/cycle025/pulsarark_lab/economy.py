"""SQLite lab: atomic positive integer resource transfers and retry protection.
Trusted application calls only. No public credit/mint endpoint.
"""
import sqlite3
from contextlib import contextmanager

MAX_AMOUNT = 10**15
SCHEMA = '''
CREATE TABLE IF NOT EXISTS balances (
 owner TEXT NOT NULL, resource TEXT NOT NULL,
 amount INTEGER NOT NULL CHECK(typeof(amount)='integer' AND amount BETWEEN 0 AND 1000000000000000),
 PRIMARY KEY(owner,resource));
CREATE TABLE IF NOT EXISTS transfers (
 id TEXT PRIMARY KEY NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL,
 resource TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0));
'''


class Economy:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ':memory:':
            raise ValueError('file database required')
        self.install_schema(SCHEMA)

    def install_schema(self, schema):
        """Trusted static schema only; executescript must own its transaction."""
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            db.executescript("BEGIN IMMEDIATE;\n" + schema + "\nCOMMIT;")
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path,timeout=15,isolation_level=None)
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _ids(*ids):
        if any(not isinstance(i,str) or not i.strip() or len(i)>128 for i in ids):
            raise ValueError('invalid identifier')

    @staticmethod
    def _balance(db, owner, resource):
        row=db.execute('SELECT amount FROM balances WHERE owner=? AND resource=?',(owner,resource)).fetchone()
        return row[0] if row else 0

    def balance(self, owner, resource):
        self._ids(owner,resource)
        with self.transaction() as db:
            return self._balance(db,owner,resource)

    def seed_account(self, owner, resource, amount):
        """One-time trusted fixture/bootstrap operation; never exposed to players."""
        self._ids(owner,resource)
        if type(amount) is not int or not 0 <= amount <= MAX_AMOUNT:
            raise ValueError('invalid amount')
        with self.transaction() as db:
            db.execute('INSERT INTO balances VALUES(?,?,?)',(owner,resource,amount))

    def transfer(self, request_id, authenticated_sender, recipient, resource, amount):
        self._ids(request_id,authenticated_sender,recipient,resource)
        if authenticated_sender == recipient or type(amount) is not int or not 0 < amount <= MAX_AMOUNT:
            raise ValueError('invalid transfer')
        args=(authenticated_sender,recipient,resource,amount)
        with self.transaction() as db:
            old=db.execute('SELECT sender,recipient,resource,amount FROM transfers WHERE id=?',(request_id,)).fetchone()
            if old:
                if old != args:
                    raise ValueError('request id conflict')
                return 'already_applied'
            if self._balance(db,authenticated_sender,resource) < amount:
                raise ValueError('insufficient balance')
            if self._balance(db,recipient,resource)+amount > MAX_AMOUNT:
                raise ValueError('recipient balance overflow')
            db.execute('UPDATE balances SET amount=amount-? WHERE owner=? AND resource=?',(amount,authenticated_sender,resource))
            db.execute('INSERT INTO balances VALUES(?,?,?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount',(recipient,resource,amount))
            db.execute('INSERT INTO transfers VALUES(?,?,?,?,?)',(request_id,*args))
            return 'applied'
