# Premium helper: build and provenance

`premium-api` is an independent V-Deck component written in Go using its standard
library. It is a separate process, not a VPN daemon. Its component version is
independent of the plugin version. No Go installation is required on Steam Deck.

Build using the Go version pinned in `backend/versions.json`:

```sh
cd backend/premium
go test ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -buildvcs=false -trimpath -ldflags='-s -w' -o ../../bin/premium-api .
```

The test suite uses synthetic inputs, mocked transports and a loopback TLS server.
It needs no subscription or provider connection. Keep production credentials out
of fixtures. Keep TLS verification enabled and avoid logging payloads.

## Premium account operations in helper 0.2.0

The Python caller reads subscription and device data through
[`account_info`](https://github.com/amnezia-vpn/amnezia-client/blob/c71e65d9cd04cbfcd58de4f3df22d63808996c63/client/core/controllers/api/subscriptionController.cpp#L765-L789).
After confirmation it can send one
[`revoke_config`](https://github.com/amnezia-vpn/amnezia-client/blob/c71e65d9cd04cbfcd58de4f3df22d63808996c63/client/core/controllers/api/subscriptionController.cpp#L516-L549)
for a specific installation UUID and server country. Empty success responses
and 404 require a fresh device list before the caller can confirm removal.

The helper checks the encrypted
[`http_status`](https://github.com/amnezia-vpn/amnezia-client/blob/c71e65d9cd04cbfcd58de4f3df22d63808996c63/client/core/utils/api/apiUtils.cpp#L117-L181)
as well as the transport status. For `config` and `revoke_config`, fallback is
limited to connection failures before a request could reach the gateway. If
the outcome is uncertain, refresh account information before any new action.

The original wire-format reference is the public
[Amnezia client source](https://github.com/amnezia-vpn/amnezia-client/tree/7d4f3e0f5090b74903609179653d1f669d2ad08a).
No client source is copied or linked into this helper. V-Deck is not an official
Amnezia application and does not claim a guaranteed third-party API contract.
Original helper code follows the repository license; preserve the Go notice in
`licenses/Go-BSD-3-Clause.txt`. See `THIRD_PARTY_NOTICES.md` for bundled components.
