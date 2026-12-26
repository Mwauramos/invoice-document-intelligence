"""Audit indexed runtime pins and explicitly verify the separate Pillow source pin."""
from importlib.metadata import version
from pathlib import Path
from subprocess import run
from sys import executable
from tempfile import TemporaryDirectory
import re

PILLOW_COMMIT="f1d7ae17507a9131ee5f7599dd045a6ef4d40e08"
PILLOW_SHA256="df52016021bf423b62e56a09d5feb303d3ff429c320df4b2dbe7dff6bff25e05"


def audit():
    provenance=Path("/build-provenance")
    lines=(provenance/"requirements.txt").read_text().splitlines()
    source=next(line for line in lines if line.startswith("Pillow @ "))
    expected=f"Pillow @ https://codeload.github.com/python-pillow/Pillow/tar.gz/{PILLOW_COMMIT}#sha256={PILLOW_SHA256}"
    if source!=expected or version("pillow")!="13.1.0.dev0":
        raise RuntimeError("pillow_source_provenance_mismatch")
    digest=(provenance/"pillow-wheel.sha256").read_text().split()[0]
    if not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise RuntimeError("pillow_wheel_provenance_missing")
    indexed=[line for line in lines if line and line!=source]
    with TemporaryDirectory() as temp:
        lock=Path(temp)/"indexed-runtime.txt"
        lock.write_text("\n".join(indexed)+"\n")
        run([executable,"-m","pip_audit","--strict","--no-deps","--disable-pip","-r",str(lock),
             "--progress-spinner","off"],check=True)
    print("Python runtime index audit passed; Pillow separately pinned to the upstream fix.")
    print(f"Source SHA-256 {PILLOW_SHA256}; built wheel SHA-256 {digest}")


if __name__=="__main__":
    audit()
