"""Thin client for the Prometheus HTTP API, returning pandas DataFrames."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests


class PromClient:
    MAX_POINTS = 10000  # stay under Prometheus's 11,000 limit

    def __init__(self, base_url="http://localhost:9090", timeout=30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _get(self, path, params):
        r = self.session.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
        r.raise_for_status()
        body = r.json()
        if body["status"] != "success":
            raise RuntimeError(f"Prometheus error: {body}")
        return body["data"]

    def query(self, promql):
        """Instant query. Returns a DataFrame of label columns plus 'value'."""
        data = self._get("/api/v1/query", {"query": promql})
        rows = [{**s["metric"], "value": float(s["value"][1])} for s in data["result"]]
        return pd.DataFrame(rows)

    def query_range(self, promql, start, end, step_seconds=60, label="hostname"):
        """Range query. Returns a DataFrame: timestamp index, one column per `label` value."""
        chunk = timedelta(seconds=step_seconds * self.MAX_POINTS)
        frames = []
        cur = start
        while cur < end:
            chunk_end = min(cur + chunk, end)
            data = self._get("/api/v1/query_range", {
                "query": promql,
                "start": cur.timestamp(),
                "end": chunk_end.timestamp(),
                "step": f"{step_seconds}s",
            })
            for series in data["result"]:
                name = series["metric"].get(label, "unknown")
                s = pd.Series(
                    [float(v) for _, v in series["values"]],
                    index=pd.to_datetime([t for t, _ in series["values"]], unit="s", utc=True),
                    name=name,
                )
                frames.append(s)
            cur = chunk_end + timedelta(seconds=step_seconds)

        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, axis=1)
        # chunks can produce duplicate columns/rows for the same host, so merge them
        df = df.T.groupby(level=0).first().T
        return df[~df.index.duplicated()].sort_index()
