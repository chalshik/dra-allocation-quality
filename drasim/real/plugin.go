package drareplay

import (
	"context"
	"sync"

	v1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/runtime"
	fwk "k8s.io/kube-scheduler/framework"
	frameworkruntime "k8s.io/kubernetes/pkg/scheduler/framework/runtime"
)

// devUtil is an out-of-tree Score plugin: MostAllocated over the count of a
// node's DRA devices that hold any allocation. With avoid set, a pod without a
// claim is scored by the share of the node's devices already in use (100 on a
// node without devices), which steers it away from free devices.
type devUtil struct {
	h     fwk.Handle
	avoid bool
	mu    sync.Mutex
	total map[string]int64 // pool (= node) name -> number of devices
}

// cacheStats records what the plugin's device-total cache held when it was filled
// (R5b diagnostic: a cache filled before the informer synced would bias blend runs).
var cacheStats struct {
	sync.Mutex
	filled         bool
	pools, devices int64
}

const devUtilName = "DeviceUtilization"
const devUtilKey fwk.StateKey = "PreScore" + devUtilName

type devUtilState struct {
	touched  map[string]int64
	req      int64
	hasClaim bool
}

func (s *devUtilState) Clone() fwk.StateData { return s }

func newDevUtil(avoid bool) frameworkruntime.PluginFactory {
	return func(_ context.Context, _ runtime.Object, h fwk.Handle) (fwk.Plugin, error) {
		return &devUtil{h: h, avoid: avoid}, nil
	}
}

func (p *devUtil) Name() string { return devUtilName }

func (p *devUtil) PreScore(ctx context.Context, cs fwk.CycleState, pod *v1.Pod, nodes []fwk.NodeInfo) *fwk.Status {
	st := &devUtilState{touched: map[string]int64{}}
	dra := p.h.SharedDRAManager()
	for _, pc := range pod.Spec.ResourceClaims {
		if pc.ResourceClaimName == nil {
			continue
		}
		c, err := dra.ResourceClaims().Get(pod.Namespace, *pc.ResourceClaimName)
		if err != nil {
			return fwk.AsStatus(err)
		}
		st.hasClaim = true
		for _, r := range c.Spec.Devices.Requests {
			if r.Exactly != nil {
				st.req += r.Exactly.Count
			}
		}
	}
	if !st.hasClaim && !p.avoid {
		return fwk.NewStatus(fwk.Skip)
	}
	claims, err := dra.ResourceClaims().List()
	if err != nil {
		return fwk.AsStatus(err)
	}
	seen := map[[2]string]struct{}{}
	for _, c := range claims {
		if c.Status.Allocation == nil {
			continue
		}
		for _, r := range c.Status.Allocation.Devices.Results {
			k := [2]string{r.Pool, r.Device}
			if _, ok := seen[k]; !ok {
				seen[k] = struct{}{}
				st.touched[r.Pool]++
			}
		}
	}
	p.mu.Lock()
	if p.total == nil { // the replayed cluster is static
		slices, err := dra.ResourceSlices().ListWithDeviceTaintRules()
		if err != nil {
			p.mu.Unlock()
			return fwk.AsStatus(err)
		}
		p.total = map[string]int64{}
		var nd int64
		for _, sl := range slices {
			p.total[sl.Spec.Pool.Name] += int64(len(sl.Spec.Devices))
			nd += int64(len(sl.Spec.Devices))
		}
		cacheStats.Lock()
		cacheStats.filled, cacheStats.pools, cacheStats.devices = true, int64(len(p.total)), nd
		cacheStats.Unlock()
	}
	p.mu.Unlock()
	cs.Write(devUtilKey, st)
	return nil
}

func (p *devUtil) Score(ctx context.Context, cs fwk.CycleState, pod *v1.Pod, ni fwk.NodeInfo) (int64, *fwk.Status) {
	d, err := cs.Read(devUtilKey)
	if err != nil {
		return 0, fwk.AsStatus(err)
	}
	st := d.(*devUtilState)
	name := ni.Node().Name
	total, touched := p.total[name], st.touched[name]
	if st.hasClaim {
		return mostAllocated(total, touched+st.req), nil
	}
	if total == 0 {
		return 100, nil
	}
	return mostAllocated(total, touched), nil
}

func (p *devUtil) ScoreExtensions() fwk.ScoreExtensions { return nil }
