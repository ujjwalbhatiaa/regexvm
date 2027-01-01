"""Compare regexvm against Python's re on membership and capture workloads."""
import random
import re
import string
import time

from regexvm import Regex

random.seed(7)
TEXT = "".join(random.choice(string.ascii_lowercase + " ") for _ in range(200_000))
PATTERNS = [
    r"[a-z]+x",
    r"(ab)+c",
    r"a(b|c)*d",
    r"[^aeiou ]{5}",
]


def timeit(fn, repeats=5):
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best


def main() -> None:
    print(f"{'pattern':<16}{'regexvm ms':>12}{'re ms':>10}{'ratio':>8}")
    for pat in PATTERNS:
        ours = Regex(pat)
        theirs = re.compile(pat)
        a = timeit(lambda: ours.search(TEXT))
        b = timeit(lambda: theirs.search(TEXT))
        print(f"{pat:<16}{a*1000:>12.2f}{b*1000:>10.2f}{a/b:>8.1f}x")


if __name__ == "__main__":
    main()
