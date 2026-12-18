package main

import (
	"bytes"
	"crypto/ecdh"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"io"
	"net/http"
	"net/http/httptest"
	"reflect"
	"testing"
)

func syntheticRevoke() request {
	return request{Operation: "revoke_config", Payload: map[string]any{
		"installation_uuid": "e571ac09-af22-4f52-b070-bef1e87d5cd9", "server_country_code": "DE-2",
		"user_country_code": "RU", "service_type": "premium", "auth_data": map[string]any{"api_key": "test-only"},
		"os_version": "linux", "app_version": "5.1.1.10", "cli_name": "V-Deck", "app_language": "en",
	}}
}

func TestEnvelopeRoundTrip(t *testing.T) {
	serverKey, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	encoded, _ := x509.MarshalPKIXPublicKey(&serverKey.PublicKey)
	pub := string(pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: encoded}))
	var sentPublic string
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "POST" || r.URL.RawQuery != "" {
			t.Error("unexpected request")
		}
		var envelope map[string][]byte
		if json.NewDecoder(r.Body).Decode(&envelope) != nil {
			t.Error("invalid envelope")
			return
		}
		plain, err := rsa.DecryptPKCS1v15(rand.Reader, serverKey, envelope["key_payload"])
		if err != nil {
			t.Error(err)
			return
		}
		var keys map[string][]byte
		_ = json.Unmarshal(plain, &keys)
		payload, err := decrypt(envelope["api_payload"], keys["aes_key"], keys["aes_iv"])
		if err != nil {
			t.Error(err)
			return
		}
		var data map[string]any
		_ = json.Unmarshal(payload, &data)
		if data["auth_data"].(map[string]any)["api_key"] != "test-only" {
			t.Error("missing auth")
		}
		var reply string
		switch r.URL.Path {
		case "/config":
			sentPublic, _ = data["public_key"].(string)
			reply = `{"config":"synthetic-only"}`
		case "/account_info":
			reply = `{"issued_configs":[],"active_device_count":7,"max_device_count":7,"subscription_end_date":"2028-09-15T00:00:00Z"}`
		case "/revoke_config":
			if !reflect.DeepEqual(data, syntheticRevoke().Payload) {
				t.Error("request must only specify the selected device, its country and the expected client fields")
			}
			reply = `{"http_status":200,"message":"sensitive"}`
		default:
			t.Error("unexpected request path")
			return
		}
		body, _ := encrypt([]byte(reply), keys["aes_key"], keys["aes_iv"])
		_, _ = w.Write(body)
	}))
	defer server.Close()
	result := exchange(request{"config", map[string]any{"service_protocol": "awg", "auth_data": map[string]string{"api_key": "test-only"}}}, server.Client(), server.URL+"/", pub)
	if result.Code != "OK" || string(result.Data) != `{"config":"synthetic-only"}` {
		t.Fatal("exchange failed", result.Code)
	}
	private, _ := base64.StdEncoding.DecodeString(result.PrivateKey)
	pair, err := ecdh.X25519().NewPrivateKey(private)
	if err != nil || base64.StdEncoding.EncodeToString(pair.PublicKey().Bytes()) != sentPublic {
		t.Fatal("public/private mismatch")
	}
	info := exchange(request{"account_info", map[string]any{"auth_data": map[string]string{"api_key": "test-only"}}}, server.Client(), server.URL+"/", pub)
	if info.Code != "OK" || !bytes.Contains(info.Data, []byte(`"active_device_count":7`)) || info.PrivateKey != "" {
		t.Fatal("subscription details missing")
	}
	revoked := exchange(syntheticRevoke(), server.Client(), server.URL+"/", pub)
	if revoked.Code != "OK" || string(revoked.Data) != "{}" || revoked.PrivateKey != "" {
		t.Fatal("unexpected revoke result")
	}
}

func TestRejectInvalidPadding(t *testing.T) {
	key, iv := make([]byte, 32), make([]byte, 32)
	for _, plain := range [][]byte{nil, []byte("short"), bytes.Repeat([]byte{1}, 32)} {
		ciphertext, err := encrypt(plain, key, iv)
		if err != nil {
			t.Fatal(err)
		}
		decoded, err := decrypt(ciphertext, key, iv)
		if err != nil || !bytes.Equal(decoded, plain) {
			t.Fatal("roundtrip")
		}
	}
	for _, bad := range [][]byte{nil, []byte{1}, make([]byte, 16)} {
		if _, err := decrypt(bad, key, iv); err == nil {
			t.Fatal("accepted invalid ciphertext")
		}
	}
}

func TestHTTPErrorDoesNotExposeBody(t *testing.T) {
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(403)
		_, _ = io.WriteString(w, "sensitive response must not escape")
	}))
	defer server.Close()
	result := exchange(request{"account_info", map[string]any{}}, server.Client(), server.URL+"/", gatewayKey)
	if result.Code != "PREMIUM_AUTH_FAILED" || result.Data != nil || result.PrivateKey != "" {
		t.Fatal("unsafe error")
	}
}

func TestOperationAllowlist(t *testing.T) {
	for _, operation := range []string{"revoke_config", "../config", "https://attacker.invalid/"} {
		if exchange(request{operation, map[string]any{}}, nil, "", gatewayKey).Code != "PREMIUM_REQUEST_INVALID" {
			t.Fatal(operation)
		}
	}
}

func TestInvalidRevokeTargets(t *testing.T) {
	for _, tc := range []struct {
		field string
		value any
	}{
		{"installation_uuid", nil},
		{"installation_uuid", "*"},
		{"installation_uuid", "00000000-0000-0000-0000-000000000000"},
		{"installation_uuid", []any{"first", "second"}},
		{"server_country_code", ""},
		{"server_country_code", "../all"},
		{"user_country_code", nil},
		{"service_type", "   "},
		{"auth_data", map[string]any{"api_key": "short"}},
		{"auth_data", map[string]any{"api_key": "test-only", "other": true}},
		{"service_protocol", "awg"},
		{"public_key", "extra"},
	} {
		in := syntheticRevoke()
		if tc.value == nil {
			delete(in.Payload, tc.field)
		} else {
			in.Payload[tc.field] = tc.value
		}
		if out := exchange(in, nil, "", gatewayKey); out.Code != "PREMIUM_REQUEST_INVALID" || len(out.Attempts) != 0 {
			t.Fatal("accepted an invalid target", tc.field)
		}
	}
}

func TestEncryptedGatewayErrors(t *testing.T) {
	for _, tc := range []struct {
		operation, body, code string
	}{
		{"config", `{"http_status":409,"message":"sensitive"}`, "PREMIUM_DEVICE_LIMIT"},
		{"config", `{"http_status":409,"message":"Trial subscription already used"}`, "PREMIUM_API_CONFLICT"},
		{"revoke_config", `{"http_status":409}`, "PREMIUM_API_CONFLICT"},
		{"account_info", `{"http_status":402}`, "PREMIUM_SUBSCRIPTION_EXPIRED"},
		{"config", `{"http_status":402,"captcha_id":"test-only"}`, "PREMIUM_API_FAILED"},
		{"config", `{"http_status":402,"message":"RATE_LIMIT_EXCEEDED"}`, "PREMIUM_API_FAILED"},
		{"config", `{"http_status":422,"message":"Failed to retrieve subscription information. Is it activated?"}`, "PREMIUM_SUBSCRIPTION_EXPIRED"},
		{"config", `{"http_status":422,"message":"other"}`, "PREMIUM_API_FAILED"},
		{"account_info", `{"http_status":403}`, "PREMIUM_AUTH_FAILED"},
		{"account_info", `{"http_status":429}`, "PREMIUM_RATE_LIMITED"},
		{"account_info", `{"http_status":501}`, "PREMIUM_CLIENT_UPDATE_REQUIRED"},
		{"account_info", `{"http_status":null}`, "PREMIUM_RESPONSE_INVALID"},
		{"account_info", `[]`, "PREMIUM_RESPONSE_INVALID"},
		{"revoke_config", `{"http_status":"200"}`, "PREMIUM_REQUEST_UNCERTAIN"},
		{"revoke_config", `{"http_status":503}`, "PREMIUM_REQUEST_UNCERTAIN"},
		{"config", `null`, "PREMIUM_REQUEST_UNCERTAIN"},
	} {
		out := gatewayResult(tc.operation, []byte(tc.body), "dummy")
		if out.Code != tc.code || out.Data != nil || out.PrivateKey != "" {
			t.Fatalf("%s: expected %s, got %s", tc.operation, tc.code, out.Code)
		}
	}
	if out := gatewayResult("revoke_config", []byte(`{"http_status":404,"message":"sensitive"}`), ""); out.Code != "OK" || string(out.Data) != "{}" {
		t.Fatal("already removed device should trigger a fresh list check")
	}
}

func TestRevokeHTTPResults(t *testing.T) {
	for _, tc := range []struct {
		status     int
		body, code string
	}{
		{200, "", "OK"},
		{204, "", "OK"},
		{404, "sensitive", "OK"},
		{200, "malformed", "PREMIUM_REQUEST_UNCERTAIN"},
		{401, "sensitive", "PREMIUM_AUTH_FAILED"},
		{403, "sensitive", "PREMIUM_AUTH_FAILED"},
		{408, "sensitive", "PREMIUM_REQUEST_UNCERTAIN"},
		{409, "sensitive", "PREMIUM_API_CONFLICT"},
		{500, "sensitive", "PREMIUM_REQUEST_UNCERTAIN"},
	} {
		calls := 0
		client := &http.Client{Transport: roundTripFunc(func(req *http.Request) (*http.Response, error) {
			calls++
			req.Body.Close()
			return &http.Response{StatusCode: tc.status, Body: io.NopCloser(bytes.NewBufferString(tc.body)), Header: make(http.Header)}, nil
		})}
		out := exchange(syntheticRevoke(), client, gateway, gatewayKey)
		want := ""
		if tc.code == "OK" {
			want = "{}"
		}
		if calls != 1 || out.Code != tc.code || out.Status != tc.status || string(out.Data) != want || out.PrivateKey != "" {
			t.Fatalf("HTTP %d: unexpected result %s, calls %d", tc.status, out.Code, calls)
		}
	}
}
