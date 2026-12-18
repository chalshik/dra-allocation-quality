// drasim replays GPU workloads from a production trace against the unmodified
// Kubernetes DRA structured allocator and measures how much GPU capacity each
// node-selection and device-selection policy leaves unallocated.
package main

import (
	"container/heap"
	"flag"
	"fmt"
	"hash"
	"hash/fnv"
	"math"
	"math/rand/v2"
	"os"
	"sort"
	"strings"
	"time"

	resourceapi "k8s.io/api/resource/v1"
)

type Sim struct {
	s       Scenario
	nodes   []*Node
	bridge  *Bridge
	w       *Workload
	wrng    *rand.Rand // workload stream: task draws and churn arrival times (seeded by -seed)
	prng    *rand.Rand // policy stream: tie-breaks (seeded by -seed, other stream id)
	wfp     *workloadFP
	nodePol string
	devPol  string
	start   int
	toFind  int
	buf     []*Node
	capM    int64

	usedOrig      int64 // GPU demand of running tasks, in milli
	predMismatch  int64
	valChecks     int64
	valDisagree   int64
	noAlloc       bool
	validateEvery int

	// R12 (Q13b), output only: placements of pods without a GPU request on GPU nodes, how many
	// of them found at least one idle GPU on the chosen node, and the idle GPUs summed over them.
	// Counted at every placement (in churn mode the warm-up included).
	cpPlaced, cpOnIdle, cpIdleSum int64
}

func (sim *Sim) candidates(d *Demand) []*Node {
	n := len(sim.nodes)
	found := sim.buf[:0]
	processed := 0
	for i := 0; i < n && len(found) < sim.toFind; i++ {
		node := sim.nodes[(sim.start+i)%n]
		processed++
		if node.fits(sim.s, d) {
			found = append(found, node)
		}
	}
	sim.start = (sim.start + processed) % n
	sim.buf = found
	return found
}

type placement struct {
	node *Node
	d    Demand
	c    Choice
	res  []resourceapi.DeviceRequestAllocationResult
}

// schedule tries to place one demand; nil means unschedulable.
func (sim *Sim) schedule(d *Demand) (*placement, error) {
	cands := sim.candidates(d)
	if len(cands) == 0 {
		return nil, nil
	}
	return sim.placeAmong(cands, d)
}

// placeAmong scores the feasible nodes cands, places d on the chosen one through the allocator
// and returns the placement. Split out of schedule unchanged (R13), so that the queue can place a
// waiting task on the one node a departure has just freed.
func (sim *Sim) placeAmong(cands []*Node, d *Demand) (*placement, error) {
	node, want := pickNode(sim.s, cands, d, sim.nodePol, sim.devPol, sim.w, sim.prng)
	if d.Kind == 0 && len(node.used) > 0 {
		ic := int64(node.idleCount(sim.s))
		sim.cpPlaced++
		sim.cpIdleSum += ic
		if ic > 0 {
			sim.cpOnIdle++
		}
	}
	p := &placement{node: node, d: *d, c: want}
	if d.Kind != 0 && !sim.noAlloc {
		res, got, err := sim.bridge.place(node, d, want, sim.devPol)
		if err != nil {
			return nil, err
		}
		if !sameChoice(got, want) {
			sim.predMismatch++
		}
		p.res, p.c = res, got
		sim.bridge.commit(node, res, +1)
	}
	node.apply(sim.s, d, p.c, +1)
	sim.usedOrig += int64(d.Orig)
	return p, nil
}

func (sim *Sim) release(p *placement) {
	if p.res != nil {
		sim.bridge.commit(p.node, p.res, -1)
	}
	p.node.apply(sim.s, &p.d, p.c, -1)
	sim.usedOrig -= int64(p.d.Orig)
}

func sameChoice(a, b Choice) bool {
	if len(a.gpus) != len(b.gpus) || (len(a.gpus) == 1 && a.start != b.start) {
		return false
	}
	x := append([]int(nil), a.gpus...)
	y := append([]int(nil), b.gpus...)
	sort.Ints(x)
	sort.Ints(y)
	for i := range x {
		if x[i] != y[i] {
			return false
		}
	}
	return true
}

// validate compares the mirror's device-side feasibility with the upstream
// allocator's on every node for one demand.
func (sim *Sim) validate(d *Demand) error {
	if d.Kind == 0 {
		return nil
	}
	for _, n := range sim.nodes {
		_, ok, err := sim.bridge.run(n, d, sim.bridge.nodes[n.idx].natural)
		if err != nil {
			return err
		}
		sim.valChecks++
		if ok != n.gpuFits(sim.s, d) {
			sim.valDisagree++
		}
	}
	return nil
}

type depHeap []struct {
	t float64
	p *placement
}

func (h depHeap) Len() int           { return len(h) }
func (h depHeap) Less(i, j int) bool { return h[i].t < h[j].t }
func (h depHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *depHeap) Push(x interface{}) {
	*h = append(*h, x.(struct {
		t float64
		p *placement
	}))
}
func (h *depHeap) Pop() interface{} {
	old := *h
	x := old[len(old)-1]
	*h = old[:len(old)-1]
	return x
}

func main() {
	nodesPath := flag.String("nodes", "trace/openb_node_list_gpu_node.csv", "node list CSV")
	podsPath := flag.String("pods", "trace/openb_pod_list_default.csv", "pod list CSV")
	scen := flag.String("scenario", "shared", "whole | shared | mig")
	nodePol := flag.String("node", "default", "default | random | cpupack | devcount | devcap | bestfit | fgd | blend | blendall | lex | lexall | lexpack | lexpackall | fitmost")
	devPol := flag.String("dev", "ff", "ff | pref | bf | fgd")
	seed := flag.Uint64("seed", 1, "random seed")
	stop := flag.Float64("stop", 1.0, "inflate: stop when arrived GPU demand reaches this fraction of capacity")
	pct := flag.Int("pct", 0, "percentageOfNodesToScore (0 = kube-scheduler adaptive default, 100 = all)")
	mode := flag.String("mode", "inflate", "inflate | churn")
	rho := flag.Float64("rho", 0.95, "churn: offered GPU load")
	arrivals := flag.Int("arrivals", 60000, "churn: number of arrivals")
	warm := flag.Float64("warm", 0.33, "churn: fraction of arrivals discarded as warm-up")
	durCap := flag.Float64("durcap", 0, "churn: cap task durations at this quantile (0 = no cap)")
	qCheck := flag.Int("qcheck", 0, "churn -queue: every N arrivals, count waiting tasks that fit some node (must stay 0)")
	queueOn := flag.Bool("queue", false, "churn: a task that fits no node waits in a FIFO queue instead of being rejected (R13)")
	validate := flag.Int("validate", 0, "check mirror vs allocator feasibility on all nodes every N tasks")
	noAlloc := flag.Bool("noalloc", false, "skip the upstream allocator (mirror only; for exploration)")
	curve := flag.String("curve", "", "inflate: write arrived%,allocated% curve to this CSV")
	q21 := flag.String("q21", "", "inflate: diagnostics for open question Q21 (read-only): PREFIX.free8.csv per arrived percent, PREFIX.lost.csv per lost multi-GPU task")
	header := flag.Bool("header", false, "print the CSV header and exit")
	gpuOnly := flag.Bool("gpuonly", false, "drop tasks without a GPU request (GPU nodes reserved for GPU pods)")
	flag.Float64Var(&cpuScale, "cpuscale", 1.0, "multiply every node's CPU by this factor")
	flag.Float64Var(&memScale, "memscale", 1.0, "multiply every node's memory by this factor")
	flag.BoolVar(&keepCPUNodes, "allnodes", false, "keep nodes without GPUs (use with the all-node list)")
	flag.Int64Var(&blendW, "w", 1, "device-score weight for -node blend | fitmost")
	flag.Int64Var(&wDiv, "wdiv", 1, "blend/blendall: divide the device score by this (w/wdiv as the effective weight)")
	flag.StringVar(&balancedMode, "balanced", "v1373", "BalancedAllocation formula: v1373 (kube-scheduler v1.37.3) | legacy (drasim up to batch R1)")
	flag.StringVar(&tieBreak, "tiebreak", "random", "random | first | last | lowidx (equal-score candidates)")
	flag.Float64Var(&cpuPodScale, "cpupodscale", 1, "multiply the CPU request of pods without a GPU request")
	flag.Float64Var(&memPodScale, "mempodscale", 1, "multiply the memory request of pods without a GPU request")
	flag.StringVar(&allocFeatures, "features", "model", "allocator features: model (only what the device model uses; all batches up to R13) | scheduler (a default kube-scheduler's, from the linked tree's feature gates)")
	variant := flag.Bool("variant", false, "print the allocator implementation and features for node 0, then exit")
	flag.Parse()
	if allocFeatures != "model" && allocFeatures != "scheduler" {
		fmt.Fprintln(os.Stderr, "error: -features must be model or scheduler")
		os.Exit(2)
	}
	if balancedMode != "v1373" && balancedMode != "legacy" {
		fmt.Fprintln(os.Stderr, "error: -balanced must be v1373 or legacy")
		os.Exit(2)
	}
	if tieBreak != "random" && tieBreak != "first" && tieBreak != "last" && tieBreak != "lowidx" {
		fmt.Fprintln(os.Stderr, "error: -tiebreak must be random, first, last or lowidx")
		os.Exit(2)
	}
	if *q21 != "" && (*mode != "inflate" || *noAlloc) {
		fmt.Fprintln(os.Stderr, "error: -q21 needs -mode inflate and the allocator")
		os.Exit(2)
	}
	if *queueOn && *mode != "churn" {
		fmt.Fprintln(os.Stderr, "error: -queue needs -mode churn")
		os.Exit(2)
	}
	if wDiv < 1 {
		fmt.Fprintln(os.Stderr, "error: -wdiv must be >= 1")
		os.Exit(2)
	}

	if *header {
		if *mode == "churn" {
			fmt.Print("util_avg_pct,failed_work_pct,horizon_h,")
		}
		fmt.Println("mode,scenario,pods,node,dev,pct,seed,param,tasks,placed,failed,arrived_milli,alloc_milli,cap_milli,unalloc_pct,failed_demand_pct,idle_gpus,gpu_idle_nodes,frag_pct,alloc_calls,alloc_ms,pred_mismatch,val_checks,val_disagree,wall_ms,w,gpuonly,allnodes,gpunode_cpu_alloc_pct,cpuscale,rej_time_8gpu_pct,rej_time_4gpu_pct,rej_time_2gpu_pct,rej_time_1gpu_pct,rej_time_frac_pct,offered_time_8gpu_pct,workload_fp,wdiv,tiebreak,cpupodscale,med_gpu_task_cpu,med_gpu_task_mem,idlegpu_nodes,idlegpu_node_cpu_free_pct,idlegpu_node_mem_free_pct,idle_gpus_cpu_starved,idle_gpus_mem_starved,idle_gpus_starved,balanced,mempodscale,cpupod_placed_gpunodes,cpupod_place_idlegpu_pct,cpupod_place_idlegpus_mean,gpunode_cpupod_cpuused_pct,starved_cpupod_cpuused_pct,cpupod_cpu_on_starved_pct,queue,wait_gpu_h,wait_mean_8gpu_h,wait_med_8gpu_h,wait_mean_4gpu_h,wait_mean_2gpu_h,wait_mean_1gpu_h,wait_mean_frac_h,wait_mean_cpu_h,n_8gpu,censored_8gpu,censored_all,queued_work_pct,queue_len_end,queue_8gpu_end,queue_invariant_viol,starts_8gpu_window")
		return
	}
	s := map[string]Scenario{"whole": Whole, "shared": Shared, "mig": MIG}[*scen]
	specs, err := loadNodes(*nodesPath)
	must(err)
	tasks, err := loadTasks(*podsPath)
	must(err)
	if *gpuOnly {
		kept := tasks[:0]
		for _, t := range tasks {
			if t.NumGPU > 0 {
				kept = append(kept, t)
			}
		}
		tasks = kept
	}

	sim := &Sim{s: s, nodePol: *nodePol, devPol: *devPol, noAlloc: *noAlloc, validateEvery: *validate}
	if sim.nodePol == "fgd" {
		sim.devPol = "fgd"
	}
	for i, sp := range specs {
		sp.CPU = int64(float64(sp.CPU) * cpuScale)
		sp.Mem = int64(float64(sp.Mem) * memScale)
		n := &Node{idx: i, spec: sp, used: make([]int, sp.GPU), mask: make([]uint8, sp.GPU)}
		sim.nodes = append(sim.nodes, n)
		sim.capM += int64(sp.GPU) * 1000
	}
	// R1a (decisions.md 2026-12-05): separate streams, so that every policy run with the same seed
	// draws the same task sequence (paired comparisons). The workload stream keeps the old seeding.
	sim.wrng = rand.New(rand.NewPCG(*seed, 0x9e3779b97f4a7c15))
	sim.prng = rand.New(rand.NewPCG(*seed, 0xda942042e4dd58b5))
	sim.wfp = newWorkloadFP()
	sim.w = buildWorkload(s, tasks)
	sim.toFind = numToFind(len(sim.nodes), *pct)
	if !*noAlloc {
		sim.bridge = newBridge(s, sim.nodes)
	}
	if *variant {
		if sim.bridge == nil {
			fmt.Fprintln(os.Stderr, "error: -variant needs the allocator")
			os.Exit(2)
		}
		fmt.Println(sim.bridge.variantReport())
		os.Exit(0)
	}

	t0 := time.Now()
	var nTasks, placed, failed int
	var arrived, alloc, failedM int64
	var lost [3]int64 // lost demand by class: multi-GPU, one whole GPU, share
	param := *stop
	var area, workArr, workLost, tMeasure, lastT, tStart float64

	if *mode == "inflate" {
		var cf *os.File
		if *curve != "" {
			cf, err = os.Create(*curve)
			must(err)
			defer cf.Close()
			fmt.Fprintln(cf, "arrived_pct,alloc_pct,lost_multi_pct,lost_single_pct,lost_share_pct")
		}
		var qf, ql *os.File
		if *q21 != "" {
			qf, err = os.Create(*q21 + ".free8.csv")
			must(err)
			defer qf.Close()
			fmt.Fprintln(qf, q21FreeHeader)
			ql, err = os.Create(*q21 + ".lost.csv")
			must(err)
			defer ql.Close()
			fmt.Fprintln(ql, q21LostHeader)
		}
		next, nextQ := 1.0, 1.0
		for float64(arrived) < *stop*float64(sim.capM) {
			t := &tasks[sim.drawTask(len(tasks))]
			d := demandFor(s, t)
			nTasks++
			arrived += int64(d.Orig)
			if sim.validateEvery > 0 && nTasks%sim.validateEvery == 0 {
				must(sim.validate(&d))
			}
			p, err := sim.schedule(&d)
			must(err)
			if p == nil {
				failed++
				failedM += int64(d.Orig)
				lost[classOf(t)] += int64(d.Orig)
				if ql != nil && classOf(t) == 0 {
					row, err := sim.q21Lost(&d, arrived-int64(d.Orig))
					must(err)
					fmt.Fprintf(ql, "%.4f,%s\n", 100*float64(arrived)/float64(sim.capM), row)
				}
			} else {
				placed++
				alloc += int64(d.Orig)
			}
			for cf != nil && 100*float64(arrived)/float64(sim.capM) >= next {
				c := 100 / float64(sim.capM)
				fmt.Fprintf(cf, "%.0f,%.4f,%.4f,%.4f,%.4f\n", next, c*float64(alloc), c*float64(lost[0]), c*float64(lost[1]), c*float64(lost[2]))
				next++
			}
			for qf != nil && 100*float64(arrived)/float64(sim.capM) >= nextQ {
				fmt.Fprintf(qf, "%.0f,%s\n", nextQ, sim.q21Free())
				nextQ++
			}
		}
	} else {
		// Loss system: Poisson arrivals, task durations from the trace, a task
		// that finds no feasible node at arrival is rejected.
		var durs []float64
		for i := range tasks {
			if tasks[i].Delete > tasks[i].Create {
				durs = append(durs, float64(tasks[i].Delete-tasks[i].Create))
			}
		}
		sort.Float64s(durs)
		capDur := math.Inf(1)
		if *durCap > 0 {
			capDur = durs[int(*durCap*float64(len(durs)-1))]
		}
		med := durs[len(durs)/2]
		dur := func(t *TaskSpec) float64 {
			x := med
			if t.Delete > t.Create {
				x = float64(t.Delete - t.Create)
			}
			return math.Min(x, capDur)
		}
		work := 0.0 // E[gpu-milli * duration]
		for i := range tasks {
			work += float64(tasks[i].NumGPU*tasks[i].Milli) * dur(&tasks[i])
		}
		work /= float64(len(tasks))
		lambda := *rho * float64(sim.capM) / work
		param = *rho
		h := &depHeap{}
		now := 0.0
		var q []queued // R13: waiting tasks, in arrival order
		warmN := int(*warm * float64(*arrivals))
		for i := 0; i < *arrivals; i++ {
			if i == warmN {
				tStart = lastT
			}
			now += sim.drawGap() / lambda
			for h.Len() > 0 && (*h)[0].t <= now {
				x := heap.Pop(h).(struct {
					t float64
					p *placement
				})
				if i >= warmN {
					area += float64(sim.usedOrig) * (x.t - lastT)
					lastT = x.t
				}
				sim.release(x.p)
				if *queueOn && len(q) > 0 {
					// A waiting task fitted no node when it last tried, and only a departure frees
					// resources, so the node just freed is the only node it can now fit: kube-scheduler
					// would re-filter every node and find this one alone. Retried in arrival order.
					n := x.p.node
					kept := q[:0]
					for k := range q {
						it := q[k]
						if n.fits(s, &it.d) {
							p2, err := sim.placeAmong([]*Node{n}, &it.d)
							must(err)
							heap.Push(h, struct {
								t float64
								p *placement
							}{x.t + it.dur, p2})
							if it.measured {
								qs.rec(&it, x.t-it.at, false)
							}
							if it.cls == 0 && i >= warmN {
								qs.starts8++ // started inside the measured window, whenever it arrived
							}
							continue
						}
						kept = append(kept, it)
					}
					q = kept
				}
			}
			if i >= warmN {
				area += float64(sim.usedOrig) * (now - lastT)
				tMeasure = now - tStart
			}
			lastT = now
			if *qCheck > 0 && i%*qCheck == 0 {
				for k := range q {
					for _, n := range sim.nodes {
						if n.fits(s, &q[k].d) {
							qs.violations++
							break
						}
					}
				}
			}
			t := &tasks[sim.drawTask(len(tasks))]
			d := demandFor(s, t)
			p, err := sim.schedule(&d)
			must(err)
			if p != nil {
				heap.Push(h, struct {
					t float64
					p *placement
				}{now + dur(t), p})
			}
			if *queueOn {
				it := queued{at: now, dur: dur(t), w: float64(d.Orig) * dur(t), cls: waitClass(t), d: d, measured: i >= warmN}
				if p == nil {
					q = append(q, it)
				} else if it.measured {
					qs.rec(&it, 0, false)
					if it.cls == 0 {
						qs.starts8++
					}
				}
			}
			if i < warmN {
				continue
			}
			nTasks++
			arrived += int64(d.Orig)
			workArr += float64(d.Orig) * dur(t)
			wArrC[sizeClass(t)] += float64(d.Orig) * dur(t)
			if p == nil && *queueOn {
				// waiting, not lost: counted by qs when it starts or at the end
			} else if p == nil {
				failed++
				failedM += int64(d.Orig)
				workLost += float64(d.Orig) * dur(t)
				wLostC[sizeClass(t)] += float64(d.Orig) * dur(t)
			} else {
				placed++
				alloc += int64(d.Orig)
			}
		}
		for k := range q {
			if q[k].measured {
				qs.rec(&q[k], now-q[k].at, true)
				qs.queuedWork += q[k].w
			}
			if q[k].cls == 0 {
				qs.queue8End++
			}
		}
		qs.queueEnd = len(q)
		qs.workArr = workArr
		// churn-only columns: time-averaged GPU utilisation over the measured
		// window, share of offered GPU-time rejected, simulated hours measured
		fmt.Printf("%.4f,%.4f,%.1f,", 100*area/(tMeasure*float64(sim.capM)), 100*workLost/math.Max(1, workArr), tMeasure/3600)
	}

	// end-of-run cluster state
	idleG, idleN := 0, 0
	fragSum, freeSum := 0.0, 0.0
	var usedM int64
	for _, n := range sim.nodes {
		ic := n.idleCount(s)
		idleG += ic
		if ic == len(n.used) {
			idleN++
		}
		fragSum += sim.w.frag(s, n)
		freeSum += float64(n.freeAll(s))
		usedM += int64(len(n.used)*1000 - n.freeAll(s))
	}
	unalloc := 100 * float64(sim.capM-alloc) / float64(sim.capM)
	if *mode == "churn" {
		unalloc = 100 * float64(sim.capM-usedM) / float64(sim.capM)
	}
	fragPct := 0.0
	if freeSum > 0 {
		fragPct = 100 * fragSum / freeSum
	}
	var calls, ms int64
	if sim.bridge != nil {
		calls, ms = sim.bridge.Calls, sim.bridge.Nanos/1e6
	}
	var cpuU, cpuC int64
	for _, n := range sim.nodes {
		if len(n.used) > 0 {
			cpuU += n.cpuUsed
			cpuC += n.spec.CPU
		}
	}
	cpuAllocPct := 100 * float64(cpuU) / math.Max(1, float64(cpuC))
	// Per-node mechanism columns (plan step 1, D4): where do idle GPUs sit? An idle GPU is
	// CPU-starved (mem-starved) if its node's free CPU (memory) is below the median CPU
	// (memory) request of the GPU tasks in the pod list: a typical GPU task cannot use it.
	// Median = lower middle element; fixed before R1 (decisions.md [REG] R1).
	var gCPU, gMem []int64
	for i := range tasks {
		if tasks[i].NumGPU >= 1 {
			gCPU = append(gCPU, tasks[i].CPU)
			gMem = append(gMem, tasks[i].Mem)
		}
	}
	lowMedian := func(v []int64) int64 {
		if len(v) == 0 {
			return 0
		}
		sort.Slice(v, func(i, j int) bool { return v[i] < v[j] })
		return v[(len(v)-1)/2]
	}
	minCPU, minMem := lowMedian(gCPU), lowMedian(gMem)
	// R12 (Q13b): CPU held by pods without a GPU request, as a share of the allocated CPU, over all
	// GPU nodes and over the nodes that hold a CPU-starved idle GPU (composition, not level: a starved
	// node has little free CPU by definition); and the share of those pods' CPU on GPU nodes that sits
	// on the latter. In fill-up nothing departs, so this records every placement.
	var cpGN, usedGN, cpSt, usedSt int64
	var igNodes, igCPUStarved, igMemStarved, igStarved int
	var igCPUFree, igCPUCap, igMemFree, igMemCap int64
	for _, n := range sim.nodes {
		ic := n.idleCount(s)
		if ic == 0 {
			continue
		}
		igNodes++
		igCPUFree += n.freeCPU()
		igCPUCap += n.spec.CPU
		igMemFree += n.freeMem()
		igMemCap += n.spec.Mem
		cs, ms := n.freeCPU() < minCPU, n.freeMem() < minMem
		if cs {
			igCPUStarved += ic
			cpSt += n.cpuClaimless
			usedSt += n.cpuUsed
		}
		if ms {
			igMemStarved += ic
		}
		if cs || ms {
			igStarved += ic
		}
	}
	for _, n := range sim.nodes {
		if len(n.used) > 0 {
			cpGN += n.cpuClaimless
			usedGN += n.cpuUsed
		}
	}
	igCPUFreePct := 100 * float64(igCPUFree) / math.Max(1, float64(igCPUCap))
	igMemFreePct := 100 * float64(igMemFree) / math.Max(1, float64(igMemCap))
	pods := strings.TrimSuffix(strings.TrimPrefix((*podsPath)[strings.LastIndex(*podsPath, "/")+1:], "openb_pod_list_"), ".csv")
	fmt.Printf("%s,%s,%s,%s,%s,%d,%d,%.3f,%d,%d,%d,%d,%d,%d,%.4f,%.4f,%d,%d,%.3f,%d,%d,%d,%d,%d,%d,%d,%t,%t,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%s,%d,%s,%.2f,%d,%d,%d,%.2f,%.2f,%d,%d,%d,%s,%.2f,%d,%.2f,%.3f,%.2f,%.2f,%.2f,%s\n",
		*mode, s, pods, sim.nodePol, sim.devPol, *pct, *seed, param, nTasks, placed, failed, arrived, alloc, sim.capM,
		unalloc, 100*float64(failedM)/math.Max(1, float64(arrived)), idleG, idleN, fragPct,
		calls, ms, sim.predMismatch, sim.valChecks, sim.valDisagree, time.Since(t0).Milliseconds(),
		blendW, *gpuOnly, keepCPUNodes, cpuAllocPct,
		cpuScale, rejPct(0), rejPct(1), rejPct(2), rejPct(3), rejPct(4), 100*wArrC[0]/math.Max(1, wArrC[0]+wArrC[1]+wArrC[2]+wArrC[3]+wArrC[4]), sim.wfp.String(), wDiv, tieBreak, cpuPodScale,
		minCPU, minMem, igNodes, igCPUFreePct, igMemFreePct, igCPUStarved, igMemStarved, igStarved, balancedMode, memPodScale,
		sim.cpPlaced, 100*float64(sim.cpOnIdle)/math.Max(1, float64(sim.cpPlaced)), float64(sim.cpIdleSum)/math.Max(1, float64(sim.cpPlaced)),
		100*float64(cpGN)/math.Max(1, float64(usedGN)), 100*float64(cpSt)/math.Max(1, float64(usedSt)), 100*float64(cpSt)/math.Max(1, float64(cpGN)), qs.columns(*queueOn))
}

// classOf groups a task by the shape of its GPU request.
// Churn accounting by request size: 8, 4, 2 GPUs, one whole GPU, fractional.
var wArrC, wLostC [5]float64

func sizeClass(t *TaskSpec) int {
	switch {
	case t.NumGPU >= 8:
		return 0
	case t.NumGPU >= 4:
		return 1
	case t.NumGPU >= 2:
		return 2
	case t.Milli >= 1000:
		return 3
	}
	return 4
}

func rejPct(i int) float64 { return 100 * wLostC[i] / math.Max(1, wArrC[i]) }

// cpuScale and memScale multiply every node's CPU and memory.
var cpuScale, memScale = 1.0, 1.0

func classOf(t *TaskSpec) int {
	switch {
	case t.NumGPU >= 2:
		return 0
	case t.Milli >= 1000:
		return 1
	}
	return 2
}

func must(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}

// workloadFP fingerprints everything drawn from the workload stream (FNV-64a over the draws),
// so that analysis can verify, run by run, that paired runs saw the same workload.
type workloadFP struct{ h hash.Hash64 }

func newWorkloadFP() *workloadFP { return &workloadFP{h: fnv.New64a()} }

func (f *workloadFP) add(x uint64) {
	var b [8]byte
	for i := range b {
		b[i] = byte(x >> (8 * i))
	}
	f.h.Write(b[:])
}

func (f *workloadFP) String() string { return fmt.Sprintf("%016x", f.h.Sum64()) }

func (sim *Sim) drawTask(n int) int {
	i := sim.wrng.IntN(n)
	sim.wfp.add(uint64(i))
	return i
}

func (sim *Sim) drawGap() float64 {
	g := sim.wrng.ExpFloat64()
	sim.wfp.add(math.Float64bits(g))
	return g
}

// R13 queue: a task that fits no node waits (FIFO) and is retried at departures.
type queued struct {
	at, dur, w float64 // arrival time, duration (s), GPU-time (milli x s)
	cls        int     // waitClass
	d          Demand
	measured   bool // arrived after warm-up
}

// waitClass is sizeClass for GPU tasks (0: >= 8 GPUs, 1: 4-7, 2: 2-3, 3: one whole GPU, 4: fractional)
// and 5 for tasks without a GPU request.
func waitClass(t *TaskSpec) int {
	if t.NumGPU == 0 {
		return 5
	}
	return sizeClass(t)
}

// qStats accumulates waits (s) of measured arrivals: started tasks with bind time - arrival time,
// tasks still waiting at the last arrival with last arrival - arrival time (censored, a lower bound).
type qStats struct {
	n, cens             [6]int
	sumWait             [6]float64
	waits8              []float64
	wSum, wWait         float64 // GPU-time weights and GPU-time-weighted waits, GPU tasks
	queuedWork          float64
	workArr             float64
	queueEnd, queue8End int
	violations          int // -qcheck: waiting tasks found to fit some node (must be 0)
	starts8             int // 8-GPU tasks started inside the measured window (warm-up arrivals included)
}

var qs qStats

func (qs *qStats) rec(it *queued, wait float64, censored bool) {
	qs.n[it.cls]++
	qs.sumWait[it.cls] += wait
	if censored {
		qs.cens[it.cls]++
	}
	if it.cls == 0 {
		qs.waits8 = append(qs.waits8, wait)
	}
	if it.cls != 5 {
		qs.wSum += it.w
		qs.wWait += it.w * wait
	}
}

func (qs *qStats) columns(on bool) string {
	h := func(x float64) string { return fmt.Sprintf("%.4f", x/3600) }
	mean := func(c int) string { return h(qs.sumWait[c] / math.Max(1, float64(qs.n[c]))) }
	med := 0.0
	if k := len(qs.waits8); k > 0 {
		w := append([]float64(nil), qs.waits8...)
		sort.Float64s(w)
		med = w[(k-1)/2]
		if k%2 == 0 {
			med = (w[k/2-1] + w[k/2]) / 2
		}
	}
	cens := 0
	for _, c := range qs.cens {
		cens += c
	}
	return fmt.Sprintf("%t,%s,%s,%s,%s,%s,%s,%s,%s,%d,%d,%d,%.4f,%d,%d,%d,%d", on,
		h(qs.wWait/math.Max(1, qs.wSum)), mean(0), h(med), mean(1), mean(2), mean(3), mean(4), mean(5),
		qs.n[0], qs.cens[0], cens, 100*qs.queuedWork/math.Max(1, qs.workArr), qs.queueEnd, qs.queue8End, qs.violations, qs.starts8)
}
