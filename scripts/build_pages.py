"""Собирает автономную версию демонстрации для статического хостинга."""

import argparse
import base64
import hashlib
import io
import shutil
import tarfile
import urllib.request
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.27.7"
ARCHIVE = f"https://registry.npmjs.org/pyodide/-/pyodide-{VERSION}.tgz"
SHA512 = "RUSVJlhQdfWfgO9hVHCiXoG+nVZQRS5D9FzgpLJ/VcgGBLSAKoPL8kTiOikxbHQm1kRISeWUBdulEgO26qpSRA=="
RUNTIME_FILES = (
    "pyodide.js",
    "pyodide.asm.js",
    "pyodide.asm.wasm",
    "python_stdlib.zip",
    "pyodide-lock.json",
)
LICENSES = {
    "Pyodide-LICENSE.txt": (
        f"https://raw.githubusercontent.com/pyodide/pyodide/{VERSION}/LICENSE",
        "1f256ecad192880510e84ad60474eab7589218784b9a50bc7ceee34c2b91f1d5",
    ),
    "CPython-LICENSE.txt": (
        "https://raw.githubusercontent.com/python/cpython/v3.12.7/LICENSE",
        "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf",
    ),
}


def download(url: str) -> bytes:
    """Читает данные сборки. Во время работы демонстрации этот код не вызывается."""
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def build(cache: Path | None = None) -> Path:
    """Копирует явный список файлов, проверяя контрольную сумму среды Python."""
    target = ROOT / "dist"
    vendor = target / "vendor/pyodide"
    vendor.mkdir(parents=True, exist_ok=True)
    data = cache.read_bytes() if cache else download(ARCHIVE)
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != SHA512:
        raise ValueError("Контрольная сумма архива Pyodide не совпала.")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for name in RUNTIME_FILES:
            stream = archive.extractfile(f"package/{name}")
            if stream is None:
                raise ValueError(f"Файл {name} отсутствует в поставке.")
            (vendor / name).write_bytes(stream.read())
    for name, (url, digest) in LICENSES.items():
        content = download(url)
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"Контрольная сумма {name} не совпала.")
        (vendor / name).write_bytes(content)
    for name in ("index.html", "style.css", "app.js"):
        shutil.copyfile(ROOT / "web" / name, target / name)
    shutil.copyfile(ROOT / "scripts/pages-runtime.js", target / "runtime.js")
    shutil.copyfile(ROOT / "scripts/worker.js", target / "worker.js")
    package = sorted((ROOT / "methodist").glob("*.py")) + [
        ROOT / "config/catalog.json",
        ROOT / "dataset.json",
        ROOT / "catalog.json",
    ]
    with ZipFile(target / "methodist.zip", "w") as bundle:
        for p in package:
            info = ZipInfo(p.relative_to(ROOT).as_posix(), date_time=(2020, 1, 1, 0, 0, 0))
            bundle.writestr(info, p.read_bytes(), compress_type=ZIP_DEFLATED)
    (target / ".nojekyll").touch()
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="использовать ранее скачанный npm-архив")
    print(build(parser.parse_args().archive))
