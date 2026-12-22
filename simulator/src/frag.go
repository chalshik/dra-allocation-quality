package main

import "sort"

// keyStat groups the target workload by GPU demand. Within a group, tasks are
// kept as a CPU-sorted popularity prefix sum so that "share of this group that
// fits the node's free CPU" is one binary search.
type keyStat struct {
	kind, val int
	cpus      []int64
	cum       []float64
	total     float64
}

// Workload is the target workload M of Weng et al. (ATC '23): task types with
// popularity taken from the trace.
type Workload struct{ keys []keyStat }

func buildWorkload(s Scenario, tasks []TaskSpec) *Workload {
	type k struct{ kind, val int }
	groups := map[k]map[int64]float64{}
	for i := range tasks {
		d := demandFor(s, &tasks[i])
		key := k{d.Kind, 0}
		switch d.Kind {
		case 1:
			if s == MIG {
				key.val = d.Prof
			} else {
				key.val = d.Milli
			}
		case 2:
			key.val = d.K
		}
		if groups[key] == nil {
			groups[key] = map[int64]float64{}
		}
		groups[key][d.CPU] += 1.0 / float64(len(tasks))
	}
	w := &Workload{}
	for key, m := range groups {
		ks := keyStat{kind: key.kind, val: key.val}
		for c := range m {
			ks.cpus = append(ks.cpus, c)
		}
		sort.Slice(ks.cpus, func(i, j int) bool { return ks.cpus[i] < ks.cpus[j] })
		acc := 0.0
		for _, c := range ks.cpus {
			acc += m[c]
			ks.cum = append(ks.cum, acc)
		}
		ks.total = acc
		w.keys = append(w.keys, ks)
	}
	sort.Slice(w.keys, func(i, j int) bool {
		if w.keys[i].kind != w.keys[j].kind {
			return w.keys[i].kind < w.keys[j].kind
		}
		return w.keys[i].val < w.keys[j].val
	})
	return w
}

func (ks *keyStat) fitShare(freeCPU int64) float64 {
	i := sort.Search(len(ks.cpus), func(i int) bool { return ks.cpus[i] > freeCPU })
	if i == 0 {
		return 0
	}
	return ks.cum[i-1]
}

// frag is the node-level expected fragmentation F_n(M) of Weng et al., Eq. 1-3,
// in milli-GPU. For MIG a GPU "can serve" a share task when a valid placement
// of its profile is free, and a GPU's free capacity is its free memory slices.
func (w *Workload) frag(s Scenario, n *Node) float64 {
	freeAll := float64(n.freeAll(s))
	if freeAll == 0 {
		return 0
	}
	fc := n.freeCPU()
	idle := 0
	partial := 0.0
	for g := range n.used {
		if n.gpuIdle(s, g) {
			idle++
		} else {
			partial += float64(n.gpuFree(s, g))
		}
	}
	f := 0.0
	var d Demand
	for i := range w.keys {
		ks := &w.keys[i]
		pFit := ks.fitShare(fc)
		fragIfFit := freeAll
		switch ks.kind {
		case 2:
			if idle >= ks.val {
				fragIfFit = partial
			}
		case 1:
			d.Kind, d.Milli, d.Prof = 1, ks.val, ks.val
			anyServe := false
			blocked := 0.0
			for g := range n.used {
				if n.canServe(s, g, &d) {
					anyServe = true
				} else {
					blocked += float64(n.gpuFree(s, g))
				}
			}
			if anyServe {
				fragIfFit = blocked
			}
		}
		f += pFit*fragIfFit + (ks.total-pFit)*freeAll
	}
	return f
}

func (w *Workload) cached(s Scenario, n *Node) float64 {
	if !n.fValid {
		n.fCache = w.frag(s, n)
		n.fValid = true
	}
	return n.fCache
}

// delta is the fragmentation increase caused by placing d on n with choice c.
func (w *Workload) delta(s Scenario, n *Node, d *Demand, c Choice) float64 {
	before := w.cached(s, n)
	n.apply(s, d, c, +1)
	after := w.frag(s, n)
	n.apply(s, d, c, -1)
	n.fCache, n.fValid = before, true
	return after - before
}
