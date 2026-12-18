# drasim

A trace-replay simulator built around the unmodified Kubernetes DRA allocator
(`k8s.io/dynamic-resource-allocation/structured`, Kubernetes v1.37.3). The simulator chooses the node.
On that node, the upstream allocator chooses the devices. For each placement, drasim also predicts
the allocator's choice from its own model of the node, and counts disagreements (`pred_mismatch`).

## Build

    git clone --depth 1 --branch v1.37.3 https://github.com/kubernetes/kubernetes
    K8S_SRC=$PWD/kubernetes GO=go ./build.sh        # Go 1.26.6; uses the checkout's vendored modules

`build.sh` copies `src/*.go` into `cmd/drasim` of the checkout and builds there, so the allocator is
the checkout's own code. `../tools/setup_build.sh` does the same, with pinned versions and checksums.

## Usage

    ./drasim -scenario shared -node default -dev ff -seed 2 -curve curve.csv > row.csv
    ./drasim -header                                 # column names of the output row

One run writes one CSV row to stdout. Workloads:

- `-mode inflate` (fill-up, the default): tasks are drawn from the pod list without departures, until
  the arrived GPU demand reaches `-stop` times the capacity.
- `-mode churn`: Poisson arrivals at offered load `-rho`, trace durations capped at the `-durcap`
  quantile; the first `-warm` fraction of `-arrivals` is warm-up and is not measured.

A task that fits no candidate node is counted as lost. With `-queue` (churn only), it instead waits in a FIFO queue and is retried when departures free capacity (batch R13).

Node policies (`-node`):

| Flag | Policy |
|---|---|
| `default` | kube-scheduler defaults: NodeResourcesFit (LeastAllocated over CPU and memory) and BalancedAllocation; device-blind |
| `devcount` | MostAllocated over the number of devices in use on the node |
| `devcap` | MostAllocated over the GPU capacity in use on the node |
| `fgd` | minimum fragmentation increase over nodes and devices (Weng et al., ATC 2023) |
| `blend -w w` | default plugins plus w × device MostAllocated, for pods with a claim (the paper's `blend(w)`) |
| `blendall -w w` | `blend`, plus a score that steers pods without a claim away from free GPUs (`blend+avoid(w)`) |
| `lex`, `lexall` | device score first, default plugins break ties |
| `cpupack`, `bestfit`, `random`, `fitmost` | further baselines |

Device policies (`-dev`): `ff` first fit in driver order (what the allocator does), `pref` first fit in
the preferred MIG order, `bf` tightest GPU, `fgd` least fragmentation.

Other settings:

| Paper | Flag |
|---|---|
| Shared / MIG / whole devices | `-scenario shared \| mig \| whole` |
| Mixed cluster / GPU nodes reserved / all nodes | default / `-gpuonly` / `-allnodes -nodes trace/openb_node_list_all_node.csv` |
| Every node scored | `-pct 100` (default 0: kube-scheduler's adaptive sampling) |
| Tie-break among equal scores | `-tiebreak random \| first \| last \| lowidx` |
| Scaling CPU-only pods' requests | `-cpupodscale f`, `-mempodscale f` |
| Scaling node supply | `-cpuscale f`, `-memscale f` |
| BalancedAllocation formula | `-balanced v1373` (default, kube-scheduler v1.37.3) or `legacy`. The binaries of batches R1, KT3, R2 and KT2rc computed `legacy` without the flag; to rerun those job lists with this source, add `-balanced legacy` to each job |
| Validation | `-validate N`: every N tasks, check drasim's feasibility model against the allocator on every node |
| Allocator feature set | `-features model` (default: only the features the device model uses; every batch up to R13) or `scheduler` (the feature set a default kube-scheduler of the linked tree passes, and with it the allocator variant that scheduler runs; batch R14). `-variant` prints the allocator implementation and features for node 0, then exits |
| Lost-task diagnostics (fill-up) | `-q21 PREFIX` writes `PREFIX.free8.csv` (per arrived percent: 8-GPU nodes with every GPU idle, by node type) and `PREFIX.lost.csv` (per lost multi-GPU task: its size, the nodes that could hold it when empty, and how many of them have enough idle GPUs, CPU and memory now, checked against the allocator). Read-only: the output row is unchanged (batch R15) |

`-seed` seeds two random streams: one for the workload and one for the policy's tie-breaks. With the same
seed, every policy sees the same task sequence; the `workload_fp` column records a fingerprint of it.
A run is deterministic for a given binary, flags and seed.

## Real kube-scheduler replay

    K8S_SRC=$PWD/kubernetes GO=go real/build_real.sh     # builds real/drareplay.test

`real/replay_test.go` starts etcd, kube-apiserver and kube-scheduler v1.37.3 in one process, creates the
nodes and ResourceSlices, and submits the fill-up workload pod by pod. `real/plugin.go` is an
out-of-tree Score plugin that implements `blend` and `blendall`. Parameters are environment variables:
`DRA_POLICY` (default | blend | blendall), `DRA_W`, `DRA_SCEN`, `DRA_SEED`, `DRA_GPUONLY`, `DRA_PCT`,
`DRA_PODS`, `DRA_STOP`, `DRA_MAXNODES`, `DRA_OUT`, `DRA_CURVE`, `DRA_ROOT`. Only shared and whole device
models are supported. `../tools/run_real.py` runs a job list of replays (`../jobs/R5.txt`, `../jobs/R5b.txt`).
