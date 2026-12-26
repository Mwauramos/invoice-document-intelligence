"""Assemble a clean source/demo snapshot using an explicit public allowlist."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED,ZipFile

ROOT_FILES={".dockerignore",".env.example",".github/workflows/checks.yml",".gitignore","Dockerfile",
            "README.md","requirements.txt","requirements-dev.txt"}
ALLOWED={
    "invoice":{".py",".html",".js",".css"},"tests":{".py"},"docs":{".md"},"reports":{".md",".json"},
    "visuals":{".png"},"demo":{".html",".js",".css",".json",".png"},
}
REPORTS={"dataset-profile.json","reference-check.json","frozen-config.json","development.json","heldout.json",
         "integration.json","validation.md","failure-analysis.md"}
REPORTS |= {"phase2-development.json","phase2-validation.json","phase2-final.json","phase2-diagnostic.json",
            "phase2-freeze.json","phase2-platform.json","phase2-identity.json","phase2-validation.md","phase2-onnx.json","phase2-onnx-bundled.json"}
ROOT_FILES |= {".github/workflows/pages.yml","Dockerfile.ocr","requirements-ocr.txt"}
REPORTS |= {"phase3-audit.json","phase3-cord.json","phase3-development.json","phase3-freeze.json",
            "phase3-final.json","phase3-legacy-ocr.json","phase3-platform.json","phase3-validation.json",
            "phase3-technical.md"}
IMAGE_NAMES={"overview.png","intake.png","inspector.png","lines.png","review.png","evaluation.png","audit.png","inspector-mobile.png"}
IMAGE_NAMES |= {"validation.png","duplicates.png","analytics.png"}
SECRETS=re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}|\b[A-Za-z]:[\\/]+Users[\\/]+",re.I)


def build(root,output):
    names=set(ROOT_FILES)
    for folder,extensions in ALLOWED.items():
        for path in (root/folder).rglob("*"):
            relative=path.relative_to(root)
            if not path.is_file() or any(part.startswith(".") or part=="__pycache__" for part in relative.parts):
                continue
            if path.is_symlink() or path.suffix not in extensions or path.stat().st_size>5*1024*1024:
                raise ValueError("unexpected_public_artifact")
            if folder=="reports" and path.name not in REPORTS:
                raise ValueError("unreviewed_report")
            if folder=="demo" and path.suffix==".png" and relative.as_posix()!="demo/assets/synthetic-invoice.png":
                raise ValueError("unreviewed_demo_image")
            if folder=="visuals" and path.name not in IMAGE_NAMES:
                raise ValueError("unreviewed_screenshot")
            names.add(relative.as_posix())
    if not REPORTS<={Path(name).name for name in names if name.startswith("reports/")}:
        raise ValueError("missing_release_reports")
    if not IMAGE_NAMES<={Path(name).name for name in names if name.startswith("visuals/")}:
        raise ValueError("missing_release_screenshots")
    contents={}
    for name in sorted(names):
        path=root/name
        data=path.read_bytes()
        if path.suffix!=".png":
            text=data.decode("utf8")
            if SECRETS.search(text):
                raise ValueError(f"unsafe_text_in_release: {name}")
            if path.suffix==".md":
                for link in re.findall(r"\]\(([^()]+)\)",text):
                    if link.startswith(("https://","http://","mailto:","#")):
                        continue
                    relative=(path.parent/link.split("#")[0]).resolve().relative_to(root.resolve()).as_posix()
                    if relative not in names:
                        raise ValueError(f"link_missing_from_release: {name}: {relative}")
        contents[name]=data
    if "demo/fixture.json" not in contents or b"fixture-2026-01" not in contents["demo/fixture.json"]:
        raise ValueError("static_fixture_not_verified")
    output.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(output,"w",ZIP_DEFLATED,compresslevel=7) as archive:
        for name,data in contents.items():
            archive.writestr(name,data)
    with ZipFile(output) as archive:
        assert archive.testzip() is None and list(contents)==archive.namelist()
        assert all(archive.read(name)==data for name,data in contents.items())
    digest=sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".sha256").write_text(f"{digest}  {output.name}\n",encoding="ascii")
    output.with_name("release-inventory.txt").write_text(
        "".join(f"{sha256(data).hexdigest()}  {name}\n" for name,data in contents.items()),encoding="utf8")
    print(len(contents),"files verified;",digest)
    return contents


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    build(Path.cwd(),parser.parse_args().output)
