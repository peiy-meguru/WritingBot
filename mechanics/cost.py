"""Whole-pack retail ledger. Price probes never count towards a complete quote."""
import csv
from decimal import Decimal
import json
from pathlib import Path

CAP=Decimal('60.00')
IDS=set('board xrail yrail motor supply servo belt wheel support idler wood ax5 ax8 fix bond anchor zhead spring pen limit leaf cut wire passive shop freight'.split())


def load(name):
    with Path('docs',name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def packs(r):
    n,b=int(r['need']),int(r['per_pack'])
    if min(n,b)<1:raise ValueError(r['id'])
    return (n+b-1)//b


def ledger(rows):
    missing=[]; subtotal=Decimal('0.00')
    for r in rows:
        if not r['retail_cny']:
            missing.append(r['id']);continue
        price=Decimal(r['retail_cny'])
        if (not price.is_finite() or price<0 or
            (r['group']!='service' and (not price or not r['record']))):
            raise ValueError(r['id'])
        subtotal+=packs(r)*price
    return dict(quoted_subtotal=subtotal,missing=missing,total=None if missing else subtotal,
                within_60=not missing and subtotal<=CAP)


def run():
    rows=load('r2-bom.csv')
    if len(rows)!=len(IDS) or {r['id'] for r in rows}!=IDS:raise ValueError('incomplete BOM or duplicate row')
    if any((r['id'] in ('board','xrail','yrail'))!=(r['group']=='owned') or
           (r['id'] in ('shop','freight'))!=(r['group']=='service') for r in rows):
        raise ValueError('invalid ownership or service classification')
    prices=load('r2-estimates.csv')
    report=dict(currency='CNY',as_of='2026-12-20',cap=CAP,packs={r['id']:packs(r) for r in rows})
    for key,reuse in [('full',False),('additional',True)]:
        basket=[r for r in rows if not (reuse and r['group']=='owned')]
        hardware=[r for r in basket if r['group']!='service']
        entry=report[key]=dict(hardware=ledger(hardware),with_services=ledger(basket),probes={})
        for case in ('lower','page','reference'):
            overrides={p['id']:p['price'] for p in prices if p['case']==case}
            core=[r for r in hardware if r['group'] in ('core','owned') or r['id']=='wood']
            probe=sum(packs(r)*Decimal(overrides.get(r['id'],r['page_cny'])) for r in core)
            entry['probes'][case]=dict(unverified_subset=probe,remaining_for_other_parts=CAP-probe)
        print(key,entry['hardware'],entry['probes'])
    target=Path('results/r2s/budget.json')
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2,default=str))


if __name__=='__main__':run()
