"""Measured platform leverage, recomputed from the repositories (GCP-02): how much of each service A2C generated and
how much of that is still byte-identical, how much E2A each service uses, and how much of reconciliation is
cloud-specific.

    python landscape/leverage_stats.py [DIR_WITH_THE_CLONED_REPOSITORIES, default: the parent of this repository]

Nothing here is estimated: every number is a count of files or non-blank, non-comment lines in a checked-out repository
(the A2C manifest records the SHA-256 of each file as generated). What the numbers cannot say is in
docs/engineering/product/platform-leverage.md."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

BASE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
SERVICES = (("assistant", "enterprise-finance-genai-assistant", "genai-assistant-service"),
            ("settlement", "financial-settlement-platform", "settlement-service"),
            ("audit-ai", "financial-settlement-platform", "audit-ai-service"),
            ("reconciliation", "payment-reconciliation-engine", "reconciliation-service"))


def loc(path) -> int:
    try:
        return sum(1 for line in open(path, encoding="utf-8") if line.strip() and not line.strip().startswith("#"))
    except (OSError, UnicodeDecodeError):
        return 0


def tracked(repo, prefix):
    out = subprocess.run(["git", "-C", str(BASE / repo), "ls-files", prefix], capture_output=True, text=True).stdout
    return out.split()


def generated_vs_handwritten():
    print("A2C manifest: files generated, and what they are now (sha256 compared with the file in the working tree)")
    print(f"{'service':16}{'generated':>10}{'unchanged':>11}{'modified':>10}{'missing':>9}{'  hand-written code files':>26}{'  their lines':>13}")
    total = dict(gen=0, same=0, mod=0, gone=0, hand=0, handloc=0)
    for name, repo, svc in SERVICES:
        files = json.load(open(BASE / repo / svc / ".a2c" / "manifest.json"))["files"]
        same = mod = gone = 0
        for rel, digest in files.items():
            path = BASE / repo / rel
            if not path.exists():
                gone += 1
            elif hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                same += 1
            else:
                mod += 1
        code = [t for t in tracked(repo, svc) if t.endswith((".py", ".java")) and re.search(r"/(src|tests?)/", t)]
        hand = [t for t in code if t not in files]
        handloc = sum(loc(BASE / repo / t) for t in hand)
        print(f"{name:16}{len(files):>10}{same:>11}{mod:>10}{gone:>9}{len(hand):>26}{handloc:>13}")
        for key, v in zip(total, (len(files), same, mod, gone, len(hand), handloc)):
            total[key] += v
    print(f"{'total':16}{total['gen']:>10}{total['same']:>11}{total['mod']:>10}{total['gone']:>9}{total['hand']:>26}{total['handloc']:>13}")
    print(f"unchanged: {100 * total['same'] / total['gen']:.0f}% of generated files, modified {100 * total['mod'] / total['gen']:.0f}%, "
          f"missing (moved or removed) {100 * total['gone'] / total['gen']:.0f}%")


USAGE = tuple(x for x in SERVICES if x[0] != "settlement") + (("o2c", "order-to-cash-agentic-ai", "o2c-agent-service"),)


def e2a_usage():
    print("\nE2A names imported by each Python service (source only)")
    pat = re.compile(r"^from (e2a(?:_adapters|_simulated_llm)?(?:\.\w+)*) import (.+)$", re.M)
    union = set()
    for name, repo, svc in USAGE:
        names, statements = set(), 0
        for rel in tracked(repo, f"{svc}/src"):
            if rel.endswith(".py"):
                for m in pat.finditer((BASE / repo / rel).read_text(encoding="utf-8")):
                    statements += 1
                    names |= {n.split(" as ")[0].strip() for n in re.split(r",\s*", m.group(2).strip("() "))}
        union |= names
        print(f"  {name:16} {statements:>3} import statements, {len(names):>3} distinct E2A names")
    e2a = BASE / "e2a-framework"
    core = sum(loc(p) for p in (e2a / "reference" / "e2a").glob("*.py"))
    adapters = sum(loc(p) for p in (e2a / "adapters" / "e2a_adapters").rglob("*.py"))
    print(f"  distinct E2A names used by the four Python services: {len(union)}; "
          f"E2A itself: {core} lines (core) and {adapters} lines (cloud adapters), written once")


def cloud_move():
    repo, svc = "payment-reconciliation-engine", "reconciliation-service"
    files = [f for f in tracked(repo, f"{svc}/src") if f.endswith(".py")]
    aws = [f for f in files if re.search(r"/repository\.py$|lambda_entry", f)]
    gcp = [f for f in files if re.search(r"repository_firestore|/gcp\.py$", f)]
    shared = [f for f in files if f not in aws and f not in gcp]
    n = lambda fs: sum(loc(BASE / repo / f) for f in fs)
    total = n(files)
    print(f"\nReconciliation, AWS reference and Google Cloud binding (source lines of Python in src)")
    print(f"  AWS-specific   {n(aws):>5}  {[os.path.basename(f) for f in aws]}")
    print(f"  GCP-specific   {n(gcp):>5}  {[os.path.basename(f) for f in gcp]}")
    print(f"  shared         {n(shared):>5}  ({len(shared)} files)  = {100 * n(shared) / total:.0f}% of {total}")
    tf = lambda d: sum(loc(p) for p in (BASE / repo / svc / d).glob("*.tf"))
    print(f"  Terraform lines: AWS {tf('infra')}, Google Cloud {tf('infra/gcp')}")


if __name__ == "__main__":
    generated_vs_handwritten()
    e2a_usage()
    cloud_move()
