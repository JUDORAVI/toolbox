"""Project definitions for the 12 SRE repos."""
import gen_common as g

SLO_FORGE = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "slo-forge"
const ProjectName = "SLO Forge"
const ProjectTagline = "Error budgets that page you before your users do"
const ProjectDescription = "Track service-level objectives, burn down error budget, and surface the services that need attention first."
const ResourceName = "SLO"

var Actions = []Action{
	{Key: "record_good", Label: "Good"},
	{Key: "record_bad", Label: "Bad"},
	{Key: "reset_window", Label: "Reset"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout-api", Owner: "payments", Fields: map[string]any{"target": 99.9, "windowDays": 30, "good": 43180, "total": 43200}},
		{Name: "search-api", Owner: "discovery", Fields: map[string]any{"target": 99.5, "windowDays": 30, "good": 42900, "total": 43200}},
		{Name: "ledger-worker", Owner: "payments", Fields: map[string]any{"target": 99.0, "windowDays": 30, "good": 42000, "total": 43200}},
	}
}

func Defaults(it *Item) {
	if Num(it, "target") == 0 {
		SetNum(it, "target", 99.9)
	}
	if Num(it, "windowDays") == 0 {
		SetNum(it, "windowDays", 30)
	}
	if Num(it, "total") == 0 {
		SetNum(it, "total", 10000)
	}
}

func Evaluate(it *Item) error {
	target := Num(it, "target")
	if target <= 0 || target >= 100 {
		return fmt.Errorf("target must be between 0 and 100")
	}
	total := Num(it, "total")
	if total <= 0 {
		total = 10000
		SetNum(it, "total", total)
	}
	good := Clamp(Num(it, "good"), 0, total)
	SetNum(it, "good", good)
	avail := good / total * 100
	budget := 100.0
	if target < 100 {
		budget = 100 - ((100 - avail) / (100 - target) * 100)
	}
	budget = Clamp(budget, 0, 100)
	SetNum(it, "availability", Round(avail, 3))
	SetNum(it, "errorBudgetRemaining", Round(budget, 2))
	it.Score = Round(budget, 2)
	switch {
	case budget <= 0:
		it.Status = "EXHAUSTED"
	case budget < 25:
		it.Status = "AT_RISK"
	default:
		it.Status = "HEALTHY"
	}
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "record_good":
		SetNum(it, "good", Num(it, "good")+1)
		SetNum(it, "total", Num(it, "total")+1)
		return "good event recorded", nil
	case "record_bad":
		SetNum(it, "total", Num(it, "total")+1)
		return "bad event recorded", nil
	case "reset_window":
		SetNum(it, "good", Num(it, "total"))
		return "error budget reset", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	if rand.Float64() < 0.75 {
		SetNum(it, "good", Num(it, "good")+1)
	}
	SetNum(it, "total", Num(it, "total")+1)
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	for _, it := range items {
		counts[it.Status]++
	}
	for k, v := range counts {
		out[k] = v
	}
	return out
}
'''

INCIDENT_COPILOT = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "incident-copilot"
const ProjectName = "Incident Copilot"
const ProjectTagline = "Turn noisy incident channels into clean timelines and postmortems"
const ProjectDescription = "Track incidents, append timeline events, and generate a deterministic postmortem draft when the dust settles."
const ResourceName = "Incident"

var Actions = []Action{
	{Key: "ack", Label: "Ack"},
	{Key: "note", Label: "Note"},
	{Key: "mitigate", Label: "Mitigate"},
	{Key: "resolve", Label: "Resolve"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout errors spike", Owner: "payments", Fields: map[string]any{"severity": "SEV1", "service": "checkout-api", "timeline": 4, "mttrMin": 0, "state": "OPEN"}},
		{Name: "search latency", Owner: "discovery", Fields: map[string]any{"severity": "SEV2", "service": "search-api", "timeline": 2, "mttrMin": 0, "state": "INVESTIGATING"}},
		{Name: "nightly batch delay", Owner: "data", Fields: map[string]any{"severity": "SEV3", "service": "ledger-worker", "timeline": 6, "mttrMin": 38, "state": "MITIGATED"}},
	}
}

func Defaults(it *Item) {
	if Str(it, "severity") == "" {
		SetStr(it, "severity", "SEV3")
	}
	if Str(it, "state") == "" {
		SetStr(it, "state", "OPEN")
	}
	if Num(it, "timeline") == 0 {
		SetNum(it, "timeline", 1)
	}
}

func Evaluate(it *Item) error {
	weight := 1.0
	switch Str(it, "severity") {
	case "SEV1":
		weight = 4
	case "SEV2":
		weight = 3
	case "SEV3":
		weight = 2
	}
	risk := Clamp(weight*20-Num(it, "timeline")*2, 0, 100)
	state := Str(it, "state")
	if state == "" {
		state = "OPEN"
		SetStr(it, "state", state)
	}
	it.Status = state
	it.Score = Round(risk, 1)
	SetNum(it, "riskScore", Round(risk, 1))
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "ack":
		SetStr(it, "state", "INVESTIGATING")
		SetNum(it, "timeline", Num(it, "timeline")+1)
		return "incident acknowledged", nil
	case "note":
		SetNum(it, "timeline", Num(it, "timeline")+1)
		return "timeline event appended", nil
	case "mitigate":
		SetStr(it, "state", "MITIGATED")
		if Num(it, "mttrMin") == 0 {
			SetNum(it, "mttrMin", 30)
		}
		return "mitigation recorded", nil
	case "resolve":
		SetStr(it, "state", "RESOLVED")
		if Num(it, "mttrMin") == 0 {
			SetNum(it, "mttrMin", 45)
		}
		return "incident resolved", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	SetNum(it, "timeline", Num(it, "timeline")+1)
	if rand.Float64() < 0.3 {
		SetStr(it, "state", "MITIGATED")
	}
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	mttr := 0.0
	for _, it := range items {
		counts[it.Status]++
		mttr += Num(&it, "mttrMin")
	}
	for k, v := range counts {
		out[k] = v
	}
	if len(items) > 0 {
		out["avgMttrMin"] = Round(mttr/float64(len(items)), 1)
	}
	return out
}
'''

CANARY_CONTROLLER = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "canary-controller"
const ProjectName = "Canary Controller"
const ProjectTagline = "Progressive delivery with an automatic rollback safety net"
const ProjectDescription = "Compare canary and baseline error rates, advance traffic in safe steps, and roll back before users feel it."
const ResourceName = "Rollout"

var Actions = []Action{
	{Key: "advance", Label: "Advance"},
	{Key: "promote", Label: "Promote"},
	{Key: "rollback", Label: "Rollback"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout-v42", Owner: "payments", Fields: map[string]any{"baseline": 0.8, "canary": 0.9, "trafficPct": 20, "step": 10, "phase": "ACTIVE"}},
		{Name: "search-v18", Owner: "discovery", Fields: map[string]any{"baseline": 1.2, "canary": 1.4, "trafficPct": 50, "step": 10, "phase": "ACTIVE"}},
		{Name: "ledger-v7", Owner: "payments", Fields: map[string]any{"baseline": 0.5, "canary": 0.6, "trafficPct": 100, "step": 10, "phase": "PROMOTED"}},
	}
}

func Defaults(it *Item) {
	if Num(it, "step") == 0 {
		SetNum(it, "step", 10)
	}
	if Str(it, "phase") == "" {
		SetStr(it, "phase", "ACTIVE")
	}
	if Num(it, "baseline") == 0 {
		SetNum(it, "baseline", 1)
	}
	if Num(it, "canary") == 0 {
		SetNum(it, "canary", 1)
	}
}

func Evaluate(it *Item) error {
	baseline := Num(it, "baseline")
	canary := Num(it, "canary")
	delta := canary - baseline
	SetNum(it, "deltaPct", Round(delta, 3))
	phase := Str(it, "phase")
	if phase == "" {
		phase = "ACTIVE"
		SetStr(it, "phase", phase)
	}
	switch phase {
	case "PROMOTED", "ROLLED_BACK":
		it.Status = phase
	default:
		switch {
		case delta > 5:
			it.Status = "ROLLBACK"
		case delta > 1:
			it.Status = "HOLD"
		default:
			it.Status = "PROMOTE"
		}
	}
	it.Score = Round(delta, 2)
	if it.Score < 0 {
		it.Score = 0
	}
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "advance":
		next := Clamp(Num(it, "trafficPct")+Num(it, "step"), 0, 100)
		SetNum(it, "trafficPct", next)
		if next >= 100 {
			SetStr(it, "phase", "PROMOTED")
		}
		return fmt.Sprintf("traffic advanced to %.0f%%", next), nil
	case "promote":
		SetNum(it, "trafficPct", 100)
		SetStr(it, "phase", "PROMOTED")
		return "rollout promoted", nil
	case "rollback":
		SetNum(it, "trafficPct", 0)
		SetStr(it, "phase", "ROLLED_BACK")
		return "rollout rolled back", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	delta := (rand.Float64() - 0.45) * 2.5
	SetNum(it, "canary", Clamp(Num(it, "baseline")+delta, 0, 100))
	if rand.Float64() < 0.15 {
		SetStr(it, "phase", "ACTIVE")
	}
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	for _, it := range items {
		counts[it.Status]++
	}
	for k, v := range counts {
		out[k] = v
	}
	return out
}
'''

CHAOS_LITE = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "chaos-lite"
const ProjectName = "Chaos Lite"
const ProjectTagline = "Small, safe chaos experiments for teams without a chaos platform"
const ProjectDescription = "Define pod-kill, latency and dependency experiments, estimate blast radius, and track execution state."
const ResourceName = "Experiment"

var Actions = []Action{
	{Key: "run", Label: "Run"},
	{Key: "complete", Label: "Complete"},
	{Key: "stop", Label: "Stop"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout pod kill", Owner: "payments", Fields: map[string]any{"target": "checkout-api", "experiment": "pod-kill", "durationSec": 60, "blastRadius": 2, "phase": "READY"}},
		{Name: "search latency", Owner: "discovery", Fields: map[string]any{"target": "search-api", "experiment": "latency", "durationSec": 120, "blastRadius": 3, "phase": "READY"}},
		{Name: "ledger dependency", Owner: "payments", Fields: map[string]any{"target": "ledger-worker", "experiment": "dependency", "durationSec": 90, "blastRadius": 1, "phase": "COMPLETED"}},
	}
}

func Defaults(it *Item) {
	if Str(it, "phase") == "" {
		SetStr(it, "phase", "READY")
	}
	if Str(it, "experiment") == "" {
		SetStr(it, "experiment", "pod-kill")
	}
	if Num(it, "durationSec") == 0 {
		SetNum(it, "durationSec", 60)
	}
	if Num(it, "blastRadius") == 0 {
		SetNum(it, "blastRadius", 1)
	}
}

func Evaluate(it *Item) error {
	risk := Clamp(Num(it, "blastRadius")*Num(it, "durationSec")/60, 0, 100)
	phase := Str(it, "phase")
	if phase == "" {
		phase = "READY"
		SetStr(it, "phase", phase)
	}
	it.Status = phase
	it.Score = Round(risk, 1)
	SetNum(it, "riskScore", Round(risk, 1))
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "run":
		SetStr(it, "phase", "RUNNING")
		return "experiment started", nil
	case "complete":
		SetStr(it, "phase", "COMPLETED")
		return "experiment completed", nil
	case "stop":
		SetStr(it, "phase", "STOPPED")
		return "experiment stopped", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	switch Str(it, "phase") {
	case "READY":
		SetStr(it, "phase", "RUNNING")
	case "RUNNING":
		SetStr(it, "phase", "COMPLETED")
	default:
		SetStr(it, "phase", "READY")
	}
	SetNum(it, "blastRadius", 1+rand.Float64()*3)
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	for _, it := range items {
		counts[it.Status]++
	}
	for k, v := range counts {
		out[k] = v
	}
	return out
}
'''

RUNBOOK_RUNNER = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "runbook-runner"
const ProjectName = "Runbook Runner"
const ProjectTagline = "Self-healing runbooks that execute the boring parts for you"
const ProjectDescription = "Define remediation steps, track execution progress, and mark services healed with an auditable event trail."
const ResourceName = "Runbook"

var Actions = []Action{
	{Key: "start", Label: "Start"},
	{Key: "advance", Label: "Advance"},
	{Key: "heal", Label: "Heal"},
	{Key: "fail", Label: "Fail"},
}

func Seed() []Item {
	return []Item{
		{Name: "restart-hot-pod", Owner: "platform", Fields: map[string]any{"trigger": "CrashLoopBackOff", "steps": 5, "completed": 0, "phase": "IDLE", "lastRunSec": 0}},
		{Name: "drain-bad-node", Owner: "platform", Fields: map[string]any{"trigger": "NodeNotReady", "steps": 4, "completed": 2, "phase": "RUNNING", "lastRunSec": 42}},
		{Name: "rotate-expired-cert", Owner: "security", Fields: map[string]any{"trigger": "cert.expiry<7d", "steps": 3, "completed": 3, "phase": "HEALED", "lastRunSec": 18}},
	}
}

func Defaults(it *Item) {
	if Num(it, "steps") == 0 {
		SetNum(it, "steps", 3)
	}
	if Str(it, "phase") == "" {
		SetStr(it, "phase", "IDLE")
	}
	if Str(it, "trigger") == "" {
		SetStr(it, "trigger", "manual")
	}
}

func Evaluate(it *Item) error {
	steps := Num(it, "steps")
	if steps <= 0 {
		steps = 1
		SetNum(it, "steps", steps)
	}
	completed := Clamp(Num(it, "completed"), 0, steps)
	SetNum(it, "completed", completed)
	progress := completed / steps * 100
	phase := Str(it, "phase")
	if phase == "" {
		phase = "IDLE"
		SetStr(it, "phase", phase)
	}
	it.Status = phase
	it.Score = Round(progress, 1)
	SetNum(it, "progressPct", Round(progress, 1))
	return nil
}

func Act(it *Item, action string) (string, error) {
	steps := Num(it, "steps")
	switch action {
	case "start":
		SetStr(it, "phase", "RUNNING")
		SetNum(it, "completed", 0)
		return "runbook started", nil
	case "advance":
		next := Clamp(Num(it, "completed")+1, 0, steps)
		SetNum(it, "completed", next)
		if next >= steps {
			SetStr(it, "phase", "HEALED")
		}
		return fmt.Sprintf("step %.0f/%.0f complete", next, steps), nil
	case "heal":
		SetNum(it, "completed", steps)
		SetStr(it, "phase", "HEALED")
		return "service marked healed", nil
	case "fail":
		SetStr(it, "phase", "FAILED")
		return "runbook failed", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	if Str(it, "phase") == "RUNNING" {
		SetNum(it, "completed", Num(it, "completed")+1)
		if Num(it, "completed") >= Num(it, "steps") {
			SetStr(it, "phase", "HEALED")
		}
	} else if rand.Float64() < 0.4 {
		SetStr(it, "phase", "RUNNING")
		SetNum(it, "completed", 0)
	}
	SetNum(it, "lastRunSec", float64(10+rand.Intn(120)))
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	for _, it := range items {
		counts[it.Status]++
	}
	for k, v := range counts {
		out[k] = v
	}
	return out
}
'''

CAPACITY_ORACLE = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "capacity-oracle"
const ProjectName = "Capacity Oracle"
const ProjectTagline = "Forecast the day your headroom disappears"
const ProjectDescription = "Combine current utilisation and growth to estimate days-to-limit, then scale before the pager fires."
const ResourceName = "Capacity"

var Actions = []Action{
	{Key: "forecast", Label: "Forecast"},
	{Key: "scale", Label: "Scale"},
	{Key: "reset", Label: "Reset"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout cpu", Owner: "payments", Fields: map[string]any{"current": 62, "growthPct": 3.2, "headroomPct": 38}},
		{Name: "search memory", Owner: "discovery", Fields: map[string]any{"current": 78, "growthPct": 5.1, "headroomPct": 22}},
		{Name: "ledger disk", Owner: "data", Fields: map[string]any{"current": 45, "growthPct": 1.4, "headroomPct": 55}},
	}
}

func Defaults(it *Item) {
	if Num(it, "current") == 0 {
		SetNum(it, "current", 50)
	}
	if Num(it, "growthPct") == 0 {
		SetNum(it, "growthPct", 2)
	}
	if Num(it, "headroomPct") == 0 {
		SetNum(it, "headroomPct", 50)
	}
}

func Evaluate(it *Item) error {
	current := Clamp(Num(it, "current"), 0, 100)
	growth := Num(it, "growthPct")
	headroom := Num(it, "headroomPct")
	if growth <= 0 {
		growth = 0.1
		SetNum(it, "growthPct", growth)
	}
	days := headroom / growth * 30
	SetNum(it, "daysToLimit", Round(days, 1))
	it.Score = Round(days, 1)
	switch {
	case days < 15:
		it.Status = "CRITICAL"
	case days < 45:
		it.Status = "WATCH"
	default:
		it.Status = "HEALTHY"
	}
	SetNum(it, "current", current)
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "forecast":
		return "forecast refreshed", nil
	case "scale":
		SetNum(it, "current", Clamp(Num(it, "current")*0.8, 0, 100))
		SetNum(it, "headroomPct", Clamp(Num(it, "headroomPct")+20, 0, 100))
		return "capacity scaled by 25%", nil
	case "reset":
		SetNum(it, "current", 50)
		SetNum(it, "headroomPct", 50)
		return "capacity reset", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	SetNum(it, "growthPct", Clamp(Num(it, "growthPct")+(rand.Float64()-0.5), 0.1, 20))
	SetNum(it, "current", Clamp(Num(it, "current")+rand.Float64()*3, 0, 100))
	SetNum(it, "headroomPct", Clamp(100-Num(it, "current"), 0, 100))
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	for _, it := range items {
		counts[it.Status]++
	}
	for k, v := range counts {
		out[k] = v
	}
	return out
}
'''

ONCALL_ROULETTE = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "oncall-roulette"
const ProjectName = "On-call Roulette"
const ProjectTagline = "Fair on-call rotations without the spreadsheet arguments"
const ProjectDescription = "Track shift load per engineer and rotate assignments so the pager burden stays balanced."
const ResourceName = "Engineer"

var Actions = []Action{
	{Key: "assign", Label: "Assign"},
	{Key: "rotate", Label: "Rotate"},
	{Key: "clear", Label: "Clear"},
}

func Seed() []Item {
	return []Item{
		{Name: "avery", Owner: "platform", Fields: map[string]any{"engineer": "avery", "shifts": 4, "load": 3}},
		{Name: "blake", Owner: "platform", Fields: map[string]any{"engineer": "blake", "shifts": 6, "load": 6}},
		{Name: "chen", Owner: "platform", Fields: map[string]any{"engineer": "chen", "shifts": 2, "load": 1}},
	}
}

func Defaults(it *Item) {
	if Str(it, "engineer") == "" {
		SetStr(it, "engineer", it.Name)
	}
}

func Evaluate(it *Item) error {
	load := Clamp(Num(it, "load"), 0, 100)
	fairness := Clamp(100-load*8, 0, 100)
	SetNum(it, "fairness", Round(fairness, 1))
	it.Score = Round(fairness, 1)
	if load > 6 {
		it.Status = "OVERLOADED"
	} else {
		it.Status = "BALANCED"
	}
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "assign":
		SetNum(it, "shifts", Num(it, "shifts")+1)
		SetNum(it, "load", Num(it, "load")+1)
		return "shift assigned", nil
	case "rotate":
		SetNum(it, "shifts", Num(it, "shifts")+1)
		SetNum(it, "load", Clamp(Num(it, "load")-2, 0, 100))
		return "rotation completed", nil
	case "clear":
		SetNum(it, "shifts", 0)
		SetNum(it, "load", 0)
		return "load cleared", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	SetNum(it, "load", Clamp(Num(it, "load")+(rand.Float64()-0.5)*2, 0, 100))
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	load := 0.0
	for _, it := range items {
		counts[it.Status]++
		load += Num(&it, "load")
	}
	for k, v := range counts {
		out[k] = v
	}
	if len(items) > 0 {
		out["avgLoad"] = Round(load/float64(len(items)), 1)
	}
	return out
}
'''

DRIFT_SENTINEL = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "drift-sentinel"
const ProjectName = "Drift Sentinel"
const ProjectTagline = "Catch infrastructure drift before it becomes an incident"
const ProjectDescription = "Compare desired and actual infrastructure state, quantify drift, and reconcile with one action."
const ResourceName = "Resource"

var Actions = []Action{
	{Key: "detect", Label: "Detect"},
	{Key: "reconcile", Label: "Reconcile"},
	{Key: "ignore", Label: "Ignore"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout-sg", Owner: "platform", Fields: map[string]any{"resource": "aws_security_group.checkout", "desired": 12, "actual": 12}},
		{Name: "search-asg", Owner: "discovery", Fields: map[string]any{"resource": "aws_autoscaling_group.search", "desired": 6, "actual": 8}},
		{Name: "ledger-bucket", Owner: "data", Fields: map[string]any{"resource": "aws_s3_bucket.ledger", "desired": 1, "actual": 2}},
	}
}

func Defaults(it *Item) {
	if Num(it, "desired") == 0 {
		SetNum(it, "desired", 1)
	}
	if Str(it, "resource") == "" {
		SetStr(it, "resource", it.Name)
	}
}

func Evaluate(it *Item) error {
	desired := Num(it, "desired")
	if desired <= 0 {
		desired = 1
		SetNum(it, "desired", desired)
	}
	actual := Num(it, "actual")
	drift := (actual - desired) / desired * 100
	if drift < 0 {
		drift = -drift
	}
	SetNum(it, "driftPct", Round(drift, 2))
	it.Score = Round(drift, 2)
	switch {
	case drift > 10:
		it.Status = "CRITICAL"
	case drift > 0.5:
		it.Status = "DRIFTED"
	default:
		it.Status = "IN_SYNC"
	}
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "detect":
		SetNum(it, "actual", Num(it, "actual")+(rand.Float64()-0.5)*2)
		return "drift detected", nil
	case "reconcile":
		SetNum(it, "actual", Num(it, "desired"))
		return "state reconciled", nil
	case "ignore":
		return "drift ignored for this cycle", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	SetNum(it, "actual", Num(it, "desired")*(1+(rand.Float64()-0.5)*0.2))
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	drift := 0.0
	for _, it := range items {
		counts[it.Status]++
		drift += Num(&it, "driftPct")
	}
	for k, v := range counts {
		out[k] = v
	}
	if len(items) > 0 {
		out["avgDriftPct"] = Round(drift/float64(len(items)), 2)
	}
	return out
}
'''

STATUS_PAGE = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "status-page"
const ProjectName = "Status Page"
const ProjectTagline = "A calm, honest status page for the moments that matter"
const ProjectDescription = "Model components, flip them between operational, degraded and outage, and keep an incident count."
const ResourceName = "Component"

var Actions = []Action{
	{Key: "incident", Label: "Incident"},
	{Key: "outage", Label: "Outage"},
	{Key: "resolve", Label: "Resolve"},
}

func Seed() []Item {
	return []Item{
		{Name: "API", Owner: "platform", Fields: map[string]any{"component": "API", "state": "OPERATIONAL", "uptimePct": 99.98, "incidents": 0}},
		{Name: "Dashboard", Owner: "platform", Fields: map[string]any{"component": "Dashboard", "state": "DEGRADED", "uptimePct": 99.4, "incidents": 2}},
		{Name: "Payments", Owner: "payments", Fields: map[string]any{"component": "Payments", "state": "OPERATIONAL", "uptimePct": 99.99, "incidents": 0}},
	}
}

func Defaults(it *Item) {
	if Str(it, "state") == "" {
		SetStr(it, "state", "OPERATIONAL")
	}
	if Str(it, "component") == "" {
		SetStr(it, "component", it.Name)
	}
	if Num(it, "uptimePct") == 0 {
		SetNum(it, "uptimePct", 99.9)
	}
}

func Evaluate(it *Item) error {
	state := Str(it, "state")
	if state == "" {
		state = "OPERATIONAL"
		SetStr(it, "state", state)
	}
	it.Status = state
	uptime := Clamp(Num(it, "uptimePct"), 0, 100)
	SetNum(it, "uptimePct", Round(uptime, 3))
	it.Score = Round(uptime, 2)
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "incident":
		SetStr(it, "state", "DEGRADED")
		SetNum(it, "incidents", Num(it, "incidents")+1)
		return "degraded state published", nil
	case "outage":
		SetStr(it, "state", "OUTAGE")
		SetNum(it, "incidents", Num(it, "incidents")+1)
		return "outage published", nil
	case "resolve":
		SetStr(it, "state", "OPERATIONAL")
		return "component resolved", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	if rand.Float64() < 0.3 {
		SetStr(it, "state", "DEGRADED")
	} else if rand.Float64() < 0.5 {
		SetStr(it, "state", "OPERATIONAL")
	}
	SetNum(it, "uptimePct", Clamp(Num(it, "uptimePct")+(rand.Float64()-0.5)*0.1, 95, 100))
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	incidents := 0.0
	for _, it := range items {
		counts[it.Status]++
		incidents += Num(&it, "incidents")
	}
	for k, v := range counts {
		out[k] = v
	}
	out["openIncidents"] = incidents
	return out
}
'''

K8S_COST_RADAR = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "k8s-cost-radar"
const ProjectName = "K8s Cost Radar"
const ProjectTagline = "Find the money hiding in over-provisioned workloads"
const ProjectDescription = "Track workload spend and utilisation, rank rightsizing opportunities, and apply a safe recommendation."
const ResourceName = "Workload"

var Actions = []Action{
	{Key: "rightsize", Label: "Rightsize"},
	{Key: "analyze", Label: "Analyze"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout-deployment", Owner: "payments", Fields: map[string]any{"workload": "checkout", "cpuReq": 4, "memReq": 8, "monthlyCost": 820, "utilization": 22}},
		{Name: "search-deployment", Owner: "discovery", Fields: map[string]any{"workload": "search", "cpuReq": 8, "memReq": 16, "monthlyCost": 1640, "utilization": 38}},
		{Name: "ledger-worker", Owner: "data", Fields: map[string]any{"workload": "ledger", "cpuReq": 2, "memReq": 4, "monthlyCost": 410, "utilization": 71}},
	}
}

func Defaults(it *Item) {
	if Str(it, "workload") == "" {
		SetStr(it, "workload", it.Name)
	}
	if Num(it, "monthlyCost") == 0 {
		SetNum(it, "monthlyCost", 100)
	}
	if Num(it, "utilization") == 0 {
		SetNum(it, "utilization", 50)
	}
}

func Evaluate(it *Item) error {
	cost := Num(it, "monthlyCost")
	util := Clamp(Num(it, "utilization"), 0, 100)
	waste := cost * (1 - util/100)
	SetNum(it, "wastePerMonth", Round(waste, 2))
	it.Score = Round(waste, 2)
	switch {
	case util < 30:
		it.Status = "OVERPROVISIONED"
	case util < 60:
		it.Status = "RIGHTSIZE"
	default:
		it.Status = "OPTIMAL"
	}
	SetNum(it, "utilization", util)
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "rightsize":
		SetNum(it, "monthlyCost", Round(Num(it, "monthlyCost")*0.7, 2))
		SetNum(it, "utilization", Clamp(Num(it, "utilization")*1.3, 0, 100))
		return "workload rightsized", nil
	case "analyze":
		return "analysis refreshed", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	SetNum(it, "utilization", Clamp(Num(it, "utilization")+(rand.Float64()-0.5)*20, 0, 100))
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	waste := 0.0
	for _, it := range items {
		counts[it.Status]++
		waste += Num(&it, "wastePerMonth")
	}
	for k, v := range counts {
		out[k] = v
	}
	out["monthlyWaste"] = Round(waste, 2)
	return out
}
'''

EDGE_PROBE = r'''package app

import (
	"fmt"
	"math/rand"
)

const ProjectSlug = "edge-probe"
const ProjectName = "Edge Probe"
const ProjectTagline = "Synthetic checks from the edge, before your customers notice"
const ProjectDescription = "Run multi-region synthetic probes, track latency and success rate, and surface the regions that are failing."
const ResourceName = "Probe"

var Actions = []Action{
	{Key: "probe", Label: "Probe"},
	{Key: "fail", Label: "Fail"},
	{Key: "recover", Label: "Recover"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout /health", Owner: "payments", Fields: map[string]any{"target": "checkout.example.com/health", "region": "us-east-1", "latencyMs": 84, "statusCode": 200, "successPct": 99.99}},
		{Name: "search /health", Owner: "discovery", Fields: map[string]any{"target": "search.example.com/health", "region": "eu-west-1", "latencyMs": 420, "statusCode": 200, "successPct": 99.2}},
		{Name: "api /health", Owner: "platform", Fields: map[string]any{"target": "api.example.com/health", "region": "ap-south-1", "latencyMs": 60, "statusCode": 503, "successPct": 82.0}},
	}
}

func Defaults(it *Item) {
	if Str(it, "region") == "" {
		SetStr(it, "region", "us-east-1")
	}
	if Num(it, "latencyMs") == 0 {
		SetNum(it, "latencyMs", 100)
	}
	if Num(it, "successPct") == 0 {
		SetNum(it, "successPct", 99.9)
	}
}

func Evaluate(it *Item) error {
	success := Clamp(Num(it, "successPct"), 0, 100)
	latency := Clamp(Num(it, "latencyMs"), 0, 10000)
	code := Num(it, "statusCode")
	SetNum(it, "successPct", Round(success, 2))
	SetNum(it, "latencyMs", Round(latency, 1))
	it.Score = Round(success-latency/20, 2)
	switch {
	case success < 90 || code >= 500:
		it.Status = "DOWN"
	case success < 99 || latency > 400:
		it.Status = "DEGRADED"
	default:
		it.Status = "UP"
	}
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "probe":
		SetNum(it, "latencyMs", 40+rand.Float64()*260)
		SetNum(it, "successPct", 98+rand.Float64()*2)
		SetNum(it, "statusCode", 200)
		return "probe executed", nil
	case "fail":
		SetNum(it, "successPct", 80)
		SetNum(it, "statusCode", 503)
		SetNum(it, "latencyMs", 900)
		return "failure injected", nil
	case "recover":
		SetNum(it, "successPct", 100)
		SetNum(it, "statusCode", 200)
		SetNum(it, "latencyMs", 60)
		return "probe recovered", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	SetNum(it, "latencyMs", 40+rand.Float64()*300)
	SetNum(it, "successPct", 97+rand.Float64()*3)
	if rand.Float64() < 0.1 {
		SetNum(it, "statusCode", 503)
	} else {
		SetNum(it, "statusCode", 200)
	}
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	up := 0
	latency := 0.0
	for _, it := range items {
		counts[it.Status]++
		if it.Status == "UP" {
			up++
		}
		latency += Num(&it, "latencyMs")
	}
	for k, v := range counts {
		out[k] = v
	}
	if len(items) > 0 {
		out["avgLatencyMs"] = Round(latency/float64(len(items)), 1)
		out["upPct"] = Round(float64(up)/float64(len(items))*100, 1)
	}
	return out
}
'''

DEPLOY_GUARD = r'''package app

import (
	"fmt"
	"math/rand"
	"strings"
)

const ProjectSlug = "deploy-guard"
const ProjectName = "Deploy Guard"
const ProjectTagline = "A risk gate that says no before a bad deploy reaches users"
const ProjectDescription = "Score release risk from checks, canary flags and service criticality, then approve, review or block the deploy."
const ResourceName = "Deployment"

var Actions = []Action{
	{Key: "approve", Label: "Approve"},
	{Key: "block", Label: "Block"},
	{Key: "rerun_checks", Label: "Re-run checks"},
}

func Seed() []Item {
	return []Item{
		{Name: "checkout v42", Owner: "payments", Fields: map[string]any{"service": "checkout", "version": "v42-canary", "checksPassed": 18, "checksTotal": 20, "phase": ""}},
		{Name: "search v18", Owner: "discovery", Fields: map[string]any{"service": "search", "version": "v18", "checksPassed": 20, "checksTotal": 20, "phase": ""}},
		{Name: "ledger v7", Owner: "payments", Fields: map[string]any{"service": "ledger", "version": "v7", "checksPassed": 12, "checksTotal": 20, "phase": ""}},
	}
}

func Defaults(it *Item) {
	if Num(it, "checksTotal") == 0 {
		SetNum(it, "checksTotal", 10)
	}
	if Str(it, "version") == "" {
		SetStr(it, "version", "v1")
	}
}

func Evaluate(it *Item) error {
	total := Num(it, "checksTotal")
	if total <= 0 {
		total = 1
		SetNum(it, "checksTotal", total)
	}
	passed := Clamp(Num(it, "checksPassed"), 0, total)
	SetNum(it, "checksPassed", passed)
	risk := (1 - passed/total) * 80
	if strings.Contains(strings.ToLower(Str(it, "version")), "canary") {
		risk += 10
	}
	risk = Clamp(risk, 0, 100)
	SetNum(it, "riskScore", Round(risk, 1))
	it.Score = Round(risk, 1)
	phase := Str(it, "phase")
	switch phase {
	case "APPROVED", "BLOCKED":
		it.Status = phase
	default:
		switch {
		case risk > 60:
			it.Status = "BLOCK"
		case risk > 30:
			it.Status = "REVIEW"
		default:
			it.Status = "ALLOW"
		}
	}
	return nil
}

func Act(it *Item, action string) (string, error) {
	switch action {
	case "approve":
		SetStr(it, "phase", "APPROVED")
		return "deployment approved", nil
	case "block":
		SetStr(it, "phase", "BLOCKED")
		return "deployment blocked", nil
	case "rerun_checks":
		SetNum(it, "checksPassed", Num(it, "checksTotal"))
		SetStr(it, "phase", "")
		return "checks re-run", nil
	}
	return "", fmt.Errorf("unknown action %q", action)
}

func Simulate(it *Item) {
	total := Num(it, "checksTotal")
	SetNum(it, "checksPassed", Clamp(Num(it, "checksPassed")+(rand.Float64()-0.5)*4, 0, total))
	if rand.Float64() < 0.2 {
		SetStr(it, "phase", "")
	}
}

func Summary(items []Item) map[string]any {
	out := map[string]any{"total": len(items)}
	counts := map[string]int{}
	risk := 0.0
	for _, it := range items {
		counts[it.Status]++
		risk += Num(&it, "riskScore")
	}
	for k, v := range counts {
		out[k] = v
	}
	if len(items) > 0 {
		out["avgRiskScore"] = Round(risk/float64(len(items)), 1)
	}
	return out
}
'''

PROJECTS = [
	dict(
		slug="slo-forge", repo="sre-slo-forge", name="SLO Forge",
		tagline="Error budgets that page you before your users do",
		description="Track service-level objectives, burn down error budget, and surface the services that need attention first.",
		resource="SLO", domain=SLO_FORGE,
		actions=[("record_good", "Good"), ("record_bad", "Bad"), ("reset_window", "Reset")],
	),
	dict(
		slug="incident-copilot", repo="sre-incident-copilot", name="Incident Copilot",
		tagline="Turn noisy incident channels into clean timelines and postmortems",
		description="Track incidents, append timeline events, and generate a deterministic postmortem draft when the dust settles.",
		resource="Incident", domain=INCIDENT_COPILOT,
		actions=[("ack", "Ack"), ("note", "Note"), ("mitigate", "Mitigate"), ("resolve", "Resolve")],
	),
	dict(
		slug="canary-controller", repo="sre-canary-controller", name="Canary Controller",
		tagline="Progressive delivery with an automatic rollback safety net",
		description="Compare canary and baseline error rates, advance traffic in safe steps, and roll back before users feel it.",
		resource="Rollout", domain=CANARY_CONTROLLER,
		actions=[("advance", "Advance"), ("promote", "Promote"), ("rollback", "Rollback")],
	),
	dict(
		slug="chaos-lite", repo="sre-chaos-lite", name="Chaos Lite",
		tagline="Small, safe chaos experiments for teams without a chaos platform",
		description="Define pod-kill, latency and dependency experiments, estimate blast radius, and track execution state.",
		resource="Experiment", domain=CHAOS_LITE,
		actions=[("run", "Run"), ("complete", "Complete"), ("stop", "Stop")],
	),
	dict(
		slug="runbook-runner", repo="sre-runbook-runner", name="Runbook Runner",
		tagline="Self-healing runbooks that execute the boring parts for you",
		description="Define remediation steps, track execution progress, and mark services healed with an auditable event trail.",
		resource="Runbook", domain=RUNBOOK_RUNNER,
		actions=[("start", "Start"), ("advance", "Advance"), ("heal", "Heal"), ("fail", "Fail")],
	),
	dict(
		slug="capacity-oracle", repo="sre-capacity-oracle", name="Capacity Oracle",
		tagline="Forecast the day your headroom disappears",
		description="Combine current utilisation and growth to estimate days-to-limit, then scale before the pager fires.",
		resource="Capacity", domain=CAPACITY_ORACLE,
		actions=[("forecast", "Forecast"), ("scale", "Scale"), ("reset", "Reset")],
	),
	dict(
		slug="oncall-roulette", repo="sre-oncall-roulette", name="On-call Roulette",
		tagline="Fair on-call rotations without the spreadsheet arguments",
		description="Track shift load per engineer and rotate assignments so the pager burden stays balanced.",
		resource="Engineer", domain=ONCALL_ROULETTE,
		actions=[("assign", "Assign"), ("rotate", "Rotate"), ("clear", "Clear")],
	),
	dict(
		slug="drift-sentinel", repo="sre-drift-sentinel", name="Drift Sentinel",
		tagline="Catch infrastructure drift before it becomes an incident",
		description="Compare desired and actual infrastructure state, quantify drift, and reconcile with one action.",
		resource="Resource", domain=DRIFT_SENTINEL,
		actions=[("detect", "Detect"), ("reconcile", "Reconcile"), ("ignore", "Ignore")],
	),
	dict(
		slug="status-page", repo="sre-status-page", name="Status Page",
		tagline="A calm, honest status page for the moments that matter",
		description="Model components, flip them between operational, degraded and outage, and keep an incident count.",
		resource="Component", domain=STATUS_PAGE,
		actions=[("incident", "Incident"), ("outage", "Outage"), ("resolve", "Resolve")],
	),
	dict(
		slug="k8s-cost-radar", repo="sre-k8s-cost-radar", name="K8s Cost Radar",
		tagline="Find the money hiding in over-provisioned workloads",
		description="Track workload spend and utilisation, rank rightsizing opportunities, and apply a safe recommendation.",
		resource="Workload", domain=K8S_COST_RADAR,
		actions=[("rightsize", "Rightsize"), ("analyze", "Analyze")],
	),
	dict(
		slug="edge-probe", repo="sre-edge-probe", name="Edge Probe",
		tagline="Synthetic checks from the edge, before your customers notice",
		description="Run multi-region synthetic probes, track latency and success rate, and surface the regions that are failing.",
		resource="Probe", domain=EDGE_PROBE,
		actions=[("probe", "Probe"), ("fail", "Fail"), ("recover", "Recover")],
	),
	dict(
		slug="deploy-guard", repo="sre-deploy-guard", name="Deploy Guard",
		tagline="A risk gate that says no before a bad deploy reaches users",
		description="Score release risk from checks, canary flags and service criticality, then approve, review or block the deploy.",
		resource="Deployment", domain=DEPLOY_GUARD,
		actions=[("approve", "Approve"), ("block", "Block"), ("rerun_checks", "Re-run checks")],
	),
]


def main():
	for p in PROJECTS:
		root = g.write_repo(p)
		print("wrote", root)


if __name__ == "__main__":
	main()
