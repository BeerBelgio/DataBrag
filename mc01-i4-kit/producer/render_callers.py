#!/usr/bin/env python3
"""Render exact-ref caller files in stdout; no repository or authority changes."""
import argparse,re
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('approved_des_sha');a=p.parse_args()
if not re.fullmatch('[a-f0-9]{40}',a.approved_des_sha):p.error('exact 40-hex DES candidate pin required')
t=Path(__file__).with_name('mc01-attribution-caller.yml.template').read_text();assert t.count('DES_ACCEPTED_SHA')==2
print(t.replace('DES_ACCEPTED_SHA',a.approved_des_sha),end='')
