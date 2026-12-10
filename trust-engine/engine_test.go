package main

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func validPolicy() Policy {
	return Policy{
		PolicyVersion:      "pol-test-v1",
		EntityType:         "user",
		AllowedAttributes:  []string{"phone", "email"},
		GoldenAttributes:   []string{"phone"},
		CriticalAttributes: []string{"phone"},
		AuthorityMatrix:    map[string]map[string]int{"phone": {"sap": 1, "web": 2}},
		Rules:              []string{"R1"},
		TTLsSeconds:        map[string]int{"phone": 3600},
	}
}

func TestFloorMinutes(t *testing.T) {
	cases := []struct{ in, want int64 }{
		{0, 0}, {59, 0}, {60, 1}, {119, 1}, {-1, -1}, {-60, -1}, {-61, -2},
	}
	for _, c := range cases {
		if got := floorMinutes(c.in); got != c.want {
			t.Errorf("floorMinutes(%d) = %d, want %d", c.in, got, c.want)
		}
	}
}

func TestFallbackForKnownAndDefault(t *testing.T) {
	for _, attr := range []string{"phone", "email", "address", "category"} {
		if got := fallbackFor(attr); got == fallbackFor("unknown_attr") {
			t.Errorf("fallbackFor(%q) fell through to the default", attr)
		}
	}
	if fallbackFor("zzz") == "" {
		t.Error("default fallback must never be empty (steward needs a stop instruction)")
	}
}

func TestValidatePolicyAcceptsValid(t *testing.T) {
	if err := validatePolicy("user", validPolicy()); err != nil {
		t.Fatalf("valid policy rejected: %v", err)
	}
}

func TestValidatePolicyRejects(t *testing.T) {
	cases := map[string]func(*Policy){
		"missing version":      func(p *Policy) { p.PolicyVersion = " " },
		"entity mismatch":      func(p *Policy) { p.EntityType = "product" },
		"no allowed":           func(p *Policy) { p.AllowedAttributes = nil },
		"bad attribute name":   func(p *Policy) { p.AllowedAttributes = []string{"Phone"} },
		"duplicate attribute":  func(p *Policy) { p.AllowedAttributes = []string{"phone", "phone"} },
		"matrix not allowed":   func(p *Policy) { p.AuthorityMatrix["fax"] = map[string]int{"sap": 1} },
		"rank below one":       func(p *Policy) { p.AuthorityMatrix["phone"]["sap"] = 0 },
		"empty source":         func(p *Policy) { p.AuthorityMatrix["phone"][" "] = 1 },
		"critical not allowed": func(p *Policy) { p.CriticalAttributes = []string{"fax"} },
		"golden not allowed":   func(p *Policy) { p.GoldenAttributes = []string{"fax"} },
		"no rules":             func(p *Policy) { p.Rules = nil },
		"non-positive ttl":     func(p *Policy) { p.TTLsSeconds["phone"] = 0 },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			p := validPolicy()
			mutate(&p)
			if err := validatePolicy("user", p); err == nil {
				t.Fatal("expected validation error, got nil")
			}
		})
	}
}

func TestCheckRankCoherence(t *testing.T) {
	p := validPolicy()
	ok := []CandidateFact{
		{Attribute: "phone", Source: "sap", AuthorityRank: 1},
		{Attribute: "phone", Source: "unlisted-source", AuthorityRank: 9}, // unknown source: not checked here
		{Attribute: "email", Source: "sap", AuthorityRank: 7},             // attr not in matrix
	}
	if err := checkRankCoherence(p, ok); err != nil {
		t.Fatalf("coherent facts rejected: %v", err)
	}
	bad := []CandidateFact{{Attribute: "phone", Source: "sap", AuthorityRank: 2}}
	err := checkRankCoherence(p, bad)
	var reqErr *RequestError
	if !errors.As(err, &reqErr) || reqErr.Code != "INVALID_RANK_MISMATCH" {
		t.Fatalf("want INVALID_RANK_MISMATCH, got %v", err)
	}
}

func TestSortedKeysAreDeterministic(t *testing.T) {
	got := sortedKeys(map[string]bool{"b": true, "a": true, "c": false})
	if !reflect.DeepEqual(got, []string{"a", "b", "c"}) {
		t.Fatalf("got %v", got)
	}
	gotS := sortedStringKeys(map[string]string{"z": "1", "m": "2"})
	if !reflect.DeepEqual(gotS, []string{"m", "z"}) {
		t.Fatalf("got %v", gotS)
	}
}

func TestDefaultMetricWorkers(t *testing.T) {
	t.Setenv("METRIC_WORKERS", "")
	if got := defaultMetricWorkers(); got != 4 {
		t.Errorf("default = %d, want 4", got)
	}
	t.Setenv("METRIC_WORKERS", "7")
	if got := defaultMetricWorkers(); got != 7 {
		t.Errorf("override = %d, want 7", got)
	}
	for _, bad := range []string{"0", "-3", "abc"} {
		t.Setenv("METRIC_WORKERS", bad)
		if got := defaultMetricWorkers(); got != 4 {
			t.Errorf("METRIC_WORKERS=%q gave %d, want fallback 4", bad, got)
		}
	}
}

func TestPolicyVersionForPinWinsOverBatch(t *testing.T) {
	r := MetricsRequest{PolicyVersion: "batch-v1", PolicyVersions: map[string]string{"user": "pin-v2"}}
	if got := r.PolicyVersionFor("user"); got != "pin-v2" {
		t.Errorf("pinned: got %q", got)
	}
	if got := r.PolicyVersionFor("product"); got != "batch-v1" {
		t.Errorf("fallback: got %q", got)
	}
}

func TestResolvedPolicyVersions(t *testing.T) {
	r := MetricsRequest{PolicyVersion: "batch-v1", PolicyVersions: map[string]string{"user": "pin-v2"}}
	got := r.resolvedPolicyVersions([]ClusterInput{
		{EntityType: "user"}, {EntityType: "product"}, {EntityType: ""},
	})
	want := map[string]string{"user": "pin-v2", "product": "batch-v1"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v want %v", got, want)
	}
}

// repoPolicyDir points at the committed policies; loading them proves every
// shipped policy JSON still satisfies validatePolicy (CI catches a bad edit).
func repoPolicyDir(t *testing.T) string {
	t.Helper()
	dir, err := filepath.Abs("policies")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(dir); err != nil {
		t.Skipf("no policies dir: %v", err)
	}
	return dir
}

func TestLoadShippedPolicies(t *testing.T) {
	policies, active, err := loadPolicies(repoPolicyDir(t))
	if err != nil {
		t.Fatalf("shipped policies failed to load: %v", err)
	}
	for _, et := range []string{entityTypeUser, entityTypeProduct} {
		if len(policies[et]) == 0 || active[et] == "" {
			t.Errorf("no policy / active version for %s", et)
		}
	}
}

func TestLoadPoliciesRejectsInvalidActivePolicy(t *testing.T) {
	root := t.TempDir()
	for _, et := range []string{entityTypeUser, entityTypeProduct} {
		if err := os.MkdirAll(filepath.Join(root, et), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	bad := `{"policy_version":"v1","entity_type":"user","allowed_attributes":["phone"],` +
		`"authority_matrix":{"phone":{"sap":0}},"rules":["R1"]}`
	if err := os.WriteFile(filepath.Join(root, "user", "bad.json"), []byte(bad), 0o644); err != nil {
		t.Fatal(err)
	}
	_, _, err := loadPolicies(root)
	if err == nil || !strings.Contains(err.Error(), "must be >= 1") {
		t.Fatalf("want rank validation failure, got %v", err)
	}
}

func TestLoadPoliciesRejectsUnknownFields(t *testing.T) {
	root := t.TempDir()
	for _, et := range []string{entityTypeUser, entityTypeProduct} {
		if err := os.MkdirAll(filepath.Join(root, et), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	bad := `{"policy_version":"v1","entity_type":"user","surprise":1}`
	if err := os.WriteFile(filepath.Join(root, "user", "x.json"), []byte(bad), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, _, err := loadPolicies(root); err == nil {
		t.Fatal("unknown policy field must be rejected (DisallowUnknownFields)")
	}
}

func TestTallyClusterBucketsAreDisjointAndSumToTotal(t *testing.T) {
	resp := &MetricsResponse{VerdictCounts: map[string]int{}}
	clusters := []ClusterMetrics{
		{Verdict: "published", PublishedAttrs: []string{"email", "phone"}},
		// Partial: email published, phone held. Must count ONCE, as held.
		{Verdict: "escalated", PublishedAttrs: []string{"email"}, StewardAttrs: []string{"phone"}},
		{Verdict: "escalated", StewardAttrs: []string{"phone", "address"}},
		{Verdict: "denied"},
	}
	for _, cm := range clusters {
		resp.tallyCluster(cm)
	}
	if resp.CertifiedGoldensCount != 1 || resp.QuarantinedClustersCount != 2 || resp.DeniedClustersCount != 1 {
		t.Fatalf("got certified=%d quarantined=%d denied=%d",
			resp.CertifiedGoldensCount, resp.QuarantinedClustersCount, resp.DeniedClustersCount)
	}
	if sum := resp.CertifiedGoldensCount + resp.QuarantinedClustersCount + resp.DeniedClustersCount; sum != len(clusters) {
		t.Fatalf("buckets sum to %d, want %d (a cluster was double counted)", sum, len(clusters))
	}
	if resp.PartialGoldensCount != 1 {
		t.Errorf("partial = %d, want 1", resp.PartialGoldensCount)
	}
	if resp.StewardsTicketsCount != 3 {
		t.Errorf("tickets = %d, want 3 (attribute-level)", resp.StewardsTicketsCount)
	}
}

func TestPhoneKey(t *testing.T) {
	cases := map[string]string{
		"4499771729":       "499771729",
		"+1 449-977-1729":  "499771729", // country code variant keys the same
		"(449) 977-1729":   "499771729",
		"449.977.1729x282": "499771729", // extension dropped
		"+84 90 123 4567":  "901234567",
		"0901234567":       "901234567", // VN national vs international
		"12345":            "",          // too short to be evidence
		"":                 "",
	}
	for in, want := range cases {
		if got := phoneKey(in); got != want {
			t.Errorf("phoneKey(%q) = %q, want %q", in, got, want)
		}
	}
}

func share(a, b []string) bool {
	set := map[string]bool{}
	for _, k := range a {
		set[k] = true
	}
	for _, k := range b {
		if set[k] {
			return true
		}
	}
	return false
}

func TestEmailDeletionKeysDetectEditDistanceOne(t *testing.T) {
	base := emailDeletionKeys("maria.day@example.com")
	near := map[string]string{
		"substitution": "maria.dqy@example.com",
		"insertion":    "maria.daay@example.com",
		"deletion":     "maria.dy@example.com",
		"case":         "MARIA.DAY@EXAMPLE.COM",
	}
	for name, e := range near {
		if !share(base, emailDeletionKeys(e)) {
			t.Errorf("%s: %q should be within edit distance 1 of the base", name, e)
		}
	}
	far := map[string]string{
		"two edits":        "maria.dqq@example.com",
		"different domain": "maria.day@example.org",
		"different person": "linh.tranx@example.com",
	}
	for name, e := range far {
		if share(base, emailDeletionKeys(e)) {
			t.Errorf("%s: %q must NOT match the base", name, e)
		}
	}
}

func TestEmailKeysRefuseShortOrMalformedLocals(t *testing.T) {
	for _, e := range []string{"a@b.com", "short@x.com", "noatsign", "@x.com", "name@", ""} {
		if keys := emailDeletionKeys(e); keys != nil {
			t.Errorf("emailDeletionKeys(%q) = %v, want nil (too weak to be evidence)", e, keys)
		}
	}
}

func TestSemanticProofsAreInTheClosedVocabulary(t *testing.T) {
	for _, p := range []string{"semantic_phone", "semantic_email", "exact_phone", "fuzzy_name_address"} {
		if !linkProofs[p] {
			t.Errorf("%q missing from linkProofs", p)
		}
	}
	if linkProofs["semantic_name"] {
		t.Error("an unknown proof must stay outside the closed vocabulary")
	}
}

func boolp(b bool) *bool { return &b }

func TestCanonicalizeRelativeBaseAccepts2030(t *testing.T) {
	req := DeriveRequest{CandidateFacts: []CandidateFact{
		{FactID: "f-old", EntityType: "user", EntityID: "P-1", Attribute: "phone",
			Value: "+1", Source: "sap", SourceID: "s1", AuthorityRank: 1,
			EventTime: "2030-06-15T09:00:00+07:00", Verified: boolp(true), TTLSeconds: 3600},
		{FactID: "f-new", EntityType: "user", EntityID: "P-1", Attribute: "phone",
			Value: "+2", Source: "web", SourceID: "s2", AuthorityRank: 2,
			EventTime: "2030-06-16T09:00:00+07:00", Verified: boolp(true), TTLSeconds: 3600},
	}}
	input, _, err := canonicalize(req, Taxonomy{TaxonomyVersion: "tax-test"})
	if err != nil {
		t.Fatalf("2030 facts rejected: %v", err)
	}
	if input.NowMin != 1440 {
		t.Errorf("now_min = %d, want 1440 (one day after the earliest fact)", input.NowMin)
	}
	// Steward deadline must be anchored to real event time, not a fixed base.
	out := mapOutput(req, input, map[string]CandidateFact{}, []outcomeRow{
		{A: "phone", V: "escalated", X: "AI_STEWARD_EXCEEDS_AUTHORITY", R: "G1"},
	}, nil, nil)
	if len(out.StewardQueue) != 1 || !strings.HasPrefix(out.StewardQueue[0].Deadline, "2030-06-17") {
		t.Errorf("deadline = %+v, want 2030-06-17 (max event + 24h)", out.StewardQueue)
	}
}

func TestCanonicalizeAcceptsLongSpanAndTTL(t *testing.T) {
	// Facts 4 years apart plus a 10-year TTL: magnitudes far beyond the old
	// 1e6 bound. In-process evaluation formats integers with %d, so this
	// canonicalizes cleanly.
	req := DeriveRequest{CandidateFacts: []CandidateFact{
		{FactID: "f-old", EntityType: "user", EntityID: "P-1", Attribute: "phone",
			Value: "+1", Source: "sap-like", SourceID: "s1", AuthorityRank: 1,
			EventTime: "2026-10-27T09:00:00+07:00", Verified: boolp(true),
			TTLSeconds: 10 * 365 * 86400},
		{FactID: "f-new", EntityType: "user", EntityID: "P-1", Attribute: "phone",
			Value: "+2", Source: "salesforce-like", SourceID: "s2", AuthorityRank: 2,
			EventTime: "2030-10-27T09:00:00+07:00", Verified: boolp(true), TTLSeconds: 3600},
	}}
	input, _, err := canonicalize(req, Taxonomy{TaxonomyVersion: "tax-test"})
	if err != nil {
		t.Fatalf("long-span facts rejected: %v", err)
	}
	if input.NowMin <= mangleLegacyBound {
		t.Errorf("now_min = %d, want > %d for a 4-year span", input.NowMin, mangleLegacyBound)
	}
	if input.Facts[0].ExpiresMin <= mangleLegacyBound {
		t.Errorf("expires_min = %d, want > %d for a 10-year TTL", input.Facts[0].ExpiresMin, mangleLegacyBound)
	}
}

// mangleLegacyBound is the pre-in-process %g serializer limit documented for
// regression tests only; production code no longer enforces it.
const mangleLegacyBound = 1000000

func TestInProcessDeriveLongSpanPublishes(t *testing.T) {
	taxDir, err := filepath.Abs("../data/mock/taxonomy")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(taxDir); err != nil {
		t.Skipf("no taxonomy dir: %v", err)
	}
	engine, err := NewEngine(repoPolicyDir(t), taxDir)
	if err != nil {
		t.Fatal(err)
	}
	req := DeriveRequest{
		DecisionID: "dec-span", EntityType: "user", EntityID: "P-001",
		IdempotencyKey: "idem-span", PayloadHash: "hash-span",
		PolicyVersion: "pol-2026-10-27-v1", TaxonomyVersion: "tax-user-2026-10-27-v1",
		CandidateFacts: []CandidateFact{
			{FactID: "f-old", EntityType: "user", EntityID: "P-001", Attribute: "phone",
				Value: "+84-old", Source: "salesforce-like", SourceID: "s2", AuthorityRank: 2,
				EventTime: "2026-10-27T09:00:00+07:00", Verified: boolp(true),
				TTLSeconds: 10 * 365 * 86400},
			{FactID: "f-win", EntityType: "user", EntityID: "P-001", Attribute: "phone",
				Value: "+84-new", Source: "sap-like", SourceID: "s1", AuthorityRank: 1,
				EventTime: "2030-10-27T09:00:00+07:00", Verified: boolp(true), TTLSeconds: 3600},
		},
	}
	out, err := engine.Derive(req)
	if err != nil {
		t.Fatalf("derive over 4-year span failed: %v", err)
	}
	if out.Verdict != "published" || len(out.GoldenFacts) != 1 || out.GoldenFacts[0].WinnerFactID != "f-win" {
		t.Fatalf("want published f-win, got %+v", out)
	}
}

func TestMetricWorkersCappedAt16(t *testing.T) {
	t.Setenv("METRIC_WORKERS", "")
	if got := metricWorkers(9999, 100); got != maxMetricWorkers {
		t.Errorf("metricWorkers(9999,100) = %d, want %d", got, maxMetricWorkers)
	}
	if got := metricWorkers(0, 100); got != 4 {
		t.Errorf("metricWorkers(0,100) = %d, want default 4", got)
	}
	if got := metricWorkers(3, 2); got != 2 {
		t.Errorf("metricWorkers(3,2) = %d, want 2 (cluster count)", got)
	}
}

func TestResolvePolicyFileRejectsTraversal(t *testing.T) {
	e := &Engine{policyDir: repoPolicyDir(t)}
	for _, tc := range [][2]string{
		{"user", "../../etc/passwd"},
		{"../user", "pol-2026-10-27-v1"},
		{"user", "/etc/passwd"},
		{"user", "pol/../x"},
	} {
		if _, err := e.resolvePolicyFile(tc[0], tc[1]); err == nil {
			t.Errorf("resolvePolicyFile(%q,%q) accepted traversal", tc[0], tc[1])
		}
	}
}

func TestPrimaryRuleTreatsG1AsMostSevere(t *testing.T) {
	got := primaryRule([]outcomeRow{
		{A: "phone", V: "published", X: "f1", R: "R1"},
		{A: "phone", V: "escalated", X: "AI_STEWARD_EXCEEDS_AUTHORITY", R: "G1"},
	})
	if got != "G1" {
		t.Errorf("primaryRule = %q, want G1", got)
	}
}

func TestTaxonomyReloadsOnlyViaReloadTaxonomies(t *testing.T) {
	taxDir := t.TempDir()
	engine := &Engine{taxonomyDir: taxDir, taxonomies: map[string]Taxonomy{}}
	v1 := `{"taxonomy_version":"tax-v1","entity_type":"user","attribute_aliases":{},"terms":[]}`
	if err := os.WriteFile(filepath.Join(taxDir, "tax-v1.json"), []byte(v1), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := engine.ReloadTaxonomies(); err != nil {
		t.Fatal(err)
	}
	if _, ok := engine.Taxonomy("tax-v1"); !ok {
		t.Fatal("tax-v1 not loaded after ReloadTaxonomies")
	}
	v2 := `{"taxonomy_version":"tax-v2","entity_type":"user","attribute_aliases":{},"terms":[]}`
	if err := os.WriteFile(filepath.Join(taxDir, "tax-v2.json"), []byte(v2), 0o644); err != nil {
		t.Fatal(err)
	}
	// The hot path must not stat/reload on every request: within the
	// throttle window the new version stays invisible.
	if _, ok := engine.Taxonomy("tax-v2"); ok {
		t.Fatal("Taxonomy() hot-reloaded inside the throttle window")
	}
	// Once the throttle window expires, the access-path backstop rechecks
	// (the ticker and SIGHUP remain the primary reload mechanisms).
	engine.mu.Lock()
	engine.lastTaxCheck = engine.lastTaxCheck.Add(-time.Second)
	engine.mu.Unlock()
	if _, ok := engine.Taxonomy("tax-v2"); !ok {
		t.Fatal("tax-v2 not picked up by the throttled recheck")
	}
}

// BenchmarkDeriveInProcess measures the real in-process Manglekit derive
// path (validate -> canonicalize -> SDK eval x3 queries -> map output) on a
// realistic multi-fact user cluster under pol-retail-balanced-v1.
func BenchmarkDeriveInProcess(b *testing.B) {
	b.ReportAllocs()
	polDir := b.TempDir()
	userDir := filepath.Join(polDir, "user")
	if err := os.MkdirAll(userDir, 0o755); err != nil {
		b.Fatal(err)
	}
	for _, srcDir := range []string{
		filepath.Join("policies", "user"),
		filepath.Join("..", "data", "retail-balanced", "policies", "user"),
	} {
		for _, pattern := range []string{"*.json", "*.mg"} {
			files, err := filepath.Glob(filepath.Join(srcDir, pattern))
			if err != nil {
				b.Fatal(err)
			}
			for _, path := range files {
				raw, err := os.ReadFile(path)
				if err != nil {
					b.Fatal(err)
				}
				if err := os.WriteFile(filepath.Join(userDir, filepath.Base(path)), raw, 0o644); err != nil {
					b.Fatal(err)
				}
			}
		}
	}
	taxDir, err := filepath.Abs(filepath.Join("..", "data", "mock", "taxonomy"))
	if err != nil {
		b.Fatal(err)
	}
	if _, err := os.Stat(taxDir); err != nil {
		b.Skipf("no taxonomy dir: %v", err)
	}
	engine, err := NewEngine(polDir, taxDir)
	if err != nil {
		b.Fatal(err)
	}
	fact := func(id, attr, value, source string, rank int, verified bool) CandidateFact {
		return CandidateFact{
			FactID: id, EntityType: "user", EntityID: "P-001", Attribute: attr,
			Value: value, Source: source, SourceID: id + "-src", AuthorityRank: rank,
			EventTime: "2026-10-27T09:00:00+07:00", Verified: &verified, TTLSeconds: 31536000,
		}
	}
	req := DeriveRequest{
		DecisionID: "bench-derive", EntityType: "user", EntityID: "P-001",
		IdempotencyKey: "bench-derive", PayloadHash: "bench-hash",
		PolicyVersion: "pol-retail-balanced-v1", TaxonomyVersion: "tax-user-2026-10-27-v1",
		CandidateFacts: []CandidateFact{
			fact("f-phone-sap", "phone", "+84900000001", "sap-like", 1, true),
			fact("f-phone-ciam", "phone", "+84900000002", "ciam-like", 3, false),
			fact("f-email-ciam", "email", "an@example.com", "ciam-like", 1, true),
			fact("f-email-sf", "email", "an@example.com", "salesforce-like", 2, true),
			fact("f-addr-ticket", "address", "12 Le Loi", "ticket-verified", 1, true),
			fact("f-addr-sf", "address", "12 Le Loi", "salesforce-like", 2, false),
			fact("f-name-sap", "display_name", "An Van", "sap-like", 1, true),
			fact("f-name-ciam", "display_name", "An Van", "ciam-like", 3, false),
		},
		Links: []linkInput{
			{FromFactID: "f-email-ciam", ToFactID: "f-email-sf", Proof: "exact_email", Proposer: "bench"},
		},
	}
	if _, err := engine.Derive(req); err != nil {
		b.Fatalf("warmup derive failed: %v", err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, err := engine.Derive(req); err != nil {
			b.Fatal(err)
		}
	}
}
