"""Small dependency-install helper: fetch a compatible wheel from a simple index.

Only used because pip's temporary directories cannot be written from this
restricted Windows workspace.  Extraction is a plain zipfile extractall.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin


def fetch(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "finrag-homework/1.0"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as f:
        total = int(r.headers.get("Content-Length", "0") or 0)
        got = 0
        last = time.time()
        while True:
            b = r.read(256 * 1024)
            if not b:
                break
            f.write(b)
            got += len(b)
            if time.time() - last > 5:
                print(f"  {got/1e6:.2f}/{total/1e6:.2f} MB  {got/1e6/(time.time()-t):.2f} MB/s", flush=True)
                last = time.time()
    print(f"downloaded {dest.name}: {got/1e6:.2f} MB in {time.time()-t:.1f}s", flush=True)


def pick(html: str, pkg: str, wanted: str | None = None) -> str:
    links = re.findall(r'href=["\']([^"\']+)["\']', html)
    wheels = sorted(set(l for l in links if l.split("#")[0].endswith(".whl")))
    # Prefer cp312-win_amd64, then abi3-win_amd64, then any; never source tarballs.
    def score(l: str) -> tuple[int, int, str]:
        n = l.split("#")[0].rsplit("/", 1)[-1].lower()
        if "win_amd64" not in n and "none-any" not in n:
            return (0, 0, n)
        if "cp312-cp312-win_amd64" in n:
            s = 100
        elif "abi3-win_amd64" in n:
            s = 80
        elif "py3-none-any" in n:
            s = 70
        elif "py2.py3-none-any" in n:
            s = 69
        else:
            s = 10
        if "musllinux" in n or "manylinux" in n or "macosx" in n:
            s = 0
        return (s, 0, n)
    if not wheels:
        raise RuntimeError("no wheel links found")
    def version(l: str) -> tuple:
        n = l.split("#")[0].rsplit("/", 1)[-1]
        v = n.split("-")[1]
        return tuple(int(x) if x.isdigit() else x for x in re.split(r"[.+-]", v))

    if wanted:
        wheels = [w for w in wheels if w.split("#")[0].rsplit("/", 1)[-1].split("-")[1] == wanted]
        if not wheels:
            raise RuntimeError(f"version {wanted} not among wheels")
    best = max(wheels, key=lambda w: (score(w)[0], version(w)))
    if score(best)[0] == 0:
        raise RuntimeError("no compatible wheel; options: " + "; ".join(wheels[-10:]))
    return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--mirror", default="https://mirrors.aliyun.com/pypi/simple/")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "build" / "wheels"))
    ap.add_argument("--url")
    ap.add_argument("--version")
    ap.add_argument("--index-only", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    index = urljoin(args.mirror.rstrip("/") + "/", args.package + "/")
    if args.url:
        link = args.url
    else:
        req = urllib.request.Request(index, headers={"User-Agent": "finrag-homework/1.0"})
        html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        link = pick(html, args.package, args.version)
    url = urljoin(index, link)
    name = link.split("#")[0].rsplit("/", 1)[-1]
    print("url", url, flush=True)
    if not args.index_only:
        fetch(url, out / name)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
