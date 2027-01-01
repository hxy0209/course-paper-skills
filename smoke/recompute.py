"""Two-hop store-and-forward example. Python 3, standard library only."""
import argparse
import csv
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RAW = "delay-raw.csv"
PLOT = "delay-stack.csv"
FIELDS = ("Category", "Propagation_us", "Transmission_us")
RATES = (10, 100, 1000)  # Mbit/s, shared by both links
PACKET_BYTES = 1200
HOPS = 2
PROPAGATION_US = 500  # total for both links
EXPECTED = (Decimal("2420"), Decimal("692"), Decimal("519.2"))


def encode_csv(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows(rows)
    return stream.getvalue().encode("utf-8")


def calculate():
    raw = [("Rate_Mbit_s", "Packet_B", "Hops", "Propagation_us",
            "Per_hop_transmission_us", "Transmission_us", "Total_us")]
    plot = [FIELDS]
    for rate, expected in zip(RATES, EXPECTED):
        # One Mbit/s is one bit per microsecond.
        per_hop = Decimal(8 * PACKET_BYTES) / rate
        tx = HOPS * per_hop
        total = PROPAGATION_US + tx
        if tx < 0 or PROPAGATION_US < 0 or total != expected:
            raise ValueError("independent check failed at %s Mbit/s" % rate)
        raw.append((rate, PACKET_BYTES, HOPS, PROPAGATION_US, per_hop, tx, total))
        plot.append(("%s Mbit/s" % rate, PROPAGATION_US, tx))
        print("%4d Mbit/s   %s + %s = %s us" % (rate, PROPAGATION_US, tx, total))
    return {RAW: encode_csv(raw), PLOT: encode_csv(plot)}


def check(expected):
    index = json.loads((HERE / "figure-index.json").read_text(encoding="utf-8-sig"))
    origins = [item for item in index["figures"] if item["id"] == "F02"]
    if len(origins) != 1:
        raise ValueError("expected one F02 entry")
    record = origins[0]
    required = {"kind": "origin", "type": "theory", "data": PLOT, "raw": RAW,
                "code": Path(__file__).name}
    for key, value in required.items():
        if record.get(key) != value:
            raise ValueError("F02.%s should be %s" % (key, value))
    mapped = [(col["name"], col["unit"]) for col in record["columns"]]
    if mapped != list(zip(FIELDS, ("类别", "µs", "µs"))):
        raise ValueError("unexpected F02 column order or units")
    for name, content in expected.items():
        actual = (HERE / name).read_bytes()
        if name == PLOT and sha256(actual).hexdigest() != record["sha256"]:
            raise ValueError("F02.sha256 does not match " + name)
        if actual != content:
            raise ValueError(name + " differs from recalculation (use UTF-8, LF)")
    print("PASS: both CSV files, F02 mapping and plot SHA-256")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="read-only verification")
    mode.add_argument("--out", type=Path, metavar="NEW_DIR",
                      help="write only the two CSV files to a new directory")
    args = parser.parse_args()
    tables = calculate()
    print("SHA-256  %s  %s" % (sha256(tables[PLOT]).hexdigest(), PLOT))
    if args.check:
        check(tables)
    else:
        args.out.mkdir(exist_ok=False)
        for name, content in tables.items():
            (args.out / name).write_bytes(content)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as problem:
        print("FAIL:", problem, file=sys.stderr)
        sys.exit(1)
