"""Optional CORD replay. All cached rows must stay private."""
import io, json, hashlib
from pathlib import Path

def read(path, cache, start, end):
    import pyarrow.parquet as pq
    import numpy as np
    from PIL import Image
    from rapidocr_onnxruntime import RapidOCR
    engine=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1)
    cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    for i,row in enumerate(pq.ParquetFile(path).iter_batches(batch_size=1,columns=['image'])):
        if i>=end: break
        target=cache/f'{i}.json'
        if i<start or target.exists(): continue
        img=Image.open(io.BytesIO(row.to_pylist()[0]['image']['bytes'])).convert('RGB')
        img.thumbnail((1200,1600))
        results,_=engine(np.asarray(img)[:,:,::-1].copy())
        words=[]
        for box,text,confidence in results or []:
            xs,ys=zip(*box)
            words.append([text,confidence,min(xs)/img.width,min(ys)/img.height,
                          (max(xs)-min(xs))/img.width,(max(ys)-min(ys))/img.height])
        target.write_text(json.dumps(words))


def paired(words):
    """Associate an explicit caption with a right-aligned amount at the same height."""
    from .phase4 import rupiah
    import re, unicodedata
    from collections import defaultdict
    candidates=defaultdict(set)
    for text,confidence,x,y,w,h in words:
        label=unicodedata.normalize('NFKC',text).lower().strip()
        if confidence<.55 or re.search(r'sub|kemb|keab|bayar|cash|tender|diskon|discount|payment|change|qty',label):
            continue
        match=re.match(r'^\W*(grand\s*total|total|jumlah|tax|ppn|pajak|pb[1il])(?=\W|\d|$)',label)
        if not match: continue
        key=match[1]
        key='grand' if key.startswith('grand') else 'total' if key in ('total','jumlah') else 'tax'
        tail=re.sub(r'\([^)]*\)|\d+(?:[.,]\d+)?\s*%', '', label[match.end():]).strip(' :=-')
        values=set()
        if tail and (n:=rupiah(tail)) is not None and n>=100:
            values.add(n)
        for raw,prob,left,top,width,height in words:
            if prob<.60 or left<x+w*.75 or abs(top+height/2-y-h/2)>.66*max(h,height):
                continue
            n=rupiah(re.sub(r'\s+','',raw).strip(':='))
            if n is not None and n>=100:
                values.add(n)
        candidates[key].update(values)
    if candidates.get('grand'):
        candidates['total']=candidates.pop('grand')
    out={k:next(iter(v)) for k,v in candidates.items() if len(v)==1}
    if 'tax' in out and 'total' in out and out['tax']>=out['total']:
        del out['tax']
    return out


def evaluate(path,cache,indices):
    import pyarrow.parquet as pq
    from .phase4 import rupiah
    labels=pq.read_table(path,columns=['ground_truth'])['ground_truth']
    stats={k:dict(eligible=0,emitted=0,correct=0) for k in ['total','tax']}
    for i in indices:
        pred=paired(json.loads((cache/f'{i}.json').read_text()))
        gt=json.loads(labels[i].as_py())['gt_parse']
        for field,section,name in [('total','total','total_price'),('tax','sub_total','tax_price')]:
            part=gt.get(section)
            truth=rupiah(part.get(name)) if isinstance(part,dict) else None
            if truth is None: continue
            stats[field]['eligible']+=1
            stats[field]['emitted']+=int(field in pred)
            stats[field]['correct']+=int(pred.get(field)==truth)
    return stats


if __name__=='__main__':
    import argparse
    from .receipt_benchmark import prepare,score
    parser=argparse.ArgumentParser()
    parser.add_argument('path',type=Path)
    parser.add_argument('private',type=Path)
    args=parser.parse_args()
    digest=hashlib.sha256(args.path.read_bytes()).hexdigest()
    if digest!='0d0f6dac11fdcc549de2746aa9f53136a3bc22a2a1aff2b0b847f7622ad60c15':
        raise ValueError('Unexpected CORD validation file')
    tess=args.private/'valcache'
    rapid=args.private/'newocr'
    prepare(args.path,tess)
    read(args.path,rapid,6,100)
    ids=range(6,100)
    baseline=score(args.path,tess,ids)
    result=evaluate(args.path,rapid,ids)
    for k,v in result.items():
        assert v['eligible']==baseline[k]['eligible']
    print(json.dumps(dict(documents=len(ids),start=6,stop_exclusive=100,sha256=digest,
                          tesseract=baseline,rapidocr_paired=result),indent=2))
