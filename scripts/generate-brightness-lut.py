"""Generate monotonic per-panel light/DBV samples from the full RAW sweep.

Run explicitly with the maintained kernel output header path. No raw frames are
discarded. PAVA pools only adjacent monotonicity violations with equal weights.
"""
import argparse
import csv
import hashlib
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('output',type=Path)
p.add_argument('--measurements',type=Path,required=True)
a=p.parse_args()
root=a.measurements
sources={
    'top':['photo-top-full-20261125/raw-summary.csv','photo-top-full-20261125-fast/raw-summary.csv'],
    'bottom':['photo-bottom-full-20261125/raw-summary.csv'],
}
text=['/* SPDX-License-Identifier: GPL-2.0-only */',
      '/* Generated from Thor RAW measurements, 2026-11-25, ISO50 1/160s.',
      ' * Relative light normalized independently per panel; not absolute nits.',
      ' * Equal-weight PAVA; linear interpolation. Below first measured nonzero',
      ' * DBV is an interpolation policy, not a measured transfer function.']
for paths in sources.values():
    for path in paths:
        text.append(' * '+hashlib.sha256((root/path).read_bytes()).hexdigest()+' '+Path(path).parent.name)
text+=[' */','#ifndef __PANEL_THOR_BRIGHTNESS_DATA_H','#define __PANEL_THOR_BRIGHTNESS_DATA_H','']
for name, paths in sources.items():
    rows=[]
    for path in paths:
        with (root/path).open() as f: rows+=list(csv.DictReader(f))
    rows.sort(key=lambda r:int(r['percent']))
    assert [int(r['percent']) for r in rows]==list(range(101))
    values=[max(0,float(r['dark_subtracted_mean'])) for r in rows]
    blocks=[]
    for i,v in enumerate(values):
        blocks.append([i,i,v,1])
        while len(blocks)>1 and blocks[-2][2]/blocks[-2][3]>blocks[-1][2]/blocks[-1][3]:
            b=blocks.pop();c=blocks.pop();blocks.append([c[0],b[1],c[2]+b[2],c[3]+b[3]])
    for start,end,total,count in blocks:
        values[start:end+1]=[total/count]*(end-start+1)
    maximum=3413 if name=='top' else 65535
    text+=['static const struct thor_brightness_point thor_'+name+'_brightness[] = {']
    for i,v in enumerate(values):
        text.append('\t{ %d, %d },'%(round(v/values[-1]*1000000),round(maximum*i/100)))
    text+=['};','']
text+=['#endif','']
a.output.write_text('\n'.join(text))
