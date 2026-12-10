"""Shared helpers: config, boot-window filtering, host status."""
from pathlib import Path

import yaml

from features import get_features

BASE = Path(__file__).resolve().parent


def load_config(path=BASE / "config.yaml"):
    with open(path) as f:
        return yaml.safe_load(f)


def hosts_up(client):
    """Return {hostname: True/False} from the `up` metric."""
    df = client.query("up{job='node'}")
    if df.empty:
        return {}
    return dict(zip(df["hostname"], df["value"] == 1))


def get_clean_features(client, host, start, end, cfg):
    """Features for one host, with the post-boot window removed."""
    step = cfg["step_seconds"]
    df = get_features(client, host, start, end, step)
    if df.empty:
        return df
    uptime = client.query_range("time() - node_boot_time_seconds", start, end, step)
    if host in uptime.columns:
        up = uptime[host].resample(f"{step}s").mean().reindex(df.index)
        df = df[up >= cfg["boot_skip_minutes"] * 60]
    return df
