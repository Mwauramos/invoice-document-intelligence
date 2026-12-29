"""Real CORD v2 test partition. Never publish images, OCR rows or individual labels."""
from pathlib import Path
import csv, io, json, os, subprocess, hashlib, argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

def recognize(item):
    i,data,cache=item
    dest=cache/f"{i}.json"
    if dest.exists():
        return
    img=Image.open(io.BytesIO(data)).convert('RGB')
    img.thumbnail((1600,2200))
    buf=io.BytesIO()
    img.save(buf,format='PNG')
    raw=subprocess.run(['tesseract','stdin','stdout','-l','eng','--psm','6','tsv'],input=buf.getvalue(),
                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=60,env=dict(os.environ,OMP_THREAD_LIMIT='1'))
    lines=defaultdict(list)
    for w in csv.DictReader(io.StringIO(raw.stdout.decode()),delimiter='\t',quoting=csv.QUOTE_NONE):
        if w['level']=='5' and w['text'].strip():
            lines[w['line_num'],w['block_num'],w['par_num']].append([w['text'],float(w['conf']),int(w['left'])/img.width,
                int(w['top'])/img.height,int(w['width'])/img.width,int(w['height'])/img.height])
    dest.write_text(json.dumps(list(lines.values())))
def prepare(path,cache):
    import pyarrow.parquet as pq
    cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    assert len(pq.read_table(path,columns=['ground_truth']))==100
    with ThreadPoolExecutor(3) as pool:
        i=0
        for batch in pq.ParquetFile(path).iter_batches(batch_size=10,columns=['image']):
            list(pool.map(recognize,[(i+j,r['image']['bytes'],cache) for j,r in enumerate(batch.to_pylist()) if i+j>=6]))
            i+=len(batch)


def score(path, cache, indices):
    import pyarrow.parquet as pq
    from .ocr import Word, Line, Region
    from .phase3 import rank
    from .phase4 import idr_fields, rupiah
    labels = pq.read_table(path, columns=['ground_truth'])['ground_truth']
    output = {field:{'eligible':0,'layout':{'correct':0,'emitted':0},'idr':{'correct':0,'emitted':0}} for field in ('total','tax')}
    for i in indices:
        rows = json.loads((cache/f'{i}.json').read_text())
        lines = [Line(tuple(Word(t, Region(page=1,x=x,y=y,w=w,h=h),c) for t,c,x,y,w,h in row)) for row in rows]
        fields,_ = rank({'tesseract':lines})
        preds = {'layout':{k:rupiah(v.value) for k,v in fields.items()},'idr':idr_fields(lines)}
        gt = json.loads(labels[i].as_py())['gt_parse']
        for field,section,name in [('total','total','total_price'),('tax','sub_total','tax_price')]:
            part = gt.get(section)
            truth = rupiah(part.get(name)) if isinstance(part,dict) else None
            if truth is None:
                continue
            stats = output[field]
            stats['eligible'] += 1
            for method,values in preds.items():
                stats[method]['emitted'] += int(values.get(field) is not None)
                stats[method]['correct'] += int(values.get(field)==truth)
    return output


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('path',type=Path)
    p.add_argument('cache',type=Path)
    p.add_argument('--final',action='store_true')
    args=p.parse_args()
    digest=hashlib.sha256(args.path.read_bytes()).hexdigest()
    if digest!='51c65f1788faff392abe2a0b55b023eb23e9be551c509138eaa3a832514224e7':
        raise ValueError('Unexpected test partition')
    prepare(args.path,args.cache)
    ids=range(20,100) if args.final else range(6,20)
    print(json.dumps(dict(sha256=digest,documents=len(ids),start=ids.start,stop_exclusive=ids.stop,
                          tesseract=subprocess.check_output(['tesseract','--version']).decode().splitlines()[0],
                          metrics=score(args.path,args.cache,ids)),indent=2))
