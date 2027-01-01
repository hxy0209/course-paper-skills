"""Two-hop Bernoulli packet loss. Pure Python, fixed seeds, no external data."""
from pathlib import Path
from decimal import Decimal
import hashlib
import argparse
import csv
import io
import json
import random

HERE = Path(__file__).resolve().parent
SEED = 21012026
REPEATS = 20
PACKETS = 5000
RAW, PLOT = 'counts.csv','loss.csv'


def encode(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows(rows)
    return stream.getvalue().encode('utf-8')


def run():
    raw = [['LinkLoss_pct','Run','Seed','Packets','FirstHopLost','SecondOnlyLost','Delivered']]
    data = [['LinkLoss_pct','Theory_pct','Simulation_pct']]
    for k in range(11):
        loss = 0
        for rep in range(REPEATS):
            seed = SEED + 100*k + rep
            draw = random.Random(seed).random
            first, second = 0, 0
            for _ in range(PACKETS):
                a, b = draw(), draw()
                if a < k/100:
                    first += 1
                elif b < k/100:
                    second += 1
            raw.append([k,rep+1,seed,PACKETS,first,second,PACKETS-first-second])
            loss += first + second
        actual = Decimal(loss)*100/(REPEATS*PACKETS)
        theory = Decimal(2*k)-Decimal(k*k)/100
        assert 0 <= actual <= 100
        data.append([k,format(theory, ".2f"),format(actual, ".3f")])
    return {RAW:encode(raw), PLOT:encode(data)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    opt = ap.add_mutually_exclusive_group(required=True)
    opt.add_argument('--check',action='store_true')
    opt.add_argument('--out',type=Path,help='fresh directory for new CSV files')
    args = ap.parse_args()
    results = run()
    if args.out:
        args.out.mkdir(exist_ok=False,parents=True)
        for name, content in results.items():
            (args.out/name).write_bytes(content)
        print('Created', args.out)
        return
    for name,content in results.items():
        if (HERE/name).read_bytes()!=content:
            raise SystemExit('Reproduction mismatch: '+name)
    row=json.loads((HERE/'figure-index.json').read_text(encoding='utf-8'))['figures'][0]
    if row['sha256']!=hashlib.sha256(results[PLOT]).hexdigest():
        raise SystemExit('Plot hash mismatch')
    print('PASS: 220 runs, 1100000 packets, regenerated CSVs and plot digest')
    print(results[PLOT].decode('utf-8').strip())


if __name__ == '__main__':
    main()
