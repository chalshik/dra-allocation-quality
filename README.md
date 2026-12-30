# Allocation quality in Kubernetes Dynamic Resource Allocation

Code and data for the paper *A Device Score That Ignores CPU-Only Pods Strands GPUs When the Cluster Fills Without Departures* (Nurmukhammed Kalmamatov, 2026; preprint: [doi:10.5281/zenodo.25791280](https://doi.org/10.5281/zenodo.25791280)).

Kubernetes Dynamic Resource Allocation (DRA) gives a pod the first GPUs that fit, and no default node score looks at GPU use. We replay the Alibaba GPU trace (1,213 nodes, 6,212 GPUs, 8,152 tasks) through the unmodified DRA allocator of Kubernetes v1.37.3 and measure how much GPU capacity this costs, and what a device-aware node score changes.

## Main result

Adding a device score only for pods that request GPUs (the *scoped score*) compared with the default scheduler, on GPU nodes that also run CPU-only pods:

| Setting | Scoped score − default | Better |
|---|---|---|
| The cluster fills, nothing departs | +5.27 points of GPU capacity unallocated [4.90, 5.64] | default |
| Tasks depart, load 0.75 | −16.30 points of GPU-time lost [−16.69, −15.91] | scoped score |
| Tasks depart, load 0.9 | −10.58 points of GPU-time lost [−11.05, −10.10] | scoped score |

Mean of 10 paired runs with 95 % intervals.

## Limits

- The penalty appears only while a cluster fills without departures. With departures the scoped score was never worse than the default.
- Its size depends on how much CPU the GPU nodes have. In simulation with shared GPUs it is 1.1 points with 25 % more CPU per node and 11.0 with 25 % less. Extending the score to CPU-only pods leaves less GPU capacity unallocated than the default, except with 25 % less CPU (0.43 points more), but turns away more tasks (144 more at the trace's CPU supply).
- The scoped score is not part of Kubernetes. It models a design discussed in [kubernetes/enhancements#4970](https://github.com/kubernetes/enhancements/issues/4970).
- We checked the simulator against a real kube-scheduler only for shared GPUs in a filling cluster. With every node scored, all 188,175 placements agreed with the simulator's scores. The results for MIG, whole GPUs and departures rest on the simulator.
- All results come from one trace.
- Some of our predictions failed, and one rule was changed after its first result. [docs/predictions.md](docs/predictions.md) lists the predictions and their outcomes.

## Quick start

Python 3.12 is enough to recompute every number of the paper from the shipped results. The figures also need matplotlib.

```sh
python3 data/download_trace.py
python3 -m analysis.report
python3 -m analysis.figures
python3 -m unittest discover -s analysis/tests -t .
```

[REPRODUCE.md](REPRODUCE.md) shows how to rebuild the simulator and rerun the experiments.

## Contents

| Folder | |
|---|---|
| `simulator/` | the simulator (Go) and the replay on a real kube-scheduler |
| `experiments/` | the run list of each experiment, and the script that runs them |
| `results/` | one row per run |
| `analysis/` | numbers and figures of the paper |
| `data/` | download script for the trace |
| `docs/` | [methods](docs/methods.md) and [predictions](docs/predictions.md) |

## Citation

See `CITATION.cff`. If you use the trace, please also cite Weng et al., *Beware of Fragmentation*, USENIX ATC 2023.

## License

Apache 2.0. The trace is not included and has its own terms; see [alibaba/clusterdata](https://github.com/alibaba/clusterdata).
