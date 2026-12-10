"""Score recent data per host, write reports, update Grafana metrics, send alerts."""
import csv
import json
import os
import time
from datetime import datetime, timedelta, timezone

import joblib
import pandas as pd
import psutil

from alert import send_chat
from pipeline import BASE, get_clean_features, hosts_up, load_config
from prom_client import PromClient

REPORTS = BASE / "reports"
STATE_FILE = REPORTS / "state.json"


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def top_procs(n=3):
    """Top processes by CPU right now (local host only)."""
    procs = list(psutil.process_iter(["name"]))
    for p in procs:
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    time.sleep(1)
    rows = []
    for p in procs:
        try:
            rows.append((p.cpu_percent(None), p.info["name"]))
        except psutil.Error:
            pass
    rows.sort(reverse=True)
    return ", ".join(f"{name} ({cpu:.0f}%)" for cpu, name in rows[:n])


def write_textfile(path, results, now):
    """Write metrics atomically so Node Exporter never reads a half-written file."""
    lines = [
        "# HELP anomaly_score Isolation Forest score (lower = more anomalous, below 0 = outlier)",
        "# TYPE anomaly_score gauge",
    ]
    lines += [f'anomaly_score{{target_host="{r["host"]}"}} {r["score"]:.6f}' for r in results]
    lines += [
        "# HELP anomaly_flag 1 if the host is currently flagged as anomalous",
        "# TYPE anomaly_flag gauge",
    ]
    lines += [f'anomaly_flag{{target_host="{r["host"]}"}} {int(r["flagged"])}' for r in results]
    lines += [
        "# HELP anomaly_detector_last_run_timestamp_seconds Last successful detector run",
        "# TYPE anomaly_detector_last_run_timestamp_seconds gauge",
        f"anomaly_detector_last_run_timestamp_seconds {int(now.timestamp())}",
    ]
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)


def main():
    cfg = load_config()
    client = PromClient(cfg["prometheus_url"])
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=cfg["lookback_minutes"])
    w = cfg["window_points"]
    up = hosts_up(client)
    results = []

    for host in cfg["hosts"]:
        if not up.get(host):
            print(f"{host}: down or unknown, skipped")
            continue
        model_path = BASE / "models" / f"{host}.joblib"
        if not model_path.exists():
            print(f"{host}: no trained model, skipped")
            continue

        bundle = joblib.load(model_path)
        model, feats = bundle["model"], bundle["features"]
        df = get_clean_features(client, host, start, now, cfg).reindex(columns=feats).dropna()

        if len(df) < w or (now - df.index[-1]) > timedelta(minutes=5):
            print(f"{host}: not enough fresh data (still in boot window?), skipped")
            continue

        scores = model.decision_function(df)
        pred = model.predict(df)
        n_anom = int((pred[-w:] == -1).sum())

        scaler = model.steps[0][1]
        z = (df.tail(w).mean().values - scaler.mean_) / scaler.scale_
        top = pd.Series(z, index=feats).sort_values(key=lambda s: s.abs(), ascending=False).head(3)

        results.append({
            "host": host,
            "score": float(scores[-w:].mean()),
            "flagged": n_anom >= cfg["min_anomalous_points"],
            "n_anom": n_anom,
            "top": top,
            "ts": df.index[-1],
        })

    # ---- reports ----
    REPORTS.mkdir(exist_ok=True)
    csv_path = REPORTS / "scores.csv"
    new_file = not csv_path.exists()
    with open(csv_path, "a", newline="") as f:
        wr = csv.writer(f)
        if new_file:
            wr.writerow(["time_utc", "host", "score", "flagged", "anomalous_points", "top_feature"])
        for r in results:
            wr.writerow([r["ts"].isoformat(), r["host"], f'{r["score"]:.4f}',
                         int(r["flagged"]), r["n_anom"], r["top"].index[0]])

    md = [f"# Anomaly report {now:%Y-%m-%d %H:%M} UTC", "",
          "| host | score | status | top deviations |", "|---|---|---|---|"]
    for r in results:
        dev = ", ".join(f"{k} {v:+.1f}σ" for k, v in r["top"].items())
        md.append(f'| {r["host"]} | {r["score"]:.3f} | {"ANOMALY" if r["flagged"] else "ok"} | {dev} |')
    (REPORTS / "latest.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))

    # ---- Grafana metrics ----
    if results:
        write_textfile(cfg["textfile_path"], results, now)

    # ---- alerts ----
    def notify(msg):
        if cfg["alerts_enabled"]:
            send_chat(msg)
        else:
            print(f"[alerts disabled] {msg}")

    state = load_state()
    ts_now = time.time()
    for r in results:
        st = state.setdefault(r["host"], {"alerting": False, "last_sent": 0})
        if r["flagged"]:
            if not st["alerting"] or ts_now - st["last_sent"] > cfg["cooldown_minutes"] * 60:
                dev = ", ".join(f"{k} {v:+.1f}σ" for k, v in r["top"].items())
                msg = (f"🚨 *Anomaly on {r['host']}*\n"
                       f"Time: {r['ts']:%H:%M} UTC | score: {r['score']:.3f}\n"
                       f"Top deviations: {dev}")
                if r["host"] == "monitor-server":
                    msg += f"\nTop processes: {top_procs()}"
                notify(msg)
                st["last_sent"] = ts_now
            st["alerting"] = True
        elif st["alerting"]:
            notify(f"✅ *{r['host']}* is back to normal")
            st["alerting"] = False
    STATE_FILE.write_text(json.dumps(state))


if __name__ == "__main__":
    main()
