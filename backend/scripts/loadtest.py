"""WebSocket load test: N fans across one or more instances, with optional reconnect churn.

Checks, per client: every ball seq from its first ball to the end arrives exactly once and in
order (also across reconnects with `since`), and every LIVE ball arrives within --max-ms of
the moment the server committed it (`ts`). Replayed balls are excluded from latency.

Usage:
  python scripts/loadtest.py --url ws://127.0.0.1:8001/ws --url ws://127.0.0.1:8002/ws \
      --clients 60 --seconds 60 --churn 10
Exit code 0 only if every check passes. Run it on the same machine as the server(s) so the
latency compares the same clock.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time

from websockets.asyncio.client import connect


class Fan:
    def __init__(self, idx: int, url: str, match: str) -> None:
        self.idx, self.url, self.match = idx, url, match
        self.seqs: list[int] = []
        self.latencies: list[float] = []
        self.reconnects = 0
        self.errors: list[str] = []

    async def run(self, stop: asyncio.Event, churn_at: float | None) -> None:
        since: int | None = None
        while not stop.is_set():
            q = f"?matchId={self.match}" + (f"&since={since}" if since is not None else "")
            try:
                async with connect(self.url + q, open_timeout=10, max_queue=None) as ws:
                    live = False
                    while not stop.is_set():
                        if churn_at is not None and time.monotonic() >= churn_at:
                            churn_at = None
                            self.reconnects += 1
                            break  # drop the connection; reconnect with since
                        try:
                            raw = await asyncio.wait_for(ws.recv(), 0.5)
                        except TimeoutError:
                            continue
                        m = json.loads(raw)
                        if m["type"] == "live":
                            live = True
                        if m["type"] != "ball":
                            continue
                        self.seqs.append(m["seq"])
                        since = m["seq"]
                        if live:
                            self.latencies.append(time.time() * 1000 - m["ts"])
            except Exception as exc:  # noqa: BLE001 - recorded and reported
                self.errors.append(repr(exc))
                await asyncio.sleep(0.5)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", action="append", required=True)
    ap.add_argument("--match", default="demo")
    ap.add_argument("--clients", type=int, default=60)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--churn", type=int, default=0, help="clients that drop and reconnect once")
    ap.add_argument("--max-ms", type=float, default=1000)
    a = ap.parse_args()

    fans = [Fan(i, a.url[i % len(a.url)], a.match) for i in range(a.clients)]
    stop = asyncio.Event()
    t0 = time.monotonic()
    churners = set(random.sample(range(a.clients), min(a.churn, a.clients)))
    tasks = [
        asyncio.create_task(
            f.run(stop, t0 + random.uniform(0.3, 0.7) * a.seconds if f.idx in churners else None)
        )
        for f in fans
    ]
    await asyncio.sleep(a.seconds)
    stop.set()
    await asyncio.gather(*tasks)

    ok = True
    all_lat = [x for f in fans for x in f.latencies]
    common_end = min(f.seqs[-1] for f in fans if f.seqs) if all(f.seqs for f in fans) else None
    for f in fans:
        s = f.seqs
        if not s:
            print(f"FAIL fan {f.idx}: received nothing {f.errors[:1]}")
            ok = False
            continue
        if s != list(range(s[0], s[0] + len(s))):
            dup = len(s) - len(set(s))
            print(f"FAIL fan {f.idx}: gap/duplicate/order error (dups={dup})")
            ok = False
        slow = [x for x in f.latencies if x > a.max_ms]
        if slow:
            print(
                f"FAIL fan {f.idx}: {len(slow)} live balls over {a.max_ms} ms (max {max(slow):.0f})"
            )
            ok = False
        if f.errors:
            print(f"WARN fan {f.idx}: {len(f.errors)} connection errors, e.g. {f.errors[0]}")

    per_url = {u: sum(1 for f in fans if f.url == u) for u in a.url}
    print(
        f"clients={a.clients} per_instance={per_url} seconds={a.seconds:.0f} "
        f"reconnects={sum(f.reconnects for f in fans)}"
    )
    print(
        f"balls/client: min={min(len(f.seqs) for f in fans)} max={max(len(f.seqs) for f in fans)}"
        f" | common last seq={common_end}"
    )
    if all_lat:
        q = statistics.quantiles(all_lat, n=100)
        print(
            f"live deliveries={len(all_lat)} latency ms: p50={q[49]:.1f} p99={q[98]:.1f} "
            f"max={max(all_lat):.1f} (limit {a.max_ms:.0f})"
        )
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
