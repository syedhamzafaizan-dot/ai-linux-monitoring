"""Train one Isolation Forest per host on baseline data."""
import argparse
from datetime import datetime, timedelta, timezone

import joblib
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pipeline import BASE, get_clean_features, load_config
from prom_client import PromClient


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="how far back to pull data")
    ap.add_argument("--host", help="train a single host only")
    args = ap.parse_args()

    cfg = load_config()
    client = PromClient(cfg["prometheus_url"])
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)

    for host in [args.host] if args.host else cfg["hosts"]:
        df = get_clean_features(client, host, start, end, cfg)
        hours = len(df) * cfg["step_seconds"] / 3600
        print(f"\n== {host}: {len(df)} rows = {hours:.1f} h of usable data")

        if len(df) < 60:
            print("   SKIPPED: fewer than 60 rows, not enough to train")
            continue
        if hours < cfg["min_hours"]:
            print(f"   WARNING: below the {cfg['min_hours']} h target, so the model will be weak")

        model = make_pipeline(
            StandardScaler(),
            IsolationForest(n_estimators=200, contamination=cfg["contamination"], random_state=42),
        )
        model.fit(df)

        out = BASE / "models" / f"{host}.joblib"
        joblib.dump({
            "model": model,
            "features": list(df.columns),
            "trained_at": end.isoformat(),
            "rows": len(df),
            "hours": hours,
        }, out)
        print(f"   saved {out}")


if __name__ == "__main__":
    main()
