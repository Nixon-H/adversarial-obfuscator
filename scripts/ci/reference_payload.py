"""Reference payload for CI native-carrier verification.

NON-SENSITIVE by design: this file is compiled on public CI runners to
validate the build/distribution infrastructure. It exercises enough surface
(dataclasses, arithmetic, string work, a main guard) to prove the compiled
extension is a faithful carrier, without containing anything confidential.
The exit-printed token lets the import test prove module init actually ran.
"""


def classify(rows):
    out = []
    for r in rows:
        score = sum(r) / max(len(r), 1)
        out.append({"mean": round(score, 4), "high": score > 50})
    return out


def main():
    rows = [[10, 20, 30], [90, 95, 100], [1, 2, 3]]
    result = classify(rows)
    total = sum(int(x["mean"]) for x in result)
    print("reference-payload-ok:%d" % total)


if __name__ == "__main__":
    main()
