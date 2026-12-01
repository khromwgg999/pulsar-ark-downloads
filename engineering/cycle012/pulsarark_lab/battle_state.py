"""Versioned private checkpoints for the existing deterministic Operation.
Only trusted server-owned storage can be decoded. Never accept a client checkpoint.
"""
import json
from dataclasses import asdict
from .planetary_operations import Operation, Entity

VERSION = 1


def encode(op):
    return json.dumps({
        **({'biome':op.biome} if getattr(op,'biome','training')!='training' else {}),
        'version': VERSION, 'size': op.size, 'blocked': sorted(op.blocked),
        'tick': op.tick, 'serial': op._serial, 'entities': [{k:v for k,v in asdict(e).items() if k!='repair_ready' or v!=0} for e in op.entities.values()],
        'credits': op.credits, 'queues': op.queues, 'winner': op.winner,
        'control': op.control, 'capture': op.capture,
        'deposits': [[list(p), v] for p,v in sorted(op.deposits.items())],
    }, sort_keys=True, separators=(',', ':'))


def decode(blob):
    d = json.loads(blob)
    if d['version'] != VERSION:
        raise ValueError('unsupported battle checkpoint')
    op = Operation(d['size'], [tuple(p) for p in d['blocked']])
    if 'biome' in d:op.biome=d['biome']
    op.tick, op._serial = d['tick'], d['serial']
    op.credits, op.queues = d['credits'], d['queues']
    op.winner, op.control, op.capture = d['winner'], d['control'], d['capture']
    op.deposits = {tuple(p):v for p,v in d['deposits']}
    op.entities = {}
    for e in d['entities']:
        e['pos'] = tuple(e['pos'])
        if e['order'] is not None:
            kind, target = e['order']
            e['order'] = (kind, tuple(target) if kind in ('move', 'harvest') else target)
        op.entities[e['id']] = Entity(**e)
    return op
