"""Download the "Give Me Some Credit" training data without a Kaggle account.

Kaggle needs a sign-in, so this uses OpenML's public copy of the same 150,000
labelled rows (https://www.openml.org/d/46929), checks it arrived intact and
saves it with Kaggle's column names to ml/data/cs-training.csv.

Usage: python ml/fetch_data.py
"""

from __future__ import annotations

import hashlib
import io
import urllib.request

import pandas as pd

from train import DATA_PATH, RAW_COLS

URL = "https://www.openml.org/data/v1/download/22125240/GiveMeSomeCredit.arff"
MD5 = "6d013a631b97b13d5372f097697e25a1"  # published by OpenML for this file


def main() -> None:
    if DATA_PATH.exists():
        print(f"{DATA_PATH} is already there.")
        return
    try:
        with urllib.request.urlopen(URL, timeout=60) as response:
            raw = response.read()
    except OSError as e:
        raise SystemExit(f"Could not download the dataset: {e}")
    if hashlib.md5(raw).hexdigest() != MD5:
        raise SystemExit("The downloaded dataset does not match its published checksum.")
    rows = raw.decode().split("@DATA", 1)[1]
    df = pd.read_csv(io.StringIO(rows), header=None, na_values="?",
                     names=["SeriousDlqin2yrs", *RAW_COLS])
    df["SeriousDlqin2yrs"] = df["SeriousDlqin2yrs"].str.strip("'\" ").map({"No": 0, "Yes": 1})
    df.index += 1
    DATA_PATH.parent.mkdir(exist_ok=True)
    partial = DATA_PATH.with_suffix(".partial")
    df.to_csv(partial)
    partial.replace(DATA_PATH)
    print(f"Saved {len(df):,} rows to {DATA_PATH}")


if __name__ == "__main__":
    main()
