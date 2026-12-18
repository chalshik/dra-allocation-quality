// v1.38 variant of drasim/src/bridge.go (overlay, see drasim/build.sh OVERLAY). Differences: draapi
// slices, CounterRequirement, shared-device IDs without share IDs (counted per device).
package main

import (
	"context"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"

	v1 "k8s.io/api/core/v1"
	resourceapi "k8s.io/api/resource/v1"
	"k8s.io/apimachinery/pkg/api/resource"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/types"
	"k8s.io/apimachinery/pkg/util/sets"
	draapi "k8s.io/dynamic-resource-allocation/api"
	"k8s.io/dynamic-resource-allocation/cel"
	"k8s.io/dynamic-resource-allocation/structured"
	"k8s.io/utils/ptr"
)

const (
	driverName = "gpu.drasim.example"
	className  = "gpu"
)

type classLister struct{ c *resourceapi.DeviceClass }

func (l classLister) List() ([]*resourceapi.DeviceClass, error) {
	return []*resourceapi.DeviceClass{l.c}, nil
}
func (l classLister) Get(name string) (*resourceapi.DeviceClass, error) {
	if name == l.c.Name {
		return l.c, nil
	}
	return nil, fmt.Errorf("device class %q not found", name)
}

type bnode struct {
	k8s     *v1.Node
	state   structured.AllocatedState
	natural []*resourceapi.ResourceSlice
	pref    []*resourceapi.ResourceSlice
	// v1.38: converted copies of natural/pref (NewAllocator takes the internal slice type), and the
	// number of live shares per shared device (AllocatedSharedDeviceIDs holds device IDs, not share IDs).
	naturalA, prefA []*draapi.ResourceSlice
	shares          map[structured.DeviceID]int
}

// toAPI converts slices with upstream's own conversion (k8s.io/dynamic-resource-allocation/api).
func toAPI(in []*resourceapi.ResourceSlice) []*draapi.ResourceSlice {
	out := make([]*draapi.ResourceSlice, len(in))
	for i, s := range in {
		out[i] = new(draapi.ResourceSlice)
		if err := draapi.Convert_v1_ResourceSlice_To_api_ResourceSlice(s, out[i], nil); err != nil {
			panic(err)
		}
	}
	return out
}

// Bridge drives the unmodified upstream allocator
// (k8s.io/dynamic-resource-allocation/structured). Every placement in the
// simulation is computed by it; policies other than first fit only change the
// order in which a node's devices are presented to it.
type Bridge struct {
	s        Scenario
	ctx      context.Context
	features structured.Features
	classes  classLister
	celCache *cel.Cache
	nodes    []*bnode
	seq      int
	Calls    int64
	Nanos    int64
}

func newBridge(s Scenario, nodes []*Node) *Bridge {
	b := &Bridge{s: s, ctx: context.Background()}
	b.features = structured.Features{PartitionableDevices: s == MIG, ConsumableCapacity: s == Shared}
	b.celCache = cel.NewCache(16, cel.Features{EnableConsumableCapacity: s == Shared})
	b.applyFeatureMode()
	b.classes = classLister{&resourceapi.DeviceClass{ObjectMeta: metav1.ObjectMeta{Name: className}}}
	for _, n := range nodes {
		bn := &bnode{k8s: &v1.Node{ObjectMeta: metav1.ObjectMeta{Name: n.spec.Name}}}
		bn.state = structured.AllocatedState{
			AllocatedDevices:         sets.New[structured.DeviceID](),
			AllocatedSharedDeviceIDs: sets.New[structured.DeviceID](),
			AggregatedCapacity:       structured.NewConsumedCapacityCollection(),
		}
		order := make([]int, len(n.used))
		for i := range order {
			order[i] = i
		}
		bn.shares = map[structured.DeviceID]int{}
		bn.natural = b.buildSlices(n, order, -1, nil, false)
		bn.naturalA = toAPI(bn.natural)
		if s == MIG {
			bn.pref = b.buildSlices(n, order, -1, nil, true)
			bn.prefA = toAPI(bn.pref)
		}
		b.nodes = append(b.nodes, bn)
	}
	return b
}

func attr(v string) resourceapi.DeviceAttribute {
	return resourceapi.DeviceAttribute{StringValue: ptr.To(v)}
}

func consumes(start, size int) map[string]resourceapi.CounterRequirement {
	m := map[string]resourceapi.CounterRequirement{}
	for i := start; i < start+size; i++ {
		m[fmt.Sprintf("memory-slice-%d", i)] = resourceapi.CounterRequirement{Value: ptr.To(resource.MustParse("1"))}
	}
	return m
}

func counters(start, size int) map[string]resourceapi.Counter {
	m := map[string]resourceapi.Counter{}
	for i := start; i < start+size; i++ {
		m[fmt.Sprintf("memory-slice-%d", i)] = resourceapi.Counter{Value: resource.MustParse("1")}
	}
	return m
}

// gpuDevices lists the devices of one physical GPU in publication order. For
// MIG the layout follows NVIDIA's DRA driver: the full GPU, then one device per
// (profile, placement), each consuming per-memory-slice counters of the GPU's
// counter set. prof/startOrder override the placement order of one profile.
func (b *Bridge) gpuDevices(n *Node, g int, prof int, startOrder []int, pref bool) []resourceapi.Device {
	base := resourceapi.Device{
		Name:       fmt.Sprintf("gpu-%d", g),
		Attributes: map[resourceapi.QualifiedName]resourceapi.DeviceAttribute{"model": attr(n.spec.Model), "profile": attr("full")},
	}
	switch b.s {
	case Whole:
		return []resourceapi.Device{base}
	case Shared:
		base.AllowMultipleAllocations = ptr.To(true)
		base.Capacity = map[resourceapi.QualifiedName]resourceapi.DeviceCapacity{"share": {Value: resource.MustParse("1000")}}
		return []resourceapi.Device{base}
	}
	cs := fmt.Sprintf("gpu-%d-cs", g)
	base.ConsumesCounters = []resourceapi.DeviceCounterConsumption{{CounterSet: cs, Counters: consumes(0, 8)}}
	devs := []resourceapi.Device{base}
	for pi, p := range profiles {
		order := p.starts
		if pref {
			order = p.pref
		}
		if pi == prof && startOrder != nil {
			order = startOrder
		}
		for _, st := range order {
			devs = append(devs, resourceapi.Device{
				Name:             fmt.Sprintf("gpu-%d-mig-%s-%d", g, p.name, st),
				Attributes:       map[resourceapi.QualifiedName]resourceapi.DeviceAttribute{"model": attr(n.spec.Model), "profile": attr(p.name)},
				ConsumesCounters: []resourceapi.DeviceCounterConsumption{{CounterSet: cs, Counters: consumes(st, p.size)}},
			})
		}
	}
	return devs
}

// buildSlices publishes a node's GPUs as one pool: one ResourceSlice per GPU
// (named so that slice-name order equals gpuOrder) plus, for MIG, one slice
// with all counter sets.
func (b *Bridge) buildSlices(n *Node, gpuOrder []int, prof int, startOrder []int, pref bool) []*resourceapi.ResourceSlice {
	if len(gpuOrder) == 0 {
		return nil // a node without GPUs publishes no slices
	}
	count := int64(len(gpuOrder))
	if b.s == MIG {
		count++
	}
	pool := resourceapi.ResourcePool{Name: n.spec.Name, Generation: 1, ResourceSliceCount: count}
	var out []*resourceapi.ResourceSlice
	if b.s == MIG {
		var sets []resourceapi.CounterSet
		for g := range n.used {
			sets = append(sets, resourceapi.CounterSet{Name: fmt.Sprintf("gpu-%d-cs", g), Counters: counters(0, 8)})
		}
		out = append(out, &resourceapi.ResourceSlice{
			ObjectMeta: metav1.ObjectMeta{Name: n.spec.Name + "-000-counters"},
			Spec:       resourceapi.ResourceSliceSpec{Driver: driverName, Pool: pool, NodeName: ptr.To(n.spec.Name), SharedCounters: sets},
		})
	}
	for pos, g := range gpuOrder {
		out = append(out, &resourceapi.ResourceSlice{
			ObjectMeta: metav1.ObjectMeta{Name: fmt.Sprintf("%s-g%03d", n.spec.Name, pos)},
			Spec: resourceapi.ResourceSliceSpec{Driver: driverName, Pool: pool, NodeName: ptr.To(n.spec.Name),
				Devices: b.gpuDevices(n, g, prof, startOrder, pref)},
		})
	}
	return out
}

func (b *Bridge) claimFor(d *Demand) *resourceapi.ResourceClaim {
	b.seq++
	req := &resourceapi.ExactDeviceRequest{DeviceClassName: className, AllocationMode: resourceapi.DeviceAllocationModeExactCount, Count: 1}
	want := "full"
	switch {
	case d.Kind == 2:
		req.Count = int64(d.K)
		if b.s == Shared {
			req.Capacity = &resourceapi.CapacityRequirements{Requests: map[resourceapi.QualifiedName]resource.Quantity{"share": *resource.NewQuantity(1000, resource.DecimalSI)}}
		}
	case b.s == Shared:
		req.Capacity = &resourceapi.CapacityRequirements{Requests: map[resourceapi.QualifiedName]resource.Quantity{"share": *resource.NewQuantity(int64(d.Milli), resource.DecimalSI)}}
	case b.s == MIG:
		want = profiles[d.Prof].name
	}
	if b.s == MIG {
		req.Selectors = []resourceapi.DeviceSelector{{CEL: &resourceapi.CELDeviceSelector{
			Expression: fmt.Sprintf(`device.attributes["%s"].profile == "%s"`, driverName, want)}}}
	}
	name := "claim-" + strconv.Itoa(b.seq)
	return &resourceapi.ResourceClaim{
		ObjectMeta: metav1.ObjectMeta{Name: name, Namespace: "default", UID: types.UID(name)},
		Spec:       resourceapi.ResourceClaimSpec{Devices: resourceapi.DeviceClaim{Requests: []resourceapi.DeviceRequest{{Name: "gpu", Exactly: req}}}},
	}
}

// run calls the upstream allocator for one node. ok=false means the allocator
// found no allocation on this node.
// run keeps the v1.37 signature for callers outside the bridge (main.go's validation): the node's
// natural slices map to their cached conversion; any other list is converted.
func (b *Bridge) run(n *Node, d *Demand, slices []*resourceapi.ResourceSlice) ([]resourceapi.DeviceRequestAllocationResult, bool, error) {
	bn := b.nodes[n.idx]
	if len(slices) > 0 && len(bn.natural) > 0 && slices[0] == bn.natural[0] {
		return b.runA(n, d, bn.naturalA)
	}
	return b.runA(n, d, toAPI(slices))
}

func (b *Bridge) runA(n *Node, d *Demand, slices []*draapi.ResourceSlice) ([]resourceapi.DeviceRequestAllocationResult, bool, error) {
	bn := b.nodes[n.idx]
	claim := b.claimFor(d)
	t0 := time.Now()
	a, err := structured.NewAllocator(b.ctx, b.features, bn.state, b.classes, slices, b.celCache)
	if err != nil {
		return nil, false, err
	}
	res, err := a.Allocate(b.ctx, bn.k8s, []*resourceapi.ResourceClaim{claim})
	b.Nanos += time.Since(t0).Nanoseconds()
	b.Calls++
	if err != nil {
		if errors.Is(err, structured.ErrFailedAllocationOnNode) {
			return nil, false, nil
		}
		return nil, false, err
	}
	if len(res) == 0 {
		return nil, false, nil
	}
	return res[0].Devices.Results, true, nil
}

func parseDevice(name string) (g int, prof string, start int) {
	p := strings.Split(name, "-")
	g, _ = strconv.Atoi(p[1])
	if len(p) >= 5 {
		prof = p[3]
		start, _ = strconv.Atoi(p[4])
	}
	return
}

func toChoice(res []resourceapi.DeviceRequestAllocationResult) Choice {
	var c Choice
	for _, r := range res {
		g, _, st := parseDevice(r.Device)
		c.gpus = append(c.gpus, g)
		c.start = st
	}
	return c
}

// commit records an allocation in the node's AllocatedState, as the scheduler
// plugin does after Reserve; sign=-1 releases it.
func (b *Bridge) commit(n *Node, res []resourceapi.DeviceRequestAllocationResult, sign int) {
	bn := b.nodes[n.idx]
	for _, r := range res {
		id := structured.MakeDeviceID(r.Driver, r.Pool, r.Device)
		if r.ShareID != nil {
			if sign > 0 {
				bn.shares[id]++
				bn.state.AllocatedSharedDeviceIDs.Insert(id)
				bn.state.AggregatedCapacity.Insert(structured.NewDeviceConsumedCapacity(id, r.ConsumedCapacity))
			} else {
				if bn.shares[id]--; bn.shares[id] <= 0 {
					delete(bn.shares, id)
					bn.state.AllocatedSharedDeviceIDs.Delete(id)
				}
				bn.state.AggregatedCapacity.Remove(structured.NewDeviceConsumedCapacity(id, r.ConsumedCapacity))
			}
			continue
		}
		if sign > 0 {
			bn.state.AllocatedDevices.Insert(id)
		} else {
			bn.state.AllocatedDevices.Delete(id)
		}
	}
}

// place allocates d on n so that the allocator's first fit lands on want. When
// want already is the first fit of a cached device order, that order is used;
// otherwise the node's devices are re-listed with want first.
func (b *Bridge) place(n *Node, d *Demand, want Choice, devPol string) ([]resourceapi.DeviceRequestAllocationResult, Choice, error) {
	bn := b.nodes[n.idx]
	slices := bn.naturalA
	if d.Kind == 1 && devPol != "ff" {
		ff, _ := n.firstFit(b.s, d, false)
		pf, _ := n.firstFit(b.s, d, true)
		switch {
		case ff.gpus[0] == want.gpus[0] && ff.start == want.start:
		case b.s == MIG && pf.gpus[0] == want.gpus[0] && pf.start == want.start:
			slices = bn.prefA
		default:
			order := []int{want.gpus[0]}
			for g := range n.used {
				if g != want.gpus[0] {
					order = append(order, g)
				}
			}
			var starts []int
			prof := -1
			if b.s == MIG {
				prof = d.Prof
				starts = []int{want.start}
				for _, st := range profiles[prof].pref {
					if st != want.start {
						starts = append(starts, st)
					}
				}
			}
			slices = toAPI(b.buildSlices(n, order, prof, starts, true))
		}
	}
	res, ok, err := b.runA(n, d, slices)
	if err != nil {
		return nil, Choice{}, err
	}
	if !ok {
		return nil, Choice{}, fmt.Errorf("allocator rejected a node the mirror considers feasible: %s", n.spec.Name)
	}
	return res, toChoice(res), nil
}

// newAllocatorForReport builds the allocator for node 0 as run does (for -variant only).
func (b *Bridge) newAllocatorForReport() any {
	a, err := structured.NewAllocator(b.ctx, b.features, b.nodes[0].state, b.classes, b.nodes[0].naturalA, b.celCache)
	if err != nil {
		panic(err)
	}
	return a
}
