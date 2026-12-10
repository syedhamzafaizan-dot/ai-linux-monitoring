"""Collect local metrics with psutil and cross-check them against Prometheus."""
import os
import socket

import pandas as pd
import psutil

from prom_client import PromClient


def snapshot():
    load1, load5, load15 = os.getloadavg()
    net = psutil.net_io_counters()
    disk = psutil.disk_usage("/")
    return {
        "hostname": socket.gethostname(),
        "cpu_pct": psutil.cpu_percent(interval=1),
        "mem_pct": psutil.virtual_memory().percent,
        "load1": load1,
        "load5": load5,
        "load15": load15,
        "disk_root_pct": disk.percent,
        "net_bytes_sent": net.bytes_sent,
        "net_bytes_recv": net.bytes_recv,
    }


def top_processes(n=5):
    """Top N processes by CPU. Useful context for anomaly reports."""
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
        procs.append(p.info)
    procs.sort(key=lambda x: x["cpu_percent"] or 0, reverse=True)
    return procs[:n]


if __name__ == "__main__":
    snap = snapshot()
    print("--- psutil snapshot ---")
    print(pd.Series(snap).to_string())

    print("\n--- top processes by CPU ---")
    print(pd.DataFrame(top_processes()).to_string(index=False))

    # Cross-check against Prometheus (monitor host only)
    prom = PromClient()
    q = '(1 - node_memory_MemAvailable_bytes{hostname="monitor-server"} / node_memory_MemTotal_bytes{hostname="monitor-server"}) * 100'
    result = prom.query(q)
    if not result.empty:
        print(f"\nMemory %  psutil: {snap['mem_pct']:.1f}   prometheus: {result['value'][0]:.1f}")
