"""
load_test.py - how many files per minute can one machine process, and does the
queue stay correct when several workers run at once?

  python ops/load_test.py                 # 100 synthetic files, 2 workers
  python ops/load_test.py 300 4           # 300 files, 4 workers

Runs in a throw-away folder. Checks: every file processed exactly once, no job
left behind, audit chain intact. Writes output/load_test_report.md.
Numbers depend on the machine: quote them with the machine description.
"""
import multiprocessing as mp
import os
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _worker(root, name, q):
    import worker
    rows = worker.drain(root, worker=name, verbose=False)
    q.put([(r["app_id"], r["pipeline_ms"], r["status"]) for r in rows])


def main(n=100, workers=2, write_report=True):
    import intake_service
    from make_synthetic_applications import write_case
    from store import audit, jobs
    from store.db import connect
    tmp = Path(tempfile.mkdtemp(prefix="cm_load_"))
    shutil.copytree(ROOT / "config", tmp / "config")
    rng = random.Random(42)
    src = tmp / "incoming"
    t0 = time.perf_counter()
    for i in range(n):
        R = rng.choice([600, 900, 1200, 2000, 3000])
        c = dict(id=f"APP-{5000 + i}", name=f"Load Test Company {i}", const="Private Limited", sector="Manufacturing",
                 R=R, A=round(R * rng.uniform(0.05, 0.2)), inc=rng.randint(2005, 2020), faults=[], note="load test",
                 inward_bounces=rng.choice([0, 0, 1, 3]))
        write_case(c, src / c["id"], rng)
    gen_s = time.perf_counter() - t0
    conn = connect(tmp)
    t1 = time.perf_counter()
    for p in sorted(src.iterdir()):
        intake_service.register_folder(tmp, conn, p, "load_test")
    intake_s = time.perf_counter() - t1
    q = mp.Queue()
    t2 = time.perf_counter()
    procs = [mp.Process(target=_worker, args=(tmp, f"w{k}", q)) for k in range(workers)]
    for p in procs:
        p.start()
    results = []
    for _ in procs:
        results += q.get()
    for p in procs:
        p.join()
    proc_s = time.perf_counter() - t2
    ids = [r[0] for r in results]
    ms = sorted(r[1] for r in results)
    ok, nevents, _ = audit.verify(conn)
    counts = jobs.counts(conn)
    checks = {
        "every file processed": len(set(ids)) == n,
        "no file processed twice": len(ids) == len(set(ids)),
        "no job left waiting or failed": set(counts) == {"DONE"},
        "audit chain intact": ok,
    }
    p95 = ms[int(0.95 * (len(ms) - 1))] if ms else 0
    L = ["# Load test", "",
         f"Machine: {platform.system()} {platform.release()}, {os.cpu_count()} CPU, Python {platform.python_version()}",
         f"Files: {n} synthetic loan files; workers: {workers}", "",
         "| Measure | Result |", "|---|---|",
         f"| Intake (checks + encryption + queue) | {intake_s:.1f} s ({n / intake_s:.1f} files/s) |",
         f"| Processing (all agents, {workers} workers) | {proc_s:.1f} s ({n / proc_s * 60:.0f} files/minute) |",
         f"| Pipeline time per file, median | {statistics.median(ms):.0f} ms |",
         f"| Pipeline time per file, 95th percentile | {p95:.0f} ms |",
         f"| Audit events written | {nevents} |", "", "| Correctness check | Result |", "|---|---|"]
    L += [f"| {k} | {'PASS' if v else 'FAIL'} |" for k, v in checks.items()]
    L += ["", f"(Synthetic file generation took {gen_s:.1f} s and is not part of the measurement.)"]
    (ROOT / "output").mkdir(exist_ok=True)
    if write_report:
        (ROOT / "output" / "load_test_report.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    shutil.rmtree(tmp, ignore_errors=True)
    return checks


if __name__ == "__main__":
    a = sys.argv[1:]
    main(int(a[0]) if a else 100, int(a[1]) if len(a) > 1 else 2)
