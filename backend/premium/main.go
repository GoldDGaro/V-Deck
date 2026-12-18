// V-Deck's independent implementation of the Amnezia gateway wire format.
// Secrets travel on stdin/stdout pipes, never arguments, environment or stderr.
package main

import (
	"bytes"
	"context"
	"crypto/aes"
	"crypto/cipher"
	"crypto/ecdh"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"errors"
	"io"
	"net/http"
	"os"
	"regexp"
	"strings"
	"time"
)

const maxBytes = 4 << 20
const gateway = "https://gw.amnezia.org/v1/"

// Public encryption key extracted from an Authenticode-verified AmneziaVPN
// release signed by Privacy Technologies OU. This is NOT a subscription key.
const gatewayKey = `-----BEGIN PUBLIC KEY-----
MIICIjANBgkqhkiG9w0BAQEFAAOCAg8AMIICCgKCAgEAj5mxl/4DL3Sk89ntxs5G
X3JawGQWIoq6rvNkOzNGuNgedNS2+pi6hZl3Izl1Io9om4KiUlMT6mgLO1hTr9q+
s7CYhlvroFA7ErucF+9L+7FCt0Igi0kIK/R2/vxd/2HaUrorn/aSvvutkYwbfxqW
SwtzE+RuBeDWGvEt937OW0oqYONPYv9E4T56Dz/EZ6v2t8ejAnKLbGD/GocMmipK
7etFSiSMAB2RmaztqTq4NleBepfO80XpYlW9pCSXuHcE8wxHczkzxsbyMAMsG/K3
vUQY6qPtohqqzSSBwa/8u2ptNHBeor7l7DdYXeR/Nqcc4z92VUkZ5lOVR4evkS5V
/wQqp5tnOJEj3NjUhEhXFoNEapbZd1bh6iQoUk7jC1TdvKJ/nPKGZAsHRpr0rNKz
fx/N/Oo6lr2yh/+ps6VxTkbPmB6E85WOO3UvjImZUY0XQdBjWle/4iJLdEC77Nr0
jXhdgeypucy6jkB6iBHMeVMlrNMEV7UxoBR/cCNx55zu/8sml5ByiDvCDT7sRomN
NgVt5S/FaVjYuzFUifJ12ToChXFgESKFmuso7WluEaWvMIGREdrMrKQKHfYLOzWF
2B5ZJDqw4o03fU4J/6rw61M1b+rjVpXMjPnzc2A+RgcjTvXv955gfZkwe4lt5wk/
3j8zMVo3+zLrMTAaEeIUM0UCAwEAAQ==
-----END PUBLIC KEY-----`

type request struct {
	Operation string         `json:"operation"`
	Payload   map[string]any `json:"payload"`
}
type result struct {
	Code       string          `json:"code"`
	Status     int             `json:"status,omitempty"`
	Data       json.RawMessage `json:"data,omitempty"`
	PrivateKey string          `json:"private_key,omitempty"`
	Attempts   []attempt       `json:"attempts,omitempty"`
}

func encrypt(data, key, iv []byte) ([]byte, error) {
	block, err := aes.NewCipher(key)
	if err != nil || len(iv) < aes.BlockSize {
		return nil, errors.New("encryption")
	}
	pad := aes.BlockSize - len(data)%aes.BlockSize
	plain := append(append([]byte{}, data...), bytes.Repeat([]byte{byte(pad)}, pad)...)
	out := make([]byte, len(plain))
	cipher.NewCBCEncrypter(block, iv[:aes.BlockSize]).CryptBlocks(out, plain)
	return out, nil
}

func decrypt(data, key, iv []byte) ([]byte, error) {
	if len(data) == 0 || len(data)%aes.BlockSize != 0 || len(iv) < aes.BlockSize {
		return nil, errors.New("response")
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, errors.New("response")
	}
	out := make([]byte, len(data))
	cipher.NewCBCDecrypter(block, iv[:aes.BlockSize]).CryptBlocks(out, data)
	pad := int(out[len(out)-1])
	if pad < 1 || pad > aes.BlockSize || !bytes.Equal(out[len(out)-pad:], bytes.Repeat([]byte{byte(pad)}, pad)) {
		return nil, errors.New("response")
	}
	return out[:len(out)-pad], nil
}

func exchange(input request, client *http.Client, endpoint, publicPEM string) result {
	return exchangeWithFallback(input, client, endpoint, publicPEM, nil)
}

var installationID = regexp.MustCompile(`(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
var serverCode = regexp.MustCompile(`^[a-zA-Z0-9_-]{2,32}$`)

// The parent resolves a confirmation against a fresh account_info response.
// Never let an incomplete target request implicitly select the local client.
func validRevoke(payload map[string]any) bool {
	if len(payload) != 9 {
		return false
	}
	for _, k := range []string{"os_version", "app_version", "cli_name", "app_language", "service_type", "user_country_code"} {
		v, ok := payload[k].(string)
		if !ok || strings.TrimSpace(v) == "" || len(v) > 128 {
			return false
		}
	}
	id, _ := payload["installation_uuid"].(string)
	country, _ := payload["server_country_code"].(string)
	auth, _ := payload["auth_data"].(map[string]any)
	apiKey, _ := auth["api_key"].(string)
	return installationID.MatchString(id) && id != "00000000-0000-0000-0000-000000000000" &&
		serverCode.MatchString(country) && len(auth) == 1 && len(apiKey) >= 8 && len(apiKey) <= 4096
}

func validRequest(input request) bool {
	if input.Payload == nil {
		return false
	}
	switch input.Operation {
	case "services", "account_info", "config":
		return true
	case "revoke_config":
		return validRevoke(input.Payload)
	}
	return false
}

func exchangeWithFallback(input request, client *http.Client, endpoint, publicPEM string, find discovery) (output result) {
	if !validRequest(input) {
		return result{Code: "PREMIUM_REQUEST_INVALID"}
	}
	key, iv, salt := make([]byte, 32), make([]byte, 32), make([]byte, 8)
	for _, value := range [][]byte{key, iv, salt} {
		if _, err := rand.Read(value); err != nil {
			return result{Code: "PREMIUM_CRYPTO_FAILED"}
		}
	}
	private := ""
	if input.Operation == "config" {
		if input.Payload["service_protocol"] != "awg" {
			return result{Code: "PREMIUM_PROTOCOL_UNSUPPORTED"}
		}
		pair, err := ecdh.X25519().GenerateKey(rand.Reader)
		if err != nil {
			return result{Code: "PREMIUM_CRYPTO_FAILED"}
		}
		private = base64.StdEncoding.EncodeToString(pair.Bytes())
		input.Payload["public_key"] = base64.StdEncoding.EncodeToString(pair.PublicKey().Bytes())
	}
	block, _ := pem.Decode([]byte(publicPEM))
	if block == nil {
		return result{Code: "PREMIUM_CRYPTO_FAILED"}
	}
	parsed, err := x509.ParsePKIXPublicKey(block.Bytes)
	if err != nil {
		return result{Code: "PREMIUM_CRYPTO_FAILED"}
	}
	pub, ok := parsed.(*rsa.PublicKey)
	if !ok {
		return result{Code: "PREMIUM_CRYPTO_FAILED"}
	}
	keyJSON, _ := json.Marshal(map[string][]byte{"aes_key": key, "aes_iv": iv, "aes_salt": salt})
	wrapped, err := rsa.EncryptPKCS1v15(rand.Reader, pub, keyJSON)
	if err != nil {
		return result{Code: "PREMIUM_CRYPTO_FAILED"}
	}
	payload, err := json.Marshal(input.Payload)
	if err != nil {
		return result{Code: "PREMIUM_REQUEST_INVALID"}
	}
	encrypted, err := encrypt(payload, key, iv)
	if err != nil {
		return result{Code: "PREMIUM_CRYPTO_FAILED"}
	}
	body, _ := json.Marshal(map[string][]byte{"key_payload": wrapped, "api_payload": encrypted})
	req, err := http.NewRequest(http.MethodPost, endpoint+input.Operation, bytes.NewReader(body))
	if err != nil {
		return result{Code: "PREMIUM_REQUEST_INVALID"}
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "V-Deck/0.2.0")
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancel()
	req = req.WithContext(ctx)
	response, err, attempts := sendGateway(client, req, find)
	defer func() { output.Attempts = attempts }()
	if err != nil {
		for index := len(attempts) - 1; index >= 0; index-- {
			a := attempts[index]
			if a.Route == "catalogue" {
				continue
			}
			if mutating(input.Operation) && possiblySent(a) {
				return result{Code: "PREMIUM_REQUEST_UNCERTAIN"}
			}
			return result{Code: a.Code}
		}
		return result{Code: "PREMIUM_NETWORK_FAILED"}
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, maxBytes+1))
	if err != nil {
		code := classify(err, "RESPONSE_BODY")
		attempts[len(attempts)-1].Code = code
		if mutating(input.Operation) {
			code = "PREMIUM_REQUEST_UNCERTAIN"
		}
		return result{Code: code, Status: response.StatusCode}
	}
	if len(data) > maxBytes {
		attempts[len(attempts)-1].Code = "PREMIUM_RESPONSE_INVALID"
		return malformedResponse(input.Operation, response.StatusCode)
	}
	if response.StatusCode != http.StatusOK || (input.Operation == "revoke_config" && len(data) == 0) {
		return statusResult(input.Operation, response.StatusCode, "")
	}
	plain, err := decrypt(data, key, iv)
	if err != nil {
		return malformedResponse(input.Operation, response.StatusCode)
	}
	return gatewayResult(input.Operation, plain, private)
}

func malformedResponse(operation string, status int) result {
	if mutating(operation) {
		return result{Code: "PREMIUM_REQUEST_UNCERTAIN", Status: status}
	}
	return result{Code: "PREMIUM_RESPONSE_INVALID", Status: status}
}

// Amnezia can return a gateway error *inside* an encrypted HTTP 200.
// Never release a generated private key or arbitrary error message on failure.
func gatewayResult(operation string, plain []byte, private string) result {
	var body struct {
		Status       *int            `json:"http_status"`
		Message      string          `json:"message"`
		CaptchaID    json.RawMessage `json:"captcha_id"`
		CaptchaImage json.RawMessage `json:"captcha_image"`
	}
	status := http.StatusOK
	body.Status = &status
	if operation == "services" && bytes.HasPrefix(bytes.TrimSpace(plain), []byte("[")) && json.Valid(plain) {
		return result{Code: "OK", Status: http.StatusOK, Data: plain}
	}
	if !bytes.HasPrefix(bytes.TrimSpace(plain), []byte("{")) || json.Unmarshal(plain, &body) != nil ||
		body.Status == nil || status < 100 || status > 599 {
		return malformedResponse(operation, http.StatusOK)
	}
	if status == 402 {
		message := strings.ToLower(body.Message)
		if body.CaptchaID != nil || body.CaptchaImage != nil || strings.Contains(message, "captcha") || strings.Contains(message, "rate_limit_exceeded") {
			return result{Code: "PREMIUM_API_FAILED", Status: status}
		}
	}
	if status != http.StatusOK || operation == "revoke_config" {
		return statusResult(operation, status, strings.TrimSpace(body.Message))
	}
	return result{Code: "OK", Status: status, Data: plain, PrivateKey: private}
}

func statusResult(operation string, status int, message string) result {
	// A missing configuration is already unlinked. The caller checks the
	// refreshed device list before reporting that a slot is available.
	if operation == "revoke_config" && (status == 200 || status == 204 || status == 404) {
		return result{Code: "OK", Status: status, Data: json.RawMessage("{}")}
	}
	code := "PREMIUM_API_FAILED"
	switch status {
	case 401, 403:
		code = "PREMIUM_AUTH_FAILED"
	case 402:
		code = "PREMIUM_SUBSCRIPTION_EXPIRED"
	case 409:
		code = "PREMIUM_API_CONFLICT"
		if operation == "config" && !strings.Contains(strings.ToLower(message), "trial subscription already used") {
			code = "PREMIUM_DEVICE_LIMIT"
		}
	case 422:
		if message == "Failed to retrieve subscription information. Is it activated?" {
			code = "PREMIUM_SUBSCRIPTION_EXPIRED"
		}
	case 429:
		code = "PREMIUM_RATE_LIMITED"
	case 451:
		code = "PREMIUM_REGION_RESTRICTED"
	case 501:
		code = "PREMIUM_CLIENT_UPDATE_REQUIRED"
	default:
		if mutating(operation) && (status == 408 || status >= 500) {
			code = "PREMIUM_REQUEST_UNCERTAIN"
		}
	}
	return result{Code: code, Status: status}
}

func main() {
	// No proxy inherited from Decky; no cross-host redirects; HTTPS verification
	// is mandatory, since the gateway's CBC envelope is not authenticated.
	client := newClient(12 * time.Second)
	inputBytes, err := io.ReadAll(io.LimitReader(os.Stdin, maxBytes+1))
	var input request
	output := result{Code: "PREMIUM_REQUEST_INVALID"}
	if err == nil && len(inputBytes) <= maxBytes && json.Unmarshal(inputBytes, &input) == nil {
		output = exchangeWithFallback(input, client, gateway, gatewayKey, discoverMirrors(newClient(4*time.Second), input, catalogueBases))
	}
	_ = json.NewEncoder(os.Stdout).Encode(output)
}
