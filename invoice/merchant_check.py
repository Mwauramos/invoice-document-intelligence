"""SROIE receipt transfer check. Publish aggregate results only."""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path

DIGEST = '6f88c537f3eaac955e2d1c59d3c269a9e83a30836c92efcd82b0e9d467f814cf'


def group(row):
    return re.sub('[^A-Z0-9]', '', ''.join(w['text'].upper() for w in row if w['label']=='company'))


def selection(rows):
    # Exclude all identities seen in the six rows inspected for schema and layout.
    seen = {group(row) for row in rows[:6]} | {''}
    first = {}
    for idx, row in enumerate(rows):
        key = group(row)
        if key not in seen:
            first.setdefault(key,idx)
    ordered=sorted(first,key=lambda k:hashlib.sha256(k.encode()).digest())
    return {first[k] for k in ordered[:60]}


def acquire(source,cache):
    import pyarrow.parquet as pq
    from PIL import Image
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    if hashlib.sha256(source.read_bytes()).hexdigest()!=DIGEST:
        raise ValueError('Unexpected data revision')
    rows=pq.read_table(source,columns=['ocr'])['ocr'].to_pylist()
    selected=selection(rows)
    if len(selected)!=60:
        raise ValueError('Insufficient merchant labels')
    engine=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1)
    cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    for idx,batch in enumerate(pq.ParquetFile(source).iter_batches(batch_size=1,columns=['image'])):
        if idx not in selected: continue
        out=cache/f'{idx}.json'
        if out.exists(): continue
        image=Image.open(io.BytesIO(batch.to_pylist()[0]['image']['bytes'])).convert('RGB')
        image.thumbnail((1200,1600))
        raw,_=engine(np.asarray(image)[:,:,::-1].copy())
        out.write_text(json.dumps([dict(text=text,box=box) for box,text,confidence in raw or []]))
    return rows,selected


def money(value):
    m=re.fullmatch(r'(?:RM\s*)?(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})',value.strip().upper())
    if m:
        return int(m[1].replace(',',''))*100+int(m[2])


def box(token):
    xs,ys=zip(*token['box'])
    return min(xs),max(xs),(min(ys)+max(ys))/2,max(1,max(ys)-min(ys))


def predict(tokens,baseline=False):
    candidates=[]
    for token in tokens:
        s=token['text'].strip().upper()
        if not re.match(r'^(?:GRAND\s*)?TOTAL\b|^AMOUNT DUE\b',s):continue
        if re.search(r'QTY|EXCL|ITEM|DISCOUNT|CHANGE|SAVING|TENDER|^TOTAL\s+(?:GST|TAX|ROUNDING)',s):continue
        left,right,mid,height=box(token)
        rank=2 if re.search('ROUNDED|INCL|GRAND|DUE',s) else 1 if 'AMOUNT' in s else 0
        inline=re.search(r'(?<![\d.,-])(?:RM\s*)?\d[\d,]*\.\d\d$',s)
        if inline and money(inline[0]) is not None:
            candidates.append((rank,money(inline[0])))
        for candidate in tokens:
            value=money(candidate['text'])
            if value is None:continue
            x,_,y,h=box(candidate)
            if x>=right-0.1*height and abs(y-mid)<=.65*max(h,height):
                candidates.append((rank,value))
    if not candidates:return None
    if baseline:return candidates[0][1]
    best=max(r for r,v in candidates)
    answers={v for r,v in candidates if r==best}
    return answers.pop() if len(answers)==1 else None


def score(rows,selected,cache):
    result={key:dict(correct=0,emitted=0) for key in ('first_match','prioritised','reference_text')}
    eligible=0
    for idx in sorted(selected):
        row=rows[idx]
        labels=[money(w['text']) for w in row if w['label']=='total']
        if len(labels)!=1 or labels[0] is None:continue
        eligible+=1
        tokens=json.loads((cache/f'{idx}.json').read_text())
        reference=[dict(text=w['text'],box=w['box']) for w in row]
        for key,answer in [('first_match',predict(tokens,True)),('prioritised',predict(tokens)),('reference_text',predict(reference))]:
            result[key]['correct']+=int(answer==labels[0])
            result[key]['emitted']+=int(answer is not None)
    return dict(sha256=DIGEST,selected=len(selected),distinct_labels=len(set(group(rows[i]) for i in selected)),
                eligible=eligible,results=result)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('cache',type=Path)
    args=p.parse_args()
    rows,selected=acquire(args.source,args.cache)
    print(json.dumps(score(rows,selected,args.cache),indent=2))
