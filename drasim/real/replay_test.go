package drareplay

import (
	"fmt"
	"math"
	"math/rand/v2"
	"os"
	"strconv"
	"testing"
	"time"

	v1 "k8s.io/api/core/v1"
	resourceapi "k8s.io/api/resource/v1"
	"k8s.io/apimachinery/pkg/api/resource"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/watch"
	"k8s.io/apiserver/pkg/storage/etcd3/testserver"
	restclient "k8s.io/client-go/rest"
	cbtestutil "k8s.io/component-base/metrics/testutil"
	apiservertesting "k8s.io/kubernetes/cmd/kube-apiserver/app/testing"
	"k8s.io/kubernetes/pkg/scheduler/apis/config"
	kubeschedulerscheme "k8s.io/kubernetes/pkg/scheduler/apis/config/scheme"
	frameworkruntime "k8s.io/kubernetes/pkg/scheduler/framework/runtime"
	schedmetrics "k8s.io/kubernetes/pkg/scheduler/metrics"
	"k8s.io/kubernetes/test/integration/framework"
	"k8s.io/kubernetes/test/integration/util"
	"k8s.io/kubernetes/test/utils/client-go/ktesting"
	"k8s.io/utils/ptr"
)

func env(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func schedulerConfig(pol string, w, pct int) (*config.KubeSchedulerConfiguration, error) {
	y := "apiVersion: kubescheduler.config.k8s.io/v1\nkind: KubeSchedulerConfiguration\n"
	if pct > 0 { // DRA_PCT unset (0) keeps kube-scheduler's adaptive default
		y += fmt.Sprintf("percentageOfNodesToScore: %d\n", pct)
	}
	if pol != "default" {
		y += fmt.Sprintf("profiles:\n- schedulerName: default-scheduler\n  plugins:\n    preScore:\n      enabled:\n      - name: %s\n    score:\n      enabled:\n      - name: %s\n        weight: %d\n", devUtilName, devUtilName, w)
	}
	obj, _, err := kubeschedulerscheme.Codecs.UniversalDecoder().Decode([]byte(y), nil, nil)
	if err != nil {
		return nil, err
	}
	return obj.(*config.KubeSchedulerConfiguration), nil
}

type outcome struct {
	name, node string
	unsched    bool
}

func podOutcome(pod *v1.Pod) (outcome, bool) {
	if pod.Spec.NodeName != "" {
		return outcome{name: pod.Name, node: pod.Spec.NodeName}, true
	}
	for _, c := range pod.Status.Conditions {
		if c.Type == v1.PodScheduled && c.Status == v1.ConditionFalse && c.Reason == v1.PodReasonUnschedulable {
			return outcome{name: pod.Name, unsched: true}, true
		}
	}
	return outcome{}, false
}

// TestReplay replays the inflation workload of drasim through a real
// kube-apiserver and kube-scheduler (in-process, embedded etcd). Pods arrive
// one at a time; a pod the scheduler marks unschedulable is deleted and
// counted as lost, as in the simulator. Parameters come from DRA_* variables.
func TestReplay(t *testing.T) {
	scenName := env("DRA_SCEN", "shared")
	s, ok := map[string]Scenario{"whole": Whole, "shared": Shared}[scenName]
	if !ok {
		t.Fatalf("DRA_SCEN must be whole or shared")
	}
	pol := env("DRA_POLICY", "default") // default | blend | blendall
	w, _ := strconv.Atoi(env("DRA_W", "2"))
	seed, _ := strconv.ParseUint(env("DRA_SEED", "1"), 10, 64)
	stop, _ := strconv.ParseFloat(env("DRA_STOP", "1.0"), 64)
	gpuOnly := env("DRA_GPUONLY", "") != ""
	maxNodes, _ := strconv.Atoi(env("DRA_MAXNODES", "0"))
	root := env("DRA_ROOT", ".")
	podsName := env("DRA_PODS", "default")
	pct, _ := strconv.Atoi(env("DRA_PCT", "0"))
	blendW = int64(w) // drasim's score (nodeScore) for the R5b choice check

	specs, err := loadNodes(root + "/trace/openb_node_list_gpu_node.csv")
	must(err)
	if maxNodes > 0 && maxNodes < len(specs) {
		specs = specs[:maxNodes]
	}
	tasks, err := loadTasks(root + "/trace/openb_pod_list_" + podsName + ".csv")
	must(err)
	if gpuOnly {
		kept := tasks[:0]
		for _, tk := range tasks {
			if tk.NumGPU > 0 {
				kept = append(kept, tk)
			}
		}
		tasks = kept
	}

	tCtx := ktesting.Init(t)
	ecfg := testserver.NewTestConfig(t)
	testserver.RunEtcd(t, ecfg)
	t.Setenv("KUBE_INTEGRATION_ETCD_URL", ecfg.AdvertiseClientUrls[0].String())

	serverOpts := apiservertesting.NewDefaultTestServerOptions()
	serverOpts.RequestTimeout = 10 * time.Minute
	server, err := apiservertesting.StartTestServer(tCtx, serverOpts,
		[]string{"--disable-admission-plugins=ServiceAccount,TaintNodesByCondition,Priority"}, framework.SharedEtcd())
	if err != nil {
		t.Fatalf("start apiserver: %v", err)
	}
	tCtx.Cleanup(server.TearDownFn)
	tCtx = tCtx.WithCancel()
	tCtx.Cleanup(func() { tCtx.Cancel("test is done") })
	rcfg := restclient.CopyConfig(server.ClientConfig)
	rcfg.QPS, rcfg.Burst = 5000, 5000
	tCtx = tCtx.WithRESTConfig(rcfg)

	schedCfg, err := schedulerConfig(pol, w, pct)
	must(err)
	registry := frameworkruntime.Registry{devUtilName: newDevUtil(pol == "blendall")}
	util.StartSchedulerWithDone(tCtx, schedCfg, registry)

	client := tCtx.Client()
	const ns = "default"
	_, err = client.ResourceV1().DeviceClasses().Create(tCtx, &resourceapi.DeviceClass{ObjectMeta: metav1.ObjectMeta{Name: className}}, metav1.CreateOptions{})
	must(err)

	var nodes []*Node
	byName := map[string]*Node{}
	var capM int64
	for i, sp := range specs {
		n := &Node{idx: i, spec: sp, used: make([]int, sp.GPU), mask: make([]uint8, sp.GPU)}
		nodes = append(nodes, n)
		byName[sp.Name] = n
		capM += int64(sp.GPU) * 1000
	}
	b := newBridge(s, nodes)
	t0 := time.Now()
	slicePools, sliceDevices := map[string]bool{}, int64(0)
	for i, n := range nodes {
		rl := v1.ResourceList{
			v1.ResourceCPU:    *resource.NewMilliQuantity(n.spec.CPU, resource.DecimalSI),
			v1.ResourceMemory: *resource.NewQuantity(n.spec.Mem<<20, resource.BinarySI),
			v1.ResourcePods:   *resource.NewQuantity(5000, resource.DecimalSI),
		}
		node := &v1.Node{
			ObjectMeta: metav1.ObjectMeta{Name: n.spec.Name, Labels: map[string]string{v1.LabelHostname: n.spec.Name}},
			Status: v1.NodeStatus{Capacity: rl, Allocatable: rl, Phase: v1.NodeRunning,
				Conditions: []v1.NodeCondition{{Type: v1.NodeReady, Status: v1.ConditionTrue}}},
		}
		_, err := client.CoreV1().Nodes().Create(tCtx, node, metav1.CreateOptions{})
		must(err)
		for _, sl := range b.nodes[i].natural {
			_, err := client.ResourceV1().ResourceSlices().Create(tCtx, sl, metav1.CreateOptions{})
			must(err)
			slicePools[sl.Spec.Pool.Name] = true
			sliceDevices += int64(len(sl.Spec.Devices))
		}
	}
	setupS := time.Since(t0).Seconds()
	time.Sleep(3 * time.Second) // let the scheduler's informers catch up

	results := make(chan outcome, 64)
	go func() {
		for tCtx.Err() == nil {
			wch, err := client.CoreV1().Pods(ns).Watch(tCtx, metav1.ListOptions{})
			if err != nil {
				time.Sleep(100 * time.Millisecond)
				continue
			}
			for ev := range wch.ResultChan() {
				pod, ok := ev.Object.(*v1.Pod)
				if !ok || ev.Type == watch.Deleted {
					continue
				}
				if o, done := podOutcome(pod); done {
					results <- o
				}
			}
		}
	}()

	var cf *os.File
	if p := env("DRA_CURVE", ""); p != "" {
		cf, err = os.Create(p)
		must(err)
		defer cf.Close()
		fmt.Fprintln(cf, "arrived_pct,alloc_pct,lost_multi_pct,lost_single_pct,lost_share_pct")
	}
	rng := rand.New(rand.NewPCG(seed, 0x9e3779b97f4a7c15))
	var nTasks, placed, failed, mirrorInfeasible, mirrorFeasibleButUnsched int
	var scoreChecked, scoreMismatch int // R5b: bound node below drasim's best score over the mirror's feasible nodes
	var arrived, alloc, failedM int64
	var lost [3]int64
	next := 1.0
	zero := int64(0)
	t1 := time.Now()
	for float64(arrived) < stop*float64(capM) {
		tk := &tasks[rng.IntN(len(tasks))]
		d := demandFor(s, tk)
		if len(d.Spec) > 0 {
			t.Fatalf("GPU-model constraints are not supported in the real-scheduler replay")
		}
		nTasks++
		arrived += int64(d.Orig)
		name := fmt.Sprintf("p%d", nTasks)
		rr := v1.ResourceRequirements{Requests: v1.ResourceList{
			v1.ResourceCPU:    *resource.NewMilliQuantity(d.CPU, resource.DecimalSI),
			v1.ResourceMemory: *resource.NewQuantity(d.Mem<<20, resource.BinarySI)}}
		pod := &v1.Pod{ObjectMeta: metav1.ObjectMeta{Name: name, Namespace: ns},
			Spec: v1.PodSpec{Containers: []v1.Container{{Name: "c", Image: "registry.k8s.io/pause:3.10", Resources: rr}}}}
		if d.Kind != 0 {
			claim := b.claimFor(&d)
			claim.Name, claim.Namespace, claim.UID = name, ns, ""
			_, err := client.ResourceV1().ResourceClaims(ns).Create(tCtx, claim, metav1.CreateOptions{})
			must(err)
			pod.Spec.ResourceClaims = []v1.PodResourceClaim{{Name: "gpu", ResourceClaimName: ptr.To(name)}}
			pod.Spec.Containers[0].Resources.Claims = []v1.ResourceClaim{{Name: "gpu"}}
		}
		_, err := client.CoreV1().Pods(ns).Create(tCtx, pod, metav1.CreateOptions{})
		must(err)
		var out outcome
	wait:
		for {
			select {
			case o := <-results:
				if o.name == name {
					out = o
					break wait
				}
			case <-time.After(5 * time.Second):
				p, err := client.CoreV1().Pods(ns).Get(tCtx, name, metav1.GetOptions{})
				must(err)
				if o, done := podOutcome(p); done {
					out = o
					break wait
				}
			}
		}
		if out.unsched {
			failed++
			failedM += int64(d.Orig)
			lost[classOf(tk)] += int64(d.Orig)
			for _, n := range nodes {
				if n.fits(s, &d) {
					mirrorFeasibleButUnsched++
					break
				}
			}
			must(client.CoreV1().Pods(ns).Delete(tCtx, name, metav1.DeleteOptions{GracePeriodSeconds: &zero}))
			if d.Kind != 0 {
				must(client.ResourceV1().ResourceClaims(ns).Delete(tCtx, name, metav1.DeleteOptions{}))
			}
		} else {
			n := byName[out.node]
			var c Choice
			if d.Kind != 0 {
				cl, err := client.ResourceV1().ResourceClaims(ns).Get(tCtx, name, metav1.GetOptions{})
				must(err)
				if cl.Status.Allocation == nil {
					t.Fatalf("pod %s bound but claim not allocated", name)
				}
				c = toChoice(cl.Status.Allocation.Devices.Results)
			}
			if !n.fits(s, &d) {
				mirrorInfeasible++
			}
			best := int64(math.MinInt64)
			for _, m := range nodes {
				if m.fits(s, &d) {
					if sc := nodeScore(s, m, &d, pol); sc > best {
						best = sc
					}
				}
			}
			scoreChecked++
			if nodeScore(s, n, &d, pol) < best {
				scoreMismatch++
			}
			n.apply(s, &d, c, +1)
			placed++
			alloc += int64(d.Orig)
		}
		for cf != nil && 100*float64(arrived)/float64(capM) >= next {
			k := 100 / float64(capM)
			fmt.Fprintf(cf, "%.0f,%.4f,%.4f,%.4f,%.4f\n", next, k*float64(alloc), k*float64(lost[0]), k*float64(lost[1]), k*float64(lost[2]))
			next++
		}
	}
	runS := time.Since(t1).Seconds()
	idleG, idleN := 0, 0
	var cpuU, cpuC int64
	for _, n := range nodes {
		ic := n.idleCount(s)
		idleG += ic
		if ic == len(n.used) {
			idleN++
		}
		cpuU += n.cpuUsed
		cpuC += n.spec.CPU
	}
	line := fmt.Sprintf("real,%s,%s,%s,%d,%d,%t,%d,%d,%d,%d,%d,%d,%d,%.4f,%d,%d,%.2f,%d,%d,%.1f,%.1f,%.2f",
		scenName, podsName, pol, w, seed, gpuOnly, len(nodes), nTasks, placed, failed, arrived, alloc, capM,
		100*(1-float64(alloc)/float64(capM)), idleG, idleN, 100*float64(cpuU)/float64(cpuC),
		mirrorInfeasible, mirrorFeasibleButUnsched, setupS, runS, 1000*runS/float64(nTasks))
	cacheStats.Lock()
	cp, cd := int64(-1), int64(-1) // -1: the plugin never filled its cache (default policy)
	if cacheStats.filled {
		cp, cd = cacheStats.pools, cacheStats.devices
	}
	cacheStats.Unlock()
	line += fmt.Sprintf(",%d,%d,%d,%d,%d", pct, len(slicePools), sliceDevices, cp, cd)
	batch := func(r string) int64 { // OpportunisticBatching attempts of the default profile
		v, err := cbtestutil.GetCounterMetricValue(schedmetrics.BatchAttemptStats.WithLabelValues("default-scheduler", r))
		if err != nil {
			return -1
		}
		return int64(v)
	}
	line += fmt.Sprintf(",%d,%d,%d,%d,%d", scoreChecked, scoreMismatch,
		batch(schedmetrics.BatchAttemptHintUsed), batch(schedmetrics.BatchAttemptHintNotUsed), batch(schedmetrics.BatchAttemptNoHint))
	hdr := "mode,scenario,pods,node,w,seed,gpuonly,nodes,tasks,placed,failed,arrived_milli,alloc_milli,cap_milli,unalloc_pct,idle_gpus,gpu_idle_nodes,gpunode_cpu_alloc_pct,mirror_infeasible,mirror_feasible_but_unsched,setup_s,run_s,ms_per_pod,pct_to_score,slice_pools,slice_devices,cache_pools,cache_devices,score_checked,score_mismatch,batch_hint_used,batch_hint_not_used,batch_no_hint"
	fmt.Println(hdr)
	fmt.Println(line)
	if p := env("DRA_OUT", ""); p != "" {
		must(os.WriteFile(p, []byte(hdr+"\n"+line+"\n"), 0o644))
	}
}

// TestSchedulerConfigPct checks that DRA_PCT reaches kube-scheduler's configuration
// (an unknown field would be dropped silently by the decoder).
func TestSchedulerConfigPct(t *testing.T) {
	for _, c := range []struct {
		pol  string
		pct  int
		want int32
	}{{"blend", 100, 100}, {"default", 100, 100}, {"blend", 0, 0}, {"default", 0, 0}} {
		cfg, err := schedulerConfig(c.pol, 2, c.pct)
		if err != nil {
			t.Fatal(err)
		}
		got := int32(0) // nil and 0 both mean kube-scheduler's adaptive default
		if cfg.PercentageOfNodesToScore != nil {
			got = *cfg.PercentageOfNodesToScore
		}
		if got != c.want {
			t.Fatalf("pol %s pct %d: PercentageOfNodesToScore = %d, want %d", c.pol, c.pct, got, c.want)
		}
		if c.pol == "blend" && len(cfg.Profiles) != 1 {
			t.Fatalf("blend: %d profiles", len(cfg.Profiles))
		}
	}
}
