from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path,PurePosixPath
from zipfile import ZipFile

from PIL import Image

from .dataset import load,verify
from .phase2_eval import partitions
from .phase3_eval import INPUT,split,lock
from .phase2_extract import valid_nif


def audit():
    digests=verify(INPUT)
    manifest_hash,rows=load(INPUT)
    counters=Counter()
    tax=Counter()
    vendors=Counter()
    fields=Counter()
    with ZipFile(INPUT/"1_Images.zip") as images,ZipFile(INPUT/"2_Annotations_Json.zip") as labels:
        mapping={PurePosixPath(path).stem:path for path in labels.namelist() if path.endswith(".txt")}
        for row in rows:
            data=images.read(row["member"])
            assert sha256(data).hexdigest()==row["sha256"]
            with Image.open(BytesIO(data)) as img:
                assert img.size==(row["width"],row["height"])
                counters[img.format]+=1
            entry=json.loads(labels.read(mapping[PurePosixPath(row["member"]).stem]).decode("utf-8-sig"))
            seller=(entry.get("nif_seller") or "").strip()
            if seller:
                vendors[seller]+=1
            for field,value in entry.items():
                if str(value or "").strip().casefold() not in {"","nan","null","none","-","?"}:
                    fields[field]+=1
            for field in ("nif_seller","nif_buyer"):
                if valid_nif((entry.get(field) or "").strip()):
                    tax[field]+=1
    old=partitions(rows)
    current=split(rows)
    groups=lambda s:{r["layout_group"] for r in s}
    result={"documents":len(rows),"manifest_sha256":manifest_hash,"sources":digests,"image_formats":counters,
            "source_language":"Portuguese per publisher metadata; individual document language not adjudicated",
            "annotation_present_source_keys":fields,"checksum_valid_tax_reference_counts":tax,
            "seller_reference_cluster_count":len(vendors),"largest_seller_reference_counts":sorted(vendors.values(),reverse=True)[:5],
            "image_dimensions":dict(Counter(f'{r["width"]}x{r["height"]}' for r in rows)),
            "contrast_proxy":dict(Counter(r["quality"] for r in rows)),
            "phase1_partition_group_counts":{part:len(groups([r for r in rows if r["partition"]==part])) for part in ("train","development","heldout")},
            "exact_duplicates":sum(r["excluded_duplicate"] for r in rows),
            "phase2_final_count":len(old["final"]),
            "phase3_sample":{name:{"cases":len(sample),"groups":len(groups(sample)),"sha256":lock(sample)}
                            for name,sample in current.items()},
            "final_matches_prior_phase2_final":len({r["id"] for r in current["final"]}&{r["id"] for r in old["final"]}),
            "dev_validation_group_overlap":len(groups(current["development"])&groups(current["validation"])),
            "dev_final_group_overlap":len(groups(current["development"])&groups(current["final"])),
            "validation_final_group_overlap":len(groups(current["validation"])&groups(current["final"]))}
    Path("reports/phase3-audit.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(result["documents"],result["image_formats"],result["phase3_sample"])


if __name__=="__main__":
    audit()

