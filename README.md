# AI-Powered Linux Infrastructure Monitoring

A centralized monitoring stack for multiple Linux servers on AWS. It uses Prometheus and Grafana for metrics and dashboards, and a per-host Isolation Forest model in Python to flag unusual behaviour and send Google Chat alerts.

## Architecture

```
Linux Server 1 ─┐
Linux Server 2 ─┼──> Node Exporter ──> Prometheus ──> Grafana
Monitor Server ─┘                          │
                                           └──> Python anomaly detection
                                                      │
                                                      ├──> Google Chat alert
                                                      └──> anomaly_score / anomaly_flag
                                                           (textfile collector -> Prometheus -> Grafana)
```

All three hosts run Node Exporter. Prometheus and Grafana run on the monitor server and scrape the targets over private IPs inside one VPC.

<img width="958" height="375" alt="Screenshot 2026-12-08 115229" src="https://github.com/user-attachments/assets/6361985e-dfe9-41fc-8636-d414f807c0be" />


## What it does

- **Metrics:** CPU, memory, load, disk, filesystem and network metrics from every host, scraped every 15 seconds.
- **Dashboards:** Grafana panels for availability, CPU, memory, load, disk space and I/O, filesystem capacity and network traffic, selectable by host.
- **Anomaly detection:** a Python job runs every 5 minutes, scores the latest data against each host's learned baseline and writes a report.
- **Alerting:** Google Chat messages when a host turns anomalous and when it recovers, with the top deviating features. Scores are also pushed back into Prometheus so Grafana can graph them next to the raw metrics.

## Tech stack

Ubuntu 24.04 on AWS EC2, Node Exporter, Prometheus, Grafana, Python 3.12, `requests`, `pandas`, `psutil`, `scikit-learn` (Isolation Forest), `joblib`, systemd timers, Google Chat incoming webhooks.

## Setup

### 1. AWS layout

Three instances in the same VPC and subnet: `monitor-server` (t3.small), `lab-node-1` and `lab-node-2` (t3.micro).

| Security group | Inbound rules |
|---|---|
| `sg-monitor` | 22 and 3000 from your IP only |
| `sg-targets` | 22 from your IP, 9100 from `sg-monitor` (or the monitor's private IP as a /32) |

Port 9090 (Prometheus) is never opened. Access it through an SSH tunnel: `ssh -L 9090:localhost:9090 ubuntu@<monitor-ip>`.

### 2. Node Exporter (all hosts)

Install the official binary, create a `node_exporter` system user and run it under systemd. Targets bind to their private IP, and the monitor binds to `127.0.0.1`. On the monitor, add `--collector.textfile.directory=/var/lib/node_exporter/textfile`. See `deploy/` for the unit files.

### 3. Prometheus (monitor)

Install the official binary, use `deploy/prometheus.yml` (a `node` job with a `hostname` label per target) and `deploy/rules.yml`, and start it with `--web.listen-address=127.0.0.1:9090` and 15-day retention. Validate with `promtool check config`.

### 4. Grafana (monitor)

Install from the official APT repo, change the default admin password, add Prometheus (`http://localhost:9090`) as a data source and import `dashboards/lab-overview.json`.

### 5. Python environment

```bash
python3 -m venv venv && source venv/bin/activate
pip install requests pandas psutil scikit-learn joblib pyyaml
cp .env.example .env        # add your Google Chat webhook URL, then chmod 600 .env
python train.py             # train one model per host
python detect.py            # test run
```

### 6. Schedule detection

```bash
sudo cp deploy/anomaly-detect.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now anomaly-detect.timer
```

Set `alerts_enabled: true` in `config.yaml` once the models are trained on enough data.

## How the model works

- **Features (per host, 1-minute resolution):** CPU %, memory %, load per core, network in/out bytes per second and disk I/O utilization, all pulled from the Prometheus API.
- **Per-host Isolation Forest:** each host gets its own scaler and model, trained on its own baseline, because "normal" differs between machines. `contamination` is set in `config.yaml`.
- **Boot filter:** the first 10 minutes after every boot are excluded from training and scoring, since startup behaviour looks unusual. Hosts that are down are skipped.
- **3-of-5 window rule:** a host is flagged only if at least 3 of its last 5 one-minute points are anomalous, so a single noisy minute doesn't trigger an alert.
- **Alert hygiene:** a 30-minute cooldown prevents repeat alerts, and a recovery message is sent when the host returns to normal.
- **Output:** `reports/latest.md`, `reports/scores.csv`, and `anomaly_score` / `anomaly_flag` metrics exposed through the Node Exporter textfile collector.

## Validation results

Anomalies were injected on `lab-node-1` with `stress-ng`, one test at a time.

| Test | Command | Alert received | Detection delay | Top deviating feature | Other host quiet? |
|---|---|---|---|---|---|
| CPU spike | `stress-ng --cpu 0 --timeout 6m` | TBD | TBD | TBD | TBD |
| Memory pressure | `stress-ng --vm 1 --vm-bytes 60% --timeout 6m` | TBD | TBD | TBD | TBD |
| Disk I/O | `stress-ng --hdd 1 --timeout 6m` | TBD | TBD | TBD | TBD |

False positives during the dry run: TBD per host per day.

## Limitations

- **It detects, it doesn't predict.** Isolation Forest flags data that looks unlike the baseline as it happens, typically 3 to 8 minutes after the behaviour changes. For true early warning, the project uses Prometheus `predict_linear()` for disk-fill alerts.
- **It needs a baseline.** Reliable results need roughly 20 to 30 hours of normal uptime per host, and models should be retrained after major changes to a server.
- **"Unusual" is not "bad".** A rare but legitimate event, such as a large deploy, can raise an alert, and a slow drift that looks normal at each moment can be missed.
- The Prometheus rule alerts are visual only, because Alertmanager is not deployed.

## Future work

- Forecasting with Prophet or ARIMA for genuine early warning.
- Alertmanager for routing, grouping and silencing alerts.
- Per-service and process-level metrics, such as nginx, databases and systemd unit states.
- A dedicated non-root service user and an Elastic IP or reverse proxy with TLS for Grafana.
- Infrastructure as code (Terraform and Ansible) to rebuild the whole lab.

## Repository layout

```
.
├── config.yaml        # thresholds and settings
├── prom_client.py     # Prometheus API client
├── features.py        # feature engineering
├── pipeline.py        # shared helpers (boot filter, host status)
├── train.py           # per-host model training
├── detect.py          # scoring, reports, alerts, textfile metrics
├── alert.py           # Google Chat webhook
├── collect_local.py   # psutil collector and cross-check
├── dashboards/        # exported Grafana JSON
├── deploy/            # Prometheus config and systemd units
└── docs/              # screenshots
```

<img width="782" height="425" alt="Screenshot 2026-12-08 115321" src="https://github.com/user-attachments/assets/5999c891-f932-443d-8a32-8c868d11c808" />
<img width="797" height="413" alt="Screenshot 2026-12-10 114128" src="https://github.com/user-attachments/assets/ba5178f2-6955-44b8-8463-98e64c09062e" />
<img width="1045" height="766" alt="Screenshot 2026-12-08 114732" src="https://github.com/user-attachments/assets/abd74ff5-878c-4e0f-b585-99f7e1a96f92" />
<img width="476" height="267" alt="Screenshot 2026-12-10 123607" src="https://github.com/user-attachments/assets/7ccbb9d9-74a1-4194-86b0-9c7be7bcfc48" />

