# Methods

## Setup

- **Kubernetes** v1.37.3, commit `f81a9c5f`, built with Go 1.26.6. The simulator links the allocator `k8s.io/dynamic-resource-allocation/structured` without changes.
- **Trace**: Alibaba cluster-trace-gpu-v2023, with 1,213 GPU nodes (6,212 GPUs), 310 CPU-only nodes and 8,152 tasks.
- **Clusters**: *mixed* (GPU nodes, all tasks), *reserved* (GPU nodes, GPU tasks only) and *all nodes* (GPU and CPU-only nodes, all tasks).
- **GPUs**: *whole*, *shared* (1,000 units per GPU) or *MIG* (partitions of an A100 40 GB).
- **Filling cluster**: tasks arrive until their GPU demand equals the capacity. Nothing departs. A task that fits no node is lost.
- **Departures**: Poisson arrivals with the durations of the trace, capped at the 99th percentile. The first half of the arrivals is warm-up. A task that fits no node is lost or, in the experiment `queue`, waits.
- **CPU supply** (`cpu_supply`): the CPU of every GPU node is multiplied by 0.75 to 1.5; memory and GPUs are unchanged. In this experiment `/cpu0.75` in a name means node CPU × 0.75. In `score_mechanism` and `pod_requests`, `/cpu0.25` means the CPU requests of the CPU-only pods × 0.25.
- **Nodes scored**: a sample, as in kube-scheduler, or every node.

## Node policies

| In the results | In the paper | |
|---|---|---|
| `default` | default | the default scores of kube-scheduler |
| `devcount` | devcount | the node with the largest share of its GPUs in use, counting the GPUs the pod requests |
| `fgd` | FGD | least growth of fragmentation (Weng et al. 2023) |
| `blend2` | scoped score | default scores plus a device score with weight 2, for GPU pods only |
| `blendall2` | extended score | the same, and CPU-only pods prefer nodes whose GPUs are already in use |
| `lex`, `lexall` | the device score alone, ties broken by the default | as the two above, but the device score decides and the default scores break ties |

`simulator/src/policy.go` defines all of them. After a policy, `-pref` stands for the preferred MIG order and `-bf` for best fit within the node; otherwise the allocator takes the first fit.

## Metrics

- **Unallocated capacity** (`unalloc_pct`): GPU capacity not allocated when the run ends, in %. One point is 62 GPUs.
- **Lost demand** (curves): GPU demand of the lost tasks so far, in points of capacity.
- **Lost GPU-time** (`failed_work_pct`): with departures, the GPU-time of the lost tasks in % of the GPU-time offered. A task counts with its full duration.
- **Idle GPUs** (`idle_gpus`): GPUs with nothing allocated when the run ends. A node is *short of CPU* if it has less free CPU than the median GPU task requests (`idle_gpus_cpu_starved`). *Short of memory* is defined the same way (`idle_gpus_mem_starved`).
- **Waiting time** (`wait_*`): start minus arrival, in hours. A task still waiting at the end counts with its wait so far. The simulated queue retries tasks in order of arrival. kube-scheduler orders them by their last attempt, so its queue can behave differently.

## Statistics

With the same seed, every policy sees the same tasks. We compare policies by the paired difference per seed and give its mean with a 95 % t-interval. Seeds are 2 to 11, and 2 to 9 for the real scheduler; seed 1 was used for trials.

A difference is **resolved** if its interval excludes 0 and its mean is at least 0.3 points. We fixed this rule before the first paired experiment, but after an earlier one without common seeds. Two systems are **equivalent** if the whole interval lies within ±0.3. Runs on different task lists cannot be paired, so we compare them with Welch's interval.

## Checks

- At every placement the simulator predicts which devices the allocator picks. All 98 million calls in `main_grid` agreed.
- On seed 2 the allocator is also asked again about every node at every 100th task. All 11.7 million answers agreed with the simulator. This covers filling clusters only.
- Cells that occur in several experiments gave identical results.
- `main_grid` gave identical results with the allocator of v1.37.4 and v1.38.0, and with the allocator features that a default scheduler turns on (`results/version_checks.csv`). Only the summary of these runs is included, because the runs themselves repeat `main_grid`.
- The simulator grew during the study: later experiments needed new options. The source here is the final one. Runs repeated with it equal the shipped results.

## The old formula

At first the simulator computed one default score, BalancedAllocation, in a wrong way: it scored the balance after adding the pod, while v1.37.3 scores the improvement. The comparison with the real scheduler revealed this. We fixed it and repeated the affected experiments. `results/old_formula/` holds the first runs, and the simulator still offers the old formula as `-balanced legacy`.
