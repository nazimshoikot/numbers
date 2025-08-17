#!/usr/bin/env python3
import os
import sys
from bs4 import BeautifulSoup
from collections import Counter

# Standard European roulette reds
RED_NUMBERS = {1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36}

# 1) Define your conditions here:
conditions = {
    "Red":    lambda n: n in RED_NUMBERS,
    "Black":  lambda n: n != 0 and n not in RED_NUMBERS,
    "Even":   lambda n: n != 0 and n % 2 == 0,
    "Odd":    lambda n: n % 2 == 1,
    "1–18":   lambda n: 1 <= n <= 18,
    "19–36":  lambda n: 19 <= n <= 36,
}

Y = 7  # number of Martingale steps (y)


def extract_numbers(html_path):
    """Parse a single HTML file and return the list of ints under 'History of rounds'."""
    with open(html_path, "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f, "html.parser")

    for block in soup.find_all(class_="live-game-page__block"):
        h2 = block.find("h2")
        if h2 and "History of rounds" in h2.get_text(strip=True):
            return [
                int(el.get_text(strip=True))
                for el in block.find_all(class_="roulette-number")
            ]
    raise ValueError(f"No 'History of rounds' block in {html_path!r}")


def find_true_runs(bool_seq):
    """Return a list of all True‐run lengths in the boolean sequence."""
    runs, curr = [], 0
    for b in bool_seq:
        if b:
            curr += 1
        else:
            if curr:
                runs.append(curr)
                curr = 0
    if curr:
        runs.append(curr)
    return runs


def aggregate_directory(dir_path):
    """
    Walk dir_path, find all *.html files, extract numbers,
    and aggregate run‐length freq Counters per condition.
    """
    agg = {name: Counter() for name in conditions}
    files = sorted(f for f in os.listdir(dir_path) if f.lower().endswith(".html"))
    if not files:
        print(f"[!] No .html files found in {dir_path!r}", file=sys.stderr)
        sys.exit(1)

    for fn in files:
        path = os.path.join(dir_path, fn)
        try:
            nums = extract_numbers(path)
        except Exception as e:
            print(f"[!] Skipping {fn}: {e}", file=sys.stderr)
            continue

        for name, cond in conditions.items():
            bools = [cond(n) for n in nums]
            runs  = find_true_runs(bools)
            agg[name].update(runs)

    return agg


def expected_profit(freq: Counter, x: int, y: int = Y):
    """
    Compute total profit, triggers and expectation per trigger for given freq,
    using Martingale with y steps against runs of length >= x.
    """
    triggers = sum(count for L, count in freq.items() if L >= x)
    if triggers == 0:
        return 0, 0, 0.0
    wins   = sum(count for L, count in freq.items() if x <= L < x + y)
    losses = sum(count for L, count in freq.items() if L >= x + y)
    loss_amt = 2**y - 1
    profit = wins - losses * loss_amt
    expectation = profit / triggers
    return profit, triggers, expectation


def analyze_and_write(agg, out_path):
    """Compute diff metrics and expectation for each condition and write a report."""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("Combined run‐length analysis for all HTML files\n")
        f.write("="*50 + "\n\n")

        for name, freq in agg.items():
            f.write(f"{name} runs:\n")
            # Original diff-based best margin
            best_L, best_diff = None, float('-inf')
            total  = sum(freq.values())
            for L in sorted(freq):
                count      = freq[L]
                sum_longer = sum(c for l, c in freq.items() if l > L)
                diff       = count - sum_longer
                beats      = diff > 0
                if diff > best_diff:
                    best_diff, best_L = diff, L
                f.write(
                    f"  length {L:>2}: count={count:>4}, "
                    f"sum_longer={sum_longer:>4}, "
                    f"diff={diff:>4} -> {'YES' if beats else ' no'}\n"
                )
            f.write(f"→ Best margin for {name}: length={best_L} "
                    f"(diff={best_diff}, {best_diff*100/total:.2f}%)\n\n")

            # New: expectation at y=3 for each x
            for num_bet in [3, 4]:
                f.write(f"Expectation with y={num_bet} steps (per trigger):\n")
                f.write("  x   profit   triggers   E_per_trigger\n")
                f.write("  --  -------  ---------  -------------\n")
                for x in sorted(freq):
                    profit, triggers, E = expected_profit(freq, x, num_bet)
                    f.write(f"  {x:>2}  {profit:>7}  {triggers:>9}  {E:>13.4f}\n")
                f.write("\n")

    print(f"[✓] Analysis with expectation written to {out_path!r}")


def main():
    if len(sys.argv) != 3:
        print("Usage: python analyze_dir_with_expectation.py <html_dir> <output_file>")
        sys.exit(1)

    dir_path, out_path = sys.argv[1], sys.argv[2]
    if not os.path.isdir(dir_path):
        print(f"[!] {dir_path!r} is not a directory", file=sys.stderr)
        sys.exit(1)

    agg = aggregate_directory(dir_path)
    analyze_and_write(agg, out_path)

if __name__ == "__main__":
    main()
