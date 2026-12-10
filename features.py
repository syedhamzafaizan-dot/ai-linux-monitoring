"""Build a per-host feature DataFrame from Prometheus."""
from datetime import datetime, timedelta, timezone

import pandas as pd

from prom_client import PromClient

FEATURE_QUERIES = {
    "cpu_pct": '100 - avg by(hostname)(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100',
    "mem_pct": '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100',
    "load_per_core": 'avg by(hostname)(node_load1 / on(instance) count by(instance)(node_cpu_seconds_total{mode="idle"}))',
    "net_in_bps": 'sum by(hostname)(rate(node_network_receive_bytes_total{device!~"lo|docker.*|veth.*"}[5m]))',
    "net_out_bps": 'sum by(hostname)(rate(node_network_transmit_bytes_total{device!~"lo|docker.*|veth.*"}[5m]))',
    "disk_io_util": 'max by(hostname)(rate(node_disk_io_time_seconds_total{device!~"loop.*"}[5m]))',
}


def get_features(client, hostname, start, end, step_seconds=60):
    """Return a DataFrame (timestamp x feature) for one host."""
    cols = {}
    for name, promql in FEATURE_QUERIES.items():
        df = client.query_range(promql, start, end, step_seconds)
        if hostname in df.columns:
            cols[name] = df[hostname]
    out = pd.DataFrame(cols)
    if out.empty:
        return out
    out = out.resample(f"{step_seconds}s").mean().interpolate(limit=3)  # fill short gaps only
    return out.dropna()


if __name__ == "__main__":
    client = PromClient()
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=1)
    for host in ["monitor-server", "lab-node-1", "lab-node-2"]:
        df = get_features(client, host, start, end)
        print(f"\n=== {host}: {df.shape[0]} rows ===")
        print(df.describe().loc[["mean", "min", "max"]].round(3).to_string())
