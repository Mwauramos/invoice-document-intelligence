"""Cruz & Castelli source lock, private corpus profiling and deterministic partitions."""
import argparse
from collections import Counter
from hashlib import md5, sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from statistics import median
from urllib.request import urlopen
from zipfile import ZipFile

from PIL import Image,ImageFilter,ImageOps,ImageStat

from .extract import amount, date_value

URL="https://zenodo.org/api/records/6371710/files/"
LOCK={
    "1_Images.zip":(410222137,"5109286806b96db32da7d6206051ee61"),
    "2_Annotations_Json.zip":(290214,"941deec66609f158cfd7ce5add75a17b"),
}
BENCHMARK="cruz-castelli-6371710-v1"
REFERENCE={"date":"date","reference":"invoice_number","total":"total","tax":"iva_amount"}


def digests(path):
    weak=md5(usedforsecurity=False)
    strong=sha256()
    with path.open("rb") as file:
        while chunk:=file.read(1024*1024):
            weak.update(chunk)
            strong.update(chunk)
    return weak.hexdigest(),strong.hexdigest()


def verify(root):
    results={}
    for name,(size,digest) in LOCK.items():
        path=root/name
        if path.stat().st_size!=size:
            raise ValueError("dataset_size_mismatch")
        actual,sha=digests(path)
        if actual!=digest:
            raise ValueError("dataset_checksum_mismatch")
        results[name]={"bytes":size,"publisher_md5":digest,"local_sha256":sha}
    return results


def acquire(root):
    root.mkdir(exist_ok=True,parents=True)
    for name,(size,digest) in LOCK.items():
        path=root/name
        if path.exists():
            continue
        incoming=path.with_suffix(".part")
        with urlopen(URL+name+"/content",timeout=75) as response, incoming.open("wb") as file:
            count=0
            while chunk:=response.read(1024*1024):
                count+=len(chunk)
                if count>size:
                    raise ValueError("dataset_size_mismatch")
                file.write(chunk)
        if incoming.stat().st_size!=size or digests(incoming)[0]!=digest:
            raise ValueError("dataset_checksum_mismatch")
        incoming.replace(path)
    return verify(root)


def reference(obj):
    result={}
    for key, source in REFERENCE.items():
        value=(obj.get(source) or "").strip()
        if not value or value.casefold() in {"nan","null","none","n/a","-","?"}:
            continue
        if key=="date":
            value=date_value(value)
        if key in {"total","tax"}:
            number=amount(value)
            value=str(number) if number is not None else None
        if value:
            result[key]=value
    return result


def book(archive, extensions):
    matches={}
    for item in archive.infolist():
        name=PurePosixPath(item.filename)
        if not item.is_dir() and name.suffix.lower() in extensions:
            if name.stem in matches or item.file_size>24*1024*1024:
                raise ValueError("unexpected_archive_member")
            matches[name.stem]=item.filename
    return matches


def features(raw):
    with Image.open(BytesIO(raw)) as image:
        width,height=image.size
        gray=ImageOps.grayscale(image)
        gray.thumbnail((192,192))
        quality=ImageStat.Stat(gray).stddev[0]
        sharp=ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).stddev[0]
        hash_grid=gray.resize((9,8),Image.Resampling.LANCZOS).tobytes()
        difference=0
        for row in range(8):
            for col in range(8):
                index=row*9+col
                difference=(difference<<1)|int(hash_grid[index]>hash_grid[index+1])
        angles={}
        for angle in (-6,-3,0,3,6):
            rotated=gray.rotate(angle,fillcolor=255)
            w,h=rotated.size
            box=rotated.crop((w//8,h//8,w-w//8,h-h//8)).resize((1,h))
            row_means=list(box.tobytes())
            avg=sum(row_means)/len(row_means)
            angles[angle]=sum((x-avg)**2 for x in row_means)
        skew=max(angles,key=angles.get)
    return width,height,round(quality,2),round(sharp,2),skew,difference


def data(root, aggregate_file):
    sources=verify(root)
    profiles=[]
    counts=Counter()
    with ZipFile(root/"1_Images.zip") as images, ZipFile(root/"2_Annotations_Json.zip") as annotations:
        files=book(images,{".png",".jpeg",".jpg",".tif",".tiff"})
        labels=book(annotations,{".txt"})
        for key in sorted(files):
            raw=images.read(files[key])
            digest=sha256(raw).hexdigest()
            annotation=json.loads(annotations.read(labels[key]).decode("utf-8-sig")) if key in labels else {}
            width,height,contrast,sharp,skew,phash=features(raw)
            vendor=(annotation.get("nif_seller") or "").strip()
            if not vendor or vendor.casefold() in {"nan","null","none","-","0","?"}:
                vendor=(annotation.get("company") or "").strip().casefold()
            row=dict(id=digest[:24],sha256=digest,source=BENCHMARK,member=files[key],
                     width=width,height=height,language="pt",document_type="unlabelled",annotation=key in labels,
                     processing_status="profiled",quality="low_contrast" if contrast<27 else "ordinary_contrast",
                     contrast=contrast,sharpness=sharp,skew_bin=skew,phash=phash,
                     vendor=vendor or "unknown:"+digest,reference=reference(annotation))
            counts.update(row["reference"].keys())
            for field,source in REFERENCE.items():
                if str(annotation.get(source) or "").strip() and field not in row["reference"]:
                    counts["unparsed_"+field]+=1
            profiles.append(row)

    parents=list(range(len(profiles)))
    def find(index):
        while index!=parents[index]:
            parents[index]=parents[parents[index]]
            index=parents[index]
        return index
    def merge(a,b):
        parents[find(b)]=find(a)

    groups={}
    near_pairs=0
    exact=Counter(row["sha256"] for row in profiles)
    for i,row in enumerate(profiles):
        vendor=row["vendor"]
        merge(i,groups.setdefault(vendor,i))
        for j,prev in enumerate(profiles[:i]):
            if row["sha256"]==prev["sha256"]:
                merge(i,j)
                continue
            aspect=row["width"]*prev["height"]/(row["height"]*prev["width"])
            if .91<aspect<1.10 and (row["phash"]^prev["phash"]).bit_count()<=4:
                merge(i,j)
                near_pairs+=1

    components={}
    for i,row in enumerate(profiles):
        components.setdefault(find(i),[]).append(row)
    targets={part:len(profiles)*fraction for part,fraction in (("train",.65),("development",.17),("heldout",.18))}
    bins=Counter()
    seen=set()
    for component in sorted(components.values(),key=lambda grp:(-len(grp),min(r["sha256"] for r in grp))):
        partition=max(targets,key=lambda part:(targets[part]-bins[part])/targets[part])
        bins[partition]+=len(component)
        for row in component:
            row["partition"]=partition
            row["layout_group"]=min(r["sha256"] for r in component)[:12]
            row["excluded_duplicate"]=row["sha256"] in seen
            seen.add(row["sha256"])
            del row["vendor"],row["phash"]
    raw="".join(json.dumps(row,sort_keys=True,ensure_ascii=False)+"\n" for row in sorted(profiles,key=lambda row:row["id"])).encode()
    (root/"manifest.jsonl").write_bytes(raw)
    (root/"manifest.sha256").write_text(sha256(raw).hexdigest()+"\n",encoding="ascii")
    report=dict(source=BENCHMARK,sources=sources,images=len(files),annotations=len(labels),paired=len(files.keys()&labels.keys()),
                references=dict(counts),field_labels=list(REFERENCE),type_labels_available=False,line_item_labels_available=False,
                exact_duplicate_files=sum(count-1 for count in exact.values()),perceptual_candidate_pairs=near_pairs,
                group_count=len(components),largest_groups=sorted(map(len,components.values()),reverse=True)[:5],
                partitions=dict(bins),width_px=[min(p["width"] for p in profiles),median(p["width"] for p in profiles),max(p["width"] for p in profiles)],
                height_px=[min(p["height"] for p in profiles),median(p["height"] for p in profiles),max(p["height"] for p in profiles)],
                contrast=dict(Counter(p["quality"] for p in profiles)),skew_bins=dict(Counter(p["skew_bin"] for p in profiles)),
                manifest_sha256=sha256(raw).hexdigest())
    aggregate_file.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf8")
    print(json.dumps({key:report[key] for key in ("images","paired","partitions","references","group_count")}))
    return report


def load(root):
    path=root/"manifest.jsonl"
    raw=path.read_bytes()
    digest=sha256(raw).hexdigest()
    if digest!=(root/"manifest.sha256").read_text().strip():
        raise ValueError("manifest_checksum_mismatch")
    return digest,[json.loads(row) for row in raw.splitlines()]


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("task",choices=("acquire","verify","profile"))
    parser.add_argument("--root",type=Path,default=Path(".private"))
    args=parser.parse_args()
    if args.task=="profile":
        data(args.root,Path("reports/dataset-profile.json"))
    else:
        print(json.dumps((acquire if args.task=="acquire" else verify)(args.root),indent=2))
