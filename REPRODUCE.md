# Reproducing the results

We ran everything on an Apple M4 (10 cores, 16 GB) with macOS. Step 1 needs only Python 3.12, and matplotlib for the figures.

## 1. Numbers and figures from the shipped results (one minute)

```sh
python3 data/download_trace.py     # 17 files, 9 MB, checked against data/trace.sha256
python3 -m analysis.report         # all numbers
python3 -m analysis.figures        # figures/figure1 to figure3, as in the paper
```

The report must equal `results/expected_report.txt`:

```sh
python3 -m analysis.report | diff - results/expected_report.txt
```

Where to find the main numbers:

| Paper | Section of the report | Expected |
|---|---|---|
| §4, first fit against best fit | Device choice within a node | −0.05 [−0.13, +0.02] |
| §4, MIG in name order | Device choice within a node | +1.89 [+1.76, +2.01] |
| §4, default against devcount | Node choice | +1.48, +3.74, +0.99 |
| §4, first lost multi-GPU task | The first lost multi-GPU task | 8 of 10 seeds |
| §5, penalty of the scoped score | The scoped and the extended score | +5.27 [+4.90, +5.64] |
| §5, weights | Why the scoped score backfires | +1.42, +2.05, +4.65, +5.27 |
| §5, real scheduler | Capacity, real against simulated | +5.24 [+5.07, +5.40] |
| §5, share of CPU-only tasks | CPU-only pods | +1.87 to +10.93 |
| §5, CPU supply | CPU supply | +11.01 at CPU × 0.75, +1.08 at × 1.25 |
| §5, departures | Tasks that do not fit are lost | −16.30, −10.58 |
| §5, table of runs with departures | Tasks that do not fit are lost; Tasks that do not fit wait | lines for load 0.75 and 0.9 |
| §5, queue | Tasks that do not fit wait | median wait 39.5 and 32.9 hours |
| §6, Kubernetes versions | Other Kubernetes versions | 1,490 of 1,490 identical |
| §7, multi-GPU demand without CPU-only pods | When demand is lost | 5.15 against 4.31 |

The CPU supply row belongs to the revised paper. Version 1 of the preprint on Zenodo (2026-12-30) does not contain it.

## 2. Rerun the simulator

```sh
simulator/build.sh                               # downloads Kubernetes v1.37.3 and Go 1.26.6
python3 experiments/run.py score_mechanism --jobs 8 --compare
```

`--compare` checks each run against `results/`. Runs are deterministic, so all columns except the timings must be equal. Use `--seeds 2` for a quick check of one seed.

| Experiment | Runs | Time with 8 jobs | What varies |
|---|---|---|---|
| `main_grid` | 1,490 | 17 min | policies, GPU models, clusters, task lists |
| `score_mechanism` | 210 | 1 min | weights, tie-breaks, CPU requests |
| `departures` | 70 | 6 min | departures on more clusters |
| `high_load` | 280 | 18 min | departures, load 0.9 to 2.0 |
| `duration_caps` | 260 | 15 min | cap on task durations |
| `queue` | 100 | 7 min | lost tasks wait instead |
| `all_nodes_scored`, `pod_requests`, `device_models`, `cpu_only_share`, `cpu_only_placement`, `first_loss`, `cpu_supply` | 724 | 1 min each | see `experiments/*.txt` |

The first runs with the wrong formula (see `docs/methods.md`):

```sh
python3 experiments/run.py score_mechanism --extra "-balanced legacy" --out old_formula/score_mechanism --compare
```

Another Kubernetes version (v1.38.0 also gets the allocator features of a default scheduler):

```sh
simulator/build.sh 1.38.0
python3 experiments/run.py main_grid --binary .build/drasim-1.38.0 --extra "-features scheduler" --compare
```

## 3. Rerun the real scheduler

```sh
simulator/build.sh real
python3 experiments/run.py real_scheduler --jobs 3 --compare            # 33 min
python3 experiments/run.py real_scheduler_checked --jobs 3 --compare    # 41 min
```

This starts a kube-apiserver, etcd and kube-scheduler inside one test binary. kube-scheduler is not deterministic, so `--compare` will list its runs as different. In our repeats, single runs differed from the simulator by up to 0.5 points and averages over 8 seeds by less than 0.1. Compare the averages.
