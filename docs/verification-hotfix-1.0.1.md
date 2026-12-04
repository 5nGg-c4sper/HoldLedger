# HoldLedger 1.0.1 Verification

Verified on 2026-12-04.

## Reported symptom

The management console displayed a login failure even though the default credentials were correct.

## Root cause

Nginx resolved `api:8000` once at startup and cached the API container IP. When the API container
was later recreated and received a different address, Nginx continued connecting to the stale IP
and returned:

```text
502 Bad Gateway
connect() failed (111: Connection refused)
```

The backend login endpoint itself returned `200`, confirming that the credentials and demo tenant
were valid.

## Fix

`frontend/nginx.conf` now uses Docker's embedded DNS resolver and a variable upstream:

```nginx
resolver 127.0.0.11 valid=10s ipv6=off;
set $api_upstream http://api:8000;
proxy_pass $api_upstream;
```

Nginx refreshes the Docker service address without requiring the frontend container to restart.
A regression test verifies that the dynamic resolver configuration remains in place.

## Verification

| Check | Result |
|---|---|
| API `/api/v1/auth/login` | HTTP 200 |
| Management same-origin login through Nginx | HTTP 200 |
| Demo tenant and `TENANT_ADMIN` membership | Present |
| API container recreated while frontend remained running | Login remained HTTP 200 |
| Browser login from `http://localhost:8080` | Entered workspace |
| Browser console | Only expected anonymous refresh `401` before login |
| Non-integration tests | 32 passed |

The deployed fix raises the release version to `1.0.1`.
