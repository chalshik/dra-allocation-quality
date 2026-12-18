# A Device Score That Ignores CPU-Only Pods Strands GPUs When the Cluster Fills

Code and data for the paper *A Device Score That Ignores CPU-Only Pods Strands GPUs When the Cluster Fills: Allocation Quality in Kubernetes Dynamic Resource Allocation* (Nurmukhammed Kalmamatov, 2027, under submission).

Kubernetes Dynamic Resource Allocation (DRA) takes the first devices that fit, and no default node score looks at device use. We replay the Alibaba GPU trace (cluster-trace-gpu-v2023: 1,213 GPU nodes, 6,212 GPUs, 8,152 tasks) through the unmodified DRA allocator of Kubernetes v1.37.3. We measure how much GPU capacity is lost to the device chosen within a node and to the node chosen, and what a device-aware node score recovers. A replay on a real kube-scheduler checks the simulated node scoring.

The repository holds the simulator, the real-scheduler replay, every job list, the raw output of every batch the paper uses, and the analysis code that computes each number and figure in the paper from that output.

## Layout

| Path | Contents |
|---|---|
| `drasim/src/` | `drasim`, the trace-replay simulator. It links the unmodified allocator package `k8s.io/dynamic-resource-allocation/structured` from a Kubernetes v1.37.3 checkout. |
| `drasim/real/` | Replay on a real kube-scheduler (etcd, kube-apiserver and kube-scheduler in one test binary). |
| `drasim/src-k8s138/` | Replaces one file of `src/` to build against Kubernetes v1.38 (v1.38.0-rc.0 and v1.38.0). |
| `jobs/` | One job list per batch. Each line is one run: tag, label, simulator flags. |
| `runs/<batch>/` | Raw output: one CSV row per run, load curves, stderr, `checks.csv` (validity of each run), `build.txt` (binary sha256, Go version, Kubernetes commit). |
| `manifests/` | sha256 of every file in each batch folder. |
| `analysis/` | Computes every number, table and figure from `runs/`. |
| `paper/numbers.txt` | Every number the paper quotes, by key, as printed by `python3 -m analysis.paper_v2`. |
| `tools/` | Build script, batch runners, job-list generators, trace download, manifest check. |
| `trace/` | Filled by `tools/fetch_trace.py` (see below). |
| `docs/` | Metrics and statistics (`methods.md`); what each batch is (`batches.md`); every registration, result and correction from the study's log, dated (`registrations.md`). |

## Requirements

- Python 3.12 or later. The analysis uses only the standard library, except `analysis/figures.py`, which needs matplotlib (`pip install matplotlib`, or `uv sync`).
- To rebuild the simulator: git, Go 1.26.6 and Kubernetes v1.37.3 (commit `f81a9c5f`). `tools/setup_build.sh` downloads and checks both, on macOS arm64 only. Elsewhere, install Go 1.26.6 and run `drasim/build.sh` (see `drasim/README.md`). On Kubernetes v1.37.4, whose allocator changed, all 1,490 R6a runs give identical results (batch R16). On Kubernetes v1.38.0, with the allocator features a default kube-scheduler v1.38 passes, all 1,490 runs of the R6a job list give identical results (batch KT2). Both build recipes are in `tools/setup_build.sh`.
- We ran everything on an Apple M4 (10 cores, 16 GB) under macOS. Rerunning every batch takes about 1.5 hours for the simulated batches (8 workers) and 1.3 hours for the real-scheduler replays (3 workers).

## Getting the trace

We do not redistribute the trace files. Their repository allows use for research or study and has no licence file, so the script below fetches them from the source:

```sh
python3 tools/fetch_trace.py
```

It downloads 17 node and pod lists (about 8 MB) from [alibaba/clusterdata](https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2023) into `trace/` and checks each one against `tools/trace_files.sha256`. A file with a wrong hash is deleted.

## Reproducing the paper's numbers

From the shipped runs this takes a few seconds and needs no simulator build:

```sh
python3 tools/fetch_trace.py                       # some analyses read the pod lists
for b in $(ls runs); do python3 tools/manifest.py verify $b; done
python3 -m analysis.paper_v2 | diff - paper/numbers.txt   # no output: every number matches
python3 -m analysis.figures                        # analysis/figures/fig{1,2,3}.{pdf,png}
python3 -m unittest discover -s analysis/tests -t .
python3 -m unittest tools/test_run_batch.py
```

Each key in `paper/numbers.txt` is a name and a value; paired differences are printed as `(mean, lower, upper, n)` with a 95 % interval. `docs/batches.md` maps the paper's main results to their keys, explains the key prefixes, and lists the analysis module of each batch. Each module also prints its own contrasts, for example `python3 -m analysis.r10 R10-2026-12-07`.

## Rerunning a batch

```sh
tools/setup_build.sh                               # Kubernetes v1.37.3 and Go 1.26.6 into .build/, builds drasim/drasim
python3 tools/run_batch.py -P 8 --binary drasim/drasim MYBATCH jobs/R10.txt
python3 tools/manifest.py verify MYBATCH
```

The runner refuses to start from a git tree with uncommitted changes. It writes `runs/MYBATCH/` and marks each run valid or invalid in `checks.csv` (rules in `docs/methods.md`). A run is deterministic for a given binary, flags and seed. A rerun should therefore match the shipped rows in every column except the timings `alloc_ms` and `wall_ms`. `docs/batches.md` gives each batch's run time.

Each batch's `build.txt` records the sha256 of the binary that ran it. Most of the paper's batches (R6a, R6c, R6k, R6p, R8, R9, R10, R11) ran build `93dfa000…`; R7 ran `af6fe0fb…`, which adds the `-mempodscale` flag. R12 ran `10e46b90…`, which adds five output columns and the `lexpack`/`lexpackall` node policies; R13 ran `a480943e…`, which adds the `-queue` mode and its columns. R14 ran `e5b9e93d…`, which adds `-features` and `-variant`; R15 ran `4baca51b…`, which adds the read-only `-q21` diagnostics. R16 ran `8ecbcad6…`, the same source built against Kubernetes v1.37.4 instead of v1.37.3. KT2 ran `1856d24f…`, the same source with `drasim/src-k8s138/` built against Kubernetes v1.38.0. The source in `drasim/src/` is that of `4baca51b…` (its `build.txt` records the source tree hash `9eb563d3`). With these at their defaults every build writes the same rows as `93dfa000…`, plus the extra columns; R12 checks this against R6k run by run, and R15 against R6a. Go embeds build paths in the binary, so a rebuild in another directory gets a different sha256 but the same output.

The real-scheduler batches (R5, R5b) need the replay binary, which is built inside the same Kubernetes checkout:

```sh
K8S_SRC=.build/kubernetes GO=.build/go1.26.6/bin/go drasim/real/build_real.sh
python3 tools/run_real.py --help
```

`drasim/README.md` describes the simulator's flags and the replay's parameters.

## Experiments

| Batch | What it varies | Paper |
|---|---|---|
| R6a | Core grid: device order, node policy, device model, cluster, fill-up and churn | §4, §5, Figs. 1–3 |
| R6k | Backfire mechanism: tie-break, weight, lexicographic score, reserved cluster, avoidance | §5, Fig. 2 |
| R6c | Churn on clusters with CPU-only pods | §4, §5 |
| R5, R5b | Real kube-scheduler replays | §5, §7 |
| R6p | Simulated runs with every node scored, paired with R5b | §7 |
| R7 | CPU and memory requests of CPU-only pods scaled by ¼ | §5 |
| R8 | Churn at offered load 0.9 to 2.0 | §5, App. A |
| R9 | Whole devices, MIG in the preferred order, the pod list with 10 % CPU-only tasks | §4, §5, §7 |
| R10 | Share of CPU-only tasks from 5 % to 25 % | §5, App. A |
| R11 | Churn with other duration caps | §5, App. A |
| R12 | Where CPU-only pods land; a CPU-packing tie-break | §5 |
| R13 | Churn with a queue of pending tasks | Abstract, §5, App. A |
| R14 | The R6a job list with a default kube-scheduler's allocator feature set (`-features scheduler`) | §3 |
| R15 | Why the default loses its first multi-GPU request early: four R6a cells rerun with lost-task diagnostics (`-q21`) | §4 |
| R16 | The R6a job list on Kubernetes v1.37.4, whose allocator changed (admin access no longer marks devices as in use) | — |
| KT2 | The R14 job list (R6a with `-features scheduler`) on Kubernetes v1.38.0 | §6 |
| KT2rc | R1's job list on Kubernetes v1.38.0-rc.0 | — |
| R1, KT3, R2 | The R6a, R6k and R6c job lists run with an older BalancedAllocation formula; the reference for KT2rc | §6 |

## Citation

```bibtex
@misc{kalmamatov2027dra,
  author = {Kalmamatov, Nurmukhammed},
  title  = {A Device Score That Ignores CPU-Only Pods Strands GPUs When the Cluster Fills: Allocation Quality in {Kubernetes} Dynamic Resource Allocation},
  year   = {2027},
  note   = {Under submission}
}
```

If you use the trace, please also cite Weng et al., *Beware of Fragmentation: Scheduling GPU-Sharing Workloads with Fragmentation Gradient Descent*, USENIX ATC 2023.

## License

The code is licensed under the Apache License 2.0 (`LICENSE`), the license of the Kubernetes code it builds against. The run output in `runs/` is derived from the Alibaba trace, which [alibaba/clusterdata](https://github.com/alibaba/clusterdata) distributes under its own terms; the Apache license does not cover the trace.
