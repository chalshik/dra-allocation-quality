# Methods

This file defines the metrics, the statistical rules and the run validity checks. Section numbers refer
to the paper.

## Setup

| Item | Value |
|---|---|
| Kubernetes | v1.37.3, commit `f81a9c5f95912fd97b7c8aa4966301aeae84a253`; allocator `k8s.io/dynamic-resource-allocation/structured`, unmodified |
| Go | 1.26.6 (official toolchain); `go version` is recorded in each batch's `build.txt` |
| Trace | Alibaba cluster-trace-gpu-v2023 (openb): 1,213 GPU nodes with 6,212 GPUs, 310 CPU-only nodes, 8,152 tasks (`python3 -m analysis.trace_stats`) |
| Clusters | Mixed (GPU nodes, all tasks) · Reserved (GPU nodes, GPU tasks only; `-gpuonly`) · All nodes (`-allnodes`, 1,523 nodes) |
| Device models | Whole GPUs · Shared (consumable capacity of 1,000 units per GPU) · MIG (A100 40 GB partitions) |
| Node sampling | kube-scheduler's adaptive default (`-pct 0`), or every node (`-pct 100`) |
| Workloads | Fill-up (no departures; stops when arrived GPU demand equals capacity) · Churn (Poisson arrivals, trace durations capped at the 99th percentile, the first half of arrivals discarded as warm-up) |
| Loss rule | A task that fits no candidate node is dropped and counted as lost; there is no queue |

## Metrics

**Unallocated GPU capacity** (`unalloc_pct`). In fill-up runs:
100 × (capacity − allocated GPU demand) / capacity at the end of the run, in milli-GPUs.
One point is 62.12 GPUs (6,212 / 100). This is the headline metric of Weng et al. (ATC 2023).

**Lost demand** (`failed_demand_pct`). The GPU demand of tasks that no candidate node could host, as a
percentage of arrived demand. The `-curve` file records cumulative lost demand, in points of capacity,
against arrived load, split into classes: multi-GPU (2 or more GPUs), one whole GPU, and fractional. `analysis/curves.py:lost_at` gives the split at
a given load.

**Onset.** The arrived load at which cumulative lost demand first exceeds 0.1 points of capacity
(`analysis/curves.py:onset`). `onset_multi` is the first arrived load with any multi-GPU loss.

**Idle GPUs** (`idle_gpus`). GPUs with nothing allocated at the end of a run. `gpu_idle_nodes` counts
nodes whose GPUs are all idle. A GPU is *stranded* if it is idle and its node lacks the CPU or memory to
host a typical GPU task: less free CPU (or memory) than the median request of the GPU tasks in the pod list.

**Lost GPU-time** (churn, `failed_work_pct`). The GPU-time of rejected measured arrivals as a percentage
of the GPU-time offered by all measured arrivals. A task's GPU-time is its GPU demand times its duration,
counted in full when it arrives. The value is therefore a share of offered work, not a time integral. The
duration of a task is its trace delete time minus its create time, or the trace median if missing, capped
at the 99th percentile. The arrival rate is ρ × capacity / mean(GPU demand × duration).
`rej_time_<class>_pct` gives the same ratio within one size class (8, 4 to 7, 2 to 3 GPUs, one GPU,
fractional). `util_avg_pct` is the time-averaged GPU allocation over the measured window.

**Pending time** (churn with `-queue`, batch R13). A task that fits no node at arrival waits in arrival order
instead of being rejected. At each departure the waiting tasks are retried, in arrival order, on the node the
departure freed: a waiting task fitted no node, and only departures free resources, so that node is the only
one it can newly fit (`-qcheck N` verifies this every N arrivals; `queue_invariant_viol` must be 0). This is
kube-scheduler's retry of pending pods after a pod deletion, without priorities, preemption or backoff.
Pending time is bind time minus arrival time; a task still waiting at the last arrival gets last arrival
minus arrival time (censored, a lower bound). Columns, in hours: `wait_med_8gpu_h` (median over measured
8-GPU tasks), `wait_mean_<class>_h`, `wait_gpu_h` (mean over GPU tasks weighted by GPU demand × duration).
`starts_8gpu_window` counts 8-GPU tasks started inside the measured window; `queued_work_pct` is the offered
GPU-time still waiting at the end.

## Statistics

A *cell* is one combination of cluster, device model, workload, node policy, device policy, weight and
node sampling. Simulated cells run seeds 2 to 11 (seed 1 was used for smoke tests); the real-scheduler
replays (R5, R5b) and their simulated partner R6p run seeds 2 to 9. For each cell we report
n, mean, standard deviation and range.

Policies are compared by *paired* differences: the same seed gives every policy the same task sequence
(checked per run through `workload_fp`), and we report the mean paired difference with its 95 %
t-interval (`analysis/paired.py`).

**Resolution rule.** A difference is *resolved* if its 95 % interval excludes 0 **and** its mean is at
least 0.3 points in magnitude. Otherwise it is reported as *not resolved*. The 0.3-point threshold was
fixed before the first paired batch (R1). For the real-scheduler checks, two policies are called
*equivalent* if the whole interval lies within ±0.3 points.

Comparisons across different pod lists (R10) cannot be paired, because the lists give different task
draws. They use Welch's unpaired interval with the same rule.

Each analysis module states the contrasts it computes and the rule it applies to them. Results the
paper labels *exploratory* were not among the comparisons planned before their batch ran.

## Validity of a run

`tools/run_batch.py` writes one row per attempt to `checks.csv`. A simulated run is valid only if:

- the exit status is 0 and stderr is empty;
- `pred_mismatch == 0`: the allocator's devices equal drasim's prediction at every placement;
- `val_disagree == 0` where `-validate` is on: drasim's feasibility model agrees with the allocator;
- the binary's sha256 equals the one in `build.txt`;
- the git tree was clean when the batch started.

An invalid run is kept, never counted, and rerun once unchanged. A second failure stops the batch. Every
run in the shipped batches is valid.

A real-scheduler replay (`tools/run_real.py`) is valid if it exits 0, the test prints PASS and exactly
one result row, `mirror_infeasible == 0` and `mirror_feasible_but_unsched == 0` (the scheduler never bound
a pod that drasim's model says does not fit, and never rejected one that fits), and the binary hash and
clean-tree checks pass. kube-scheduler logs to stderr; those logs are kept in `<tag>.log` and are not
judged.
