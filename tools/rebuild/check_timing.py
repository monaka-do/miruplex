"""Per-run diagnostic timings only. Never use a timing row as proof of success."""
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
from time import perf_counter
from threading import Lock

_WRITE = Lock()


@contextmanager
def measure(path, command):
    if path is None:
        yield
        return
    args = list(map(str, command))
    label = Path(args[0]).name
    if label.startswith("python") or label in ("node", "sh"):
        label = next((Path(arg).name for arg in args[1:] if not arg.startswith("-")), label)
    elif label in ("cargo", "npm") and len(args) > 1:
        label += " " + args[1]
    start = perf_counter()
    ok = False
    try:
        yield
        ok = True
    finally:
        row = dict(check=label, seconds=round(perf_counter() - start, 6), ok=ok)
        with _WRITE, path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")


def compare(before, after):
    def totals(rows):
        counts, seconds = Counter(), Counter()
        for row in rows:
            if row["ok"] is not True or not 0 <= row["seconds"] < float("inf"):
                raise ValueError("failed check or invalid duration")
            counts[row["check"]] += 1
            seconds[row["check"]] += row["seconds"]
        return counts, seconds

    counts, old = totals(before)
    current, new = totals(after)
    if not counts or counts != current:
        raise ValueError("empty or different command counts")
    return [dict(check=k, runs=counts[k], before=old[k], after=new[k])
            for k in sorted(counts, key=old.get, reverse=True)]


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()

    def read(folder, name):
        return map(json.loads, (folder / name).read_text(encoding="utf-8").splitlines())

    result = {}
    for name in ("timings.jsonl", "rebuild.timings.jsonl"):
        result[name] = compare(read(args.before, name), read(args.after, name))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
