#!/usr/bin/env python3
"""헤드리스 크로미움 실행에 필요한 데비안 공유 라이브러리를 사용자 영역(/workspace/.libs)에 푼다.

데비안 trixie(main/amd64) Packages 색인에서 정확한 파일명을 받아 내려받으므로
호스트 glibc(2.41)와 맞는 버전이 들어간다.
"""
import io
import lzma
import os
import re
import tarfile
import urllib.request

INDEX = "https://deb.debian.org/debian/dists/trixie/main/binary-amd64/Packages.xz"
DEST = "/workspace/.libs"
WANT = [
    "libnspr4", "libnss3", "libnssutil3", "libsmime3",
    "libatk1.0-0t64", "libatk-bridge2.0-0t64", "libatspi2.0-0t64",
    "libdbus-1-3", "libxcomposite1", "libxdamage1", "libxfixes3", "libxrandr2",
    "libxkbcommon0", "libxext6", "libxrender1", "libxres1", "libxi6", "libxtst6",
    "libasound2t64", "libglib2.0-0t64",
]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def ar_members(data):
    assert data[:8] == b"!<arch>\n", "ar 형식 아님"
    off = 8
    while off + 60 <= len(data):
        hdr = data[off:off + 60]
        name = hdr[0:16].decode().strip().rstrip("/")
        size = int(hdr[48:58].decode().strip())
        yield name, data[off + 60:off + 60 + size]
        off += 60 + size + (size % 2)


def extract(deb):
    for name, body in ar_members(deb):
        if not name.startswith("data.tar"):
            continue
        if name.endswith(".zst"):
            import zstandard
            raw = zstandard.ZstdDecompressor().decompress(body, max_output_size=300 * 1024 * 1024)
            tf = tarfile.open(fileobj=io.BytesIO(raw), mode="r:")
        elif name.endswith(".xz"):
            tf = tarfile.open(fileobj=io.BytesIO(body), mode="r:xz")
        elif name.endswith(".gz"):
            tf = tarfile.open(fileobj=io.BytesIO(body), mode="r:gz")
        else:
            tf = tarfile.open(fileobj=io.BytesIO(body), mode="r:")
        with tf:
            tf.extractall(DEST, filter="data")
        return True
    return False


def main():
    os.makedirs(DEST, exist_ok=True)
    raw = lzma.decompress(get(INDEX)).decode("utf-8", "replace")
    blocks = raw.split("\n\n")
    chosen = {}
    for b in blocks:
        m = re.search(r"^Package: (\S+)$", b, re.M)
        if not m or m.group(1) not in WANT:
            continue
        f = re.search(r"^Filename: (\S+)$", b, re.M)
        if not f:
            continue
        chosen[m.group(1)] = f.group(1)
    print(f"· 색인에서 {len(chosen)}/{len(WANT)}개 패키지 확인")
    for pkg in WANT:
        fn = chosen.get(pkg)
        if not fn:
            print("· 색인에 없음", pkg)
            continue
        try:
            data = get("https://deb.debian.org/debian/" + fn)
            extract(data)
            print("· 받음", fn.split("/")[-1])
        except Exception as e:
            print("· 실패", pkg, e)


if __name__ == "__main__":
    main()
