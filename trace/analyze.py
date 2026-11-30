"""Reads traces recorded by record.sh and prints, for each screen mount:

  - how long the JS thread ran in the 60 ms before the mount batch,
  - whether MountItemDispatcher::premountViews ran in that window,
  - how many CREATE instructions the mount batch carried,
  - how long the batch (IntBufferBatchMountItem::mountViews) took.

Usage: python trace/analyze.py <trace.pftrace>...
Needs: pip install perfetto
"""
import re
import statistics as st
import sys

from perfetto.trace_processor import TraceProcessor

PACKAGE = "com.preallocationrepro"
MOUNTS_PER_PHASE = 13
PHASES = ["fast", "slow", "fast again"]
# A screen is 21 cells; their container is layout-only and has no view.
SCREEN_VIEWS = 21


def analyze(path):
    tp = TraceProcessor(trace=path)
    q = lambda sql: list(tp.query(sql))

    # The app is started after tracing begins, so the trace can still know
    # its process by the name it was forked under (zygote64). Fall back to
    # the process that ran the most mount batches.
    named = q(f"select upid from process where name = '{PACKAGE}' order by start_ts desc limit 1")
    busiest = q("""select t.upid from slice s join thread_track tt on s.track_id = tt.id join thread t using (utid)
                   where s.name = 'IntBufferBatchMountItem::mountViews' group by t.upid order by count(*) desc limit 1""")
    upid = (named or busiest)[0].upid
    js = q(f"select utid from thread where upid = {upid} and name like 'mqt_v_js%'")[0].utid
    main = f"""from slice s join thread_track tt on s.track_id = tt.id join thread t using (utid)
               where t.upid = {upid} and t.is_main_thread = 1"""

    batches = q(f"select s.ts, s.dur {main} and s.name = 'IntBufferBatchMountItem::mountViews' order by s.ts")
    premounts = q(f"select s.ts {main} and s.name = 'MountItemDispatcher::premountViews'")
    instructions = q(f"select s.ts, s.name {main} and s.name like 'IntBufferBatchMountItem::mountInstructions::%'")

    def count(batch, kind):
        return sum(
            int(re.search(r"numInstructions=(\d+)", i.name).group(1))
            for i in instructions
            if f"::{kind} " in i.name and batch.ts <= i.ts <= batch.ts + batch.dur
        )

    rows = []
    for batch in batches:
        # A screen mount is the batch that inserts the whole screen; this
        # skips the app's first mount and the unmount batches.
        if count(batch, "INSERT") != SCREEN_VIEWS:
            continue
        window_start = batch.ts - 60_000_000
        js_ms = q(f"""select coalesce(sum(min(ts + dur, {batch.ts}) - max(ts, {window_start})), 0) / 1e6 ms
                      from sched_slice where utid = {js} and ts < {batch.ts} and ts + dur > {window_start}""")[0].ms
        premounted = any(window_start <= p.ts <= batch.ts for p in premounts)
        rows.append((js_ms, premounted, count(batch, "CREATE"), batch.dur / 1e6))
    tp.close()

    print(f"{path}: {len(rows)} screen mounts")
    for index, phase in enumerate(PHASES):
        part = rows[index * MOUNTS_PER_PHASE:(index + 1) * MOUNTS_PER_PHASE]
        if not part:
            continue
        print(
            f"  {phase:10s} | JS before mount, median {st.median(r[0] for r in part):4.1f} ms"
            f" | premounted {sum(r[1] for r in part):2d} of {len(part)}"
            f" | CREATE in batch, median {st.median(r[2] for r in part):4.1f}"
            f" | mount batch, median {st.median(r[3] for r in part):4.2f} ms"
        )
        # js ms, P if a premount ran, CREATE count, batch ms
        print("    " + "  ".join(f"{r[0]:.0f}{'P' if r[1] else '-'}c{r[2]}:{r[3]:.1f}" for r in part))


for trace in sys.argv[1:]:
    analyze(trace)
