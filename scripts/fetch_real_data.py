"""Download the three public datasets used for calibration and testing into data/real/.

  python -m scripts.fetch_real_data

All three are from the UCI Machine Learning Repository under CC BY 4.0 (see simulator/realdata.py).
About 110 MB. The files are git-ignored.
"""
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "real"
SOURCES = {
    "hydraulic": "https://archive.ics.uci.edu/static/public/447/condition+monitoring+of+hydraulic+systems.zip",
    "power": "https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip",
    "building": "https://archive.ics.uci.edu/static/public/374/appliances+energy+prediction.zip",
}

if __name__ == "__main__":
    for name, url in SOURCES.items():
        folder = ROOT / name
        if folder.exists() and any(folder.iterdir()):
            print(f"{name}: already there")
            continue
        folder.mkdir(parents=True, exist_ok=True)
        archive = ROOT / f"{name}.zip"
        print(f"{name}: downloading ...")
        urllib.request.urlretrieve(url, archive)
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder)
        archive.unlink()
        print(f"{name}: done")
