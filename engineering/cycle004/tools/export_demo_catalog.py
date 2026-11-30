"""Generate the offline Godot MultiMesh preview catalog (not the live world)."""
import argparse
import json
from pathlib import Path
from pulsarark_lab.universe import export_galaxy, MIN_GALAXY_SYSTEMS

def export(path, seed='PulsarArk-Preview-003', count=MIN_GALAXY_SYSTEMS):
    g=export_galaxy(seed,count)
    for s in g['systems']: s.pop('planets')
    Path(path).write_text(json.dumps(g,separators=(',',':')),encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',default='godot_addon/pulsarark_visuals/demo_galaxy.json')
    p.add_argument('--seed',default='PulsarArk-Preview-003')
    p.add_argument('--count',type=int,default=MIN_GALAXY_SYSTEMS)
    a=p.parse_args(); export(a.out,a.seed,a.count)
