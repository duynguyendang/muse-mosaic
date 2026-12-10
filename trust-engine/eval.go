package main

// In-process manglekit evaluation.
//
// The derive path used to fork `mkit eval` subprocesses (three per derive,
// one per metrics cluster) and stage input through a temp file. Each spawn
// floors at ~20ms, so /derive latency was dominated by process churn.
//
// This file evaluates in memory instead, through manglekit's public SDK
// (sdk.Client.Engine() -> core.Evaluator: LoadPolicy/LoadFacts/Query). A
// fresh engine is created per evaluation, so concurrent derives never share
// mutable fact state. The JSON flattener is replicated locally (the upstream
// one lives in an internal package) with one deliberate difference: JSON
// numbers are decoded with UseNumber and integral values are formatted with
// %d, never %g. That removes the old mangleNumberBound: magnitudes such as
// 1_600_000 minutes arrives as plain digits the lexer parses fine, whereas
// %g would have produced "1.6e+06" and failed closed.
//
// TRUST_EVAL_MODE=cli falls back to the historical subprocess path
// (evaluateCLI / runEval) for debugging against a pinned mkit binary.

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"

	manglekit "github.com/duynguyendang/manglekit"
)

// datalogEngine is the subset of manglekit's core.Evaluator the trust-engine
// uses. Declaring it locally keeps this package free of the wider SDK types.
type datalogEngine interface {
	LoadPolicy(ctx context.Context, source string) error
	LoadFacts(facts []string) error
	Query(ctx context.Context, facts []string, queryStr string) ([]map[string]string, error)
}

func evalMode() string {
	if os.Getenv("TRUST_EVAL_MODE") == "cli" {
		return "cli"
	}
	return "inprocess"
}

// newEvalSession builds a fresh in-process engine loaded with one policy and
// one canonical input. Callers run their queries against it, then drop it.
func newEvalSession(ctx context.Context, policyBytes []byte, input deriveInput) (datalogEngine, error) {
	client, err := manglekit.NewClient(ctx)
	if err != nil {
		return nil, fmt.Errorf("manglekit client: %w", err)
	}
	eng := client.Engine()
	if err := eng.LoadPolicy(ctx, string(policyBytes)); err != nil {
		return nil, fmt.Errorf("load policy: %w", err)
	}
	facts, err := flattenInput(input)
	if err != nil {
		return nil, err
	}
	if err := eng.LoadFacts(facts); err != nil {
		return nil, fmt.Errorf("load facts: %w", err)
	}
	return eng, nil
}

// rowsFromMaps converts Query result maps into typed rows via their JSON tags.
func rowsFromMaps[T any](maps []map[string]string) ([]T, error) {
	if len(maps) == 0 {
		return []T{}, nil
	}
	raw, err := json.Marshal(maps)
	if err != nil {
		return nil, err
	}
	var rows []T
	if err := json.Unmarshal(raw, &rows); err != nil {
		return nil, err
	}
	return rows, nil
}

// queryRows runs one query and converts the result maps into typed rows.
func queryRows[T any](ctx context.Context, eng datalogEngine, query string) ([]T, error) {
	maps, err := eng.Query(ctx, nil, query)
	if err != nil {
		if ctx.Err() == context.DeadlineExceeded {
			return nil, &RequestError{Code: "ENGINE_TIMEOUT", Message: "manglekit eval timed out; fail closed, no golden facts"}
		}
		return nil, engineRequestError(err)
	}
	rows, err := rowsFromMaps[T](maps)
	if err != nil {
		return nil, &RequestError{Code: "INTERNAL_ERROR", Message: "cannot parse manglekit rows: " + err.Error()}
	}
	return rows, nil
}

func engineRequestError(err error) error {
	msg := err.Error()
	if len(msg) > 500 {
		msg = msg[:500]
	}
	return &RequestError{Code: "ENGINE_ERROR", Message: "manglekit eval failed; fail closed, no golden facts: " + msg}
}

// flattenInput converts the canonical derive input into json_link/json_str/
// json_num/json_bool facts rooted at "input", mirroring the upstream
// flattener semantics (sorted map keys here for deterministic fact order)
// with integral numbers formatted via %d.
func flattenInput(input deriveInput) ([]string, error) {
	payload, err := json.Marshal(input)
	if err != nil {
		return nil, fmt.Errorf("encode derive input: %w", err)
	}
	decoder := json.NewDecoder(bytes.NewReader(payload))
	decoder.UseNumber()
	var generic any
	if err := decoder.Decode(&generic); err != nil {
		return nil, fmt.Errorf("decode derive input: %w", err)
	}
	facts := []string{}
	counter := 0
	flattenJSONValue("input", generic, &facts, &counter)
	return facts, nil
}

func flattenJSONValue(nodeID string, v any, facts *[]string, counter *int) {
	switch val := v.(type) {
	case map[string]any:
		keys := make([]string, 0, len(val))
		for k := range val {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		for _, k := range keys {
			flattenJSONChild(nodeID, k, val[k], facts, counter)
		}
	case []any:
		for i, child := range val {
			flattenJSONChild(nodeID, strconv.Itoa(i), child, facts, counter)
		}
	}
}

func flattenJSONChild(nodeID, key string, child any, facts *[]string, counter *int) {
	switch child.(type) {
	case map[string]any, []any:
		*counter++
		childID := fmt.Sprintf("node_%d", *counter)
		*facts = append(*facts, fmt.Sprintf("json_link(\"%s\", \"%s\", \"%s\")",
			escapeJSONString(nodeID), escapeJSONString(key), childID))
		flattenJSONValue(childID, child, facts, counter)
	default:
		flattenJSONPrimitive(nodeID, key, child, facts)
	}
}

func flattenJSONPrimitive(nodeID, key string, v any, facts *[]string) {
	nodeID, key = escapeJSONString(nodeID), escapeJSONString(key)
	switch val := v.(type) {
	case string:
		*facts = append(*facts, fmt.Sprintf("json_str(\"%s\", \"%s\", \"%s\")", nodeID, key, escapeJSONString(val)))
	case bool:
		s := "false"
		if val {
			s = "true"
		}
		*facts = append(*facts, fmt.Sprintf("json_bool(\"%s\", \"%s\", \"%s\")", nodeID, key, s))
	case json.Number:
		if n, err := val.Int64(); err == nil {
			*facts = append(*facts, fmt.Sprintf("json_num(\"%s\", \"%s\", %d)", nodeID, key, n))
		} else if f, err := val.Float64(); err == nil {
			*facts = append(*facts, fmt.Sprintf("json_num(\"%s\", \"%s\", %g)", nodeID, key, f))
		}
	case float64:
		*facts = append(*facts, fmt.Sprintf("json_num(\"%s\", \"%s\", %g)", nodeID, key, val))
	case nil:
		// null carries no fact, mirroring the upstream flattener.
	}
}

func escapeJSONString(s string) string {
	var sb strings.Builder
	sb.Grow(len(s))
	for i := 0; i < len(s); i++ {
		b := s[i]
		switch b {
		case '\\', '"':
			sb.WriteByte('\\')
			sb.WriteByte(b)
		case '\n':
			sb.WriteString("\\n")
		case '\r':
			sb.WriteString("\\r")
		case '\t':
			sb.WriteString("\\t")
		default:
			sb.WriteByte(b)
		}
	}
	return sb.String()
}
