package main

import "math/bits"

// Scenario is the DRA device model under which GPUs are published.
type Scenario int

const (
	Whole  Scenario = iota // one exclusive device per GPU
	Shared                 // one device per GPU, consumable capacity (KEP-5075)
	MIG                    // partitionable devices with shared counters (KEP-4815)
)

func (s Scenario) String() string { return [...]string{"whole", "shared", "mig"}[s] }

// profile is a MIG partition profile over 8 memory slices (A100/H100 geometry).
type profile struct {
	name   string
	size   int   // memory slices consumed
	starts []int // valid placement starts, ascending (lexicographic driver order)
	pref   []int // placement order preferred by nvidia-smi (large blocks kept free)
	milli  int   // compute share in milli-GPU
}

var profiles = []profile{
	{"1g", 1, []int{0, 1, 2, 3, 4, 5, 6}, []int{6, 4, 5, 0, 1, 2, 3}, 143},
	{"2g", 2, []int{0, 2, 4}, []int{4, 0, 2}, 286},
	{"3g", 4, []int{0, 4}, []int{4, 0}, 429},
	{"4g", 4, []int{0}, []int{0}, 571},
	{"7g", 8, []int{0}, []int{0}, 1000},
}

func profileFor(milli int) int {
	for i, p := range profiles {
		if milli <= p.milli {
			return i
		}
	}
	return len(profiles) - 1
}

func sliceMask(start, size int) uint8 { return uint8(((1 << size) - 1) << start) }

// Demand is a task translated into the scenario's native request.
type Demand struct {
	CPU, Mem int64
	Kind     int // 0 none, 1 share, 2 whole
	Milli    int // Shared share: milli requested
	Prof     int // MIG share: profile index
	K        int // whole: number of GPUs
	Spec     []string
	Orig     int // original GPU demand in milli (NumGPU*Milli)
}

func demandFor(s Scenario, t *TaskSpec) Demand {
	d := Demand{CPU: t.CPU, Mem: t.Mem, Spec: t.Spec, Orig: t.NumGPU * t.Milli}
	if t.NumGPU == 0 {
		if cpuPodScale != 1 { // R4c: scale the CPU request of pods without a GPU request
			d.CPU = int64(float64(t.CPU) * cpuPodScale)
		}
		if memPodScale != 1 { // R7: scale the memory request of pods without a GPU request
			d.Mem = int64(float64(t.Mem) * memPodScale)
		}
		return d
	}
	share := t.NumGPU == 1 && t.Milli < 1000
	switch {
	case !share || s == Whole:
		d.Kind, d.K = 2, t.NumGPU
	case s == Shared:
		d.Kind, d.Milli = 1, t.Milli
	default: // MIG
		p := profileFor(t.Milli)
		if profiles[p].size == 8 {
			d.Kind, d.K = 2, 1
		} else {
			d.Kind, d.Prof = 1, p
		}
	}
	return d
}

// Node is the fast mirror of one node's state. used is milli consumed per GPU
// (Whole/Shared); mask is occupied memory slices per GPU (MIG).
type Node struct {
	idx              int
	spec             NodeSpec
	cpuUsed, memUsed int64
	cpuClaimless     int64 // R12 (Q13b): CPU held by pods without a GPU request; output only
	used             []int
	mask             []uint8
	fCache           float64
	fValid           bool
}

func (n *Node) freeCPU() int64 { return n.spec.CPU - n.cpuUsed }
func (n *Node) freeMem() int64 { return n.spec.Mem - n.memUsed }

// gpuFree returns the free capacity of GPU g in milli.
func (n *Node) gpuFree(s Scenario, g int) int {
	if s == MIG {
		return (8 - bits.OnesCount8(n.mask[g])) * 125
	}
	return 1000 - n.used[g]
}

func (n *Node) gpuIdle(s Scenario, g int) bool {
	if s == MIG {
		return n.mask[g] == 0
	}
	return n.used[g] == 0
}

func (n *Node) freeAll(s Scenario) int {
	t := 0
	for g := range n.used {
		t += n.gpuFree(s, g)
	}
	return t
}

func (n *Node) idleCount(s Scenario) int {
	c := 0
	for g := range n.used {
		if n.gpuIdle(s, g) {
			c++
		}
	}
	return c
}

func (n *Node) touchedCount(s Scenario) int { return len(n.used) - n.idleCount(s) }

func modelOK(n *Node, spec []string) bool {
	if len(spec) == 0 {
		return true
	}
	for _, m := range spec {
		if m == n.spec.Model {
			return true
		}
	}
	return false
}

// canServe reports whether GPU g can host a share demand.
func (n *Node) canServe(s Scenario, g int, d *Demand) bool {
	if s == MIG {
		p := profiles[d.Prof]
		for _, st := range p.starts {
			if n.mask[g]&sliceMask(st, p.size) == 0 {
				return true
			}
		}
		return false
	}
	return 1000-n.used[g] >= d.Milli
}

// gpuFits is the device-side feasibility test (what the allocator decides).
func (n *Node) gpuFits(s Scenario, d *Demand) bool {
	switch d.Kind {
	case 0:
		return true
	case 2:
		return n.idleCount(s) >= d.K
	}
	for g := range n.used {
		if n.canServe(s, g, d) {
			return true
		}
	}
	return false
}

// fits is the full Filter: node resources, GPU model constraint, devices.
func (n *Node) fits(s Scenario, d *Demand) bool {
	return d.CPU <= n.freeCPU() && d.Mem <= n.freeMem() && modelOK(n, d.Spec) && n.gpuFits(s, d)
}

// Choice is a concrete device selection on one node.
type Choice struct {
	gpus  []int // GPUs used (share: exactly one)
	start int   // MIG placement start (share only)
}

func (n *Node) apply(s Scenario, d *Demand, c Choice, sign int) {
	n.cpuUsed += int64(sign) * d.CPU
	n.memUsed += int64(sign) * d.Mem
	n.fValid = false
	if d.Kind == 0 {
		n.cpuClaimless += int64(sign) * d.CPU
	}
	switch d.Kind {
	case 2:
		for _, g := range c.gpus {
			if s == MIG {
				if sign > 0 {
					n.mask[g] = 0xff
				} else {
					n.mask[g] = 0
				}
			} else {
				n.used[g] += sign * 1000
			}
		}
	case 1:
		g := c.gpus[0]
		if s == MIG {
			m := sliceMask(c.start, profiles[d.Prof].size)
			if sign > 0 {
				n.mask[g] |= m
			} else {
				n.mask[g] &^= m
			}
		} else {
			n.used[g] += sign * d.Milli
		}
	}
}

// firstFit predicts what the upstream allocator picks when devices are listed
// in GPU index order and, within a GPU, in the given placement order.
func (n *Node) firstFit(s Scenario, d *Demand, pref bool) (Choice, bool) {
	switch d.Kind {
	case 0:
		return Choice{}, true
	case 2:
		var gs []int
		for g := range n.used {
			if n.gpuIdle(s, g) {
				gs = append(gs, g)
				if len(gs) == d.K {
					return Choice{gpus: gs}, true
				}
			}
		}
		return Choice{}, false
	}
	for g := range n.used {
		if s == MIG {
			p := profiles[d.Prof]
			order := p.starts
			if pref {
				order = p.pref
			}
			for _, st := range order {
				if n.mask[g]&sliceMask(st, p.size) == 0 {
					return Choice{gpus: []int{g}, start: st}, true
				}
			}
		} else if 1000-n.used[g] >= d.Milli {
			return Choice{gpus: []int{g}}, true
		}
	}
	return Choice{}, false
}

// options enumerates distinct device choices for a share demand on this node
// (GPUs in identical state are deduplicated; the lowest index represents them).
func (n *Node) options(s Scenario, d *Demand, pref bool) []Choice {
	if d.Kind != 1 {
		c, ok := n.firstFit(s, d, pref)
		if !ok {
			return nil
		}
		return []Choice{c}
	}
	var out []Choice
	seen := map[int]bool{}
	for g := range n.used {
		key := n.used[g]
		if s == MIG {
			key = int(n.mask[g])
		}
		if seen[key] {
			continue
		}
		seen[key] = true
		if s == MIG {
			p := profiles[d.Prof]
			for _, st := range p.starts {
				if n.mask[g]&sliceMask(st, p.size) == 0 {
					out = append(out, Choice{gpus: []int{g}, start: st})
				}
			}
		} else if 1000-n.used[g] >= d.Milli {
			out = append(out, Choice{gpus: []int{g}})
		}
	}
	return out
}
