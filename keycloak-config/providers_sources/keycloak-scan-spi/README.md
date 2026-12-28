# keycloak-scan-spi

Keycloak SPI that enables **scan-session authentication** for third-party viewer apps.

A coordinator backend generates a signed, short-lived **action token** containing
`patientId` and `studyId`. A viewer app presents that token to Keycloak, which
authenticates it and issues a bearer JWT scoped to those two claims only.
Each scan is its own isolated Keycloak session.

---

## Components

| Class | Role |
|---|---|
| `ScanActionToken` | JWT data model (signed by Keycloak's realm key) |
| `ScanActionTokenHandler` | Validates the action token, stamps session notes, completes login |
| `ScanClaimsMapper` | Injects `patientId` / `studyId` into the bearer JWT |
| `ScanSessionResourceProvider` | REST endpoint — `POST /realms/{realm}/scan-session/generate` |
| `ScanSessionResourceProviderFactory` | Registers the REST resource with Keycloak |

---

## Build

Requires Java 17+ and Maven 3.8+. Match `keycloak.version` in `pom.xml` to your server.

```bash
mvn clean package -DskipTests
# → target/keycloak-scan-spi-1.0.0.jar
```

---

## Deploy

### Docker (recommended)

```bash
docker build -t my-keycloak-with-scan-spi .
```

### Existing Keycloak instance

```bash
cp target/keycloak-scan-spi-1.0.0.jar /opt/keycloak/providers/
/opt/keycloak/bin/kc.sh build   # re-augment; then restart
```

---

## Keycloak configuration (one-time setup)

### 1. Create the scanner service user

```bash
KC_URL=... REALM=pascale ADMIN_USER=... ADMIN_PASS=... \
  python3 irccs-docker/setup/10-keycloak/add-scan-session-user.py --dry-run   # then without --dry-run
```

Idempotent. It creates `scanner-svc@pascale.invalid` with only the `irccs/scanner` client role, the technical group
`/scanner-qr` (capability `internal:confirm:crf`, needed for the final diary submission) and the permission on
`/api/patient-interview/v1/*`. The session ends up in the patient's hands: never give this user other roles, and never
link `/scanner-qr` to studies, patients or centres. A user with administration roles is refused (`503`).

The server picks user, client and maximum duration; the request cannot. Environment variables of the Keycloak container:

| Variable | Default |
|---|---|
| `SCAN_SESSION_SCANNER_USERNAME` | `scanner-svc@pascale.invalid` |
| `SCAN_SESSION_CLIENT_ID` | `irccs` |
| `SCAN_SESSION_MAX_EXPIRES_SECONDS` | `3600` |
| `SCAN_SESSION_PATIENT_URL` | `http://irccs-anagrafica-pazienti:8080/fhir/Patient` |
| `SCAN_SESSION_STUDY_URL` | `http://irccs-studio-clinico:8080/fhir/ResearchStudy` |

### 2. Create the `scanner-client` OIDC client

- Client ID: `scanner-client`
- Client authentication: **OFF** (public client — the viewer app is a browser/native app)
- Valid redirect URIs: the viewer app's callback URL
- **Standard Flow**: enabled
- **Direct Access Grants**: disabled (not needed)

### 3. Create the `scan` client scope

Clients → Client Scopes → Create client scope
- Name: `scan`
- Type: Optional
- In **Mappers** tab → Add mapper → From mapper list → **Scan Claims (patientId / studyId)**

Assign this scope to `scanner-client`:
Clients → scanner-client → Client Scopes → Add client scope → `scan` (set as Default)

### 4. Remove unwanted standard scopes from scanner-client

Clients → scanner-client → Client Scopes:
- Remove `profile`, `email`, `address`, `phone`, `roles` from *Assigned Default Scopes*
- Keep only `openid` and `scan`

This ensures the bearer JWT contains **only** `{ patientId, studyId, sub, iss, exp, aud }`.

---

## Usage

### Step 1 — Generate a scan action token

The caller sends their own login token and active context. They must be able to read both the patient and the study.

```bash
curl -s -X POST "https://keycloak/realms/myrealm/scan-session/generate" \
  -H "Authorization: Bearer $USER_TOKEN" \
  -H "X-Context-Token: $CONTEXT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"patientId": "PAT-001", "studyId": "STUDY-001", "expiresIn": 3600}'
```

Response:
```json
{
  "actionTokenUrl": "https://keycloak/realms/myrealm/login-actions/action-token?key=eyJ...&client_id=scanner-client",
  "expiresIn": 3600
}
```

### Step 2 — Viewer app opens the actionTokenUrl

The viewer opens the URL in a browser / webview. Keycloak:
1. Verifies the JWT signature and expiry
2. Calls `ScanActionTokenHandler` — stamps session notes, completes login
3. Redirects back to the viewer's `redirect_uri` with an auth `code`

### Step 3 — Viewer exchanges code for bearer JWT

```bash
curl -s -X POST \
  "https://keycloak/realms/myrealm/protocol/openid-connect/token" \
  -d "grant_type=authorization_code" \
  -d "client_id=scanner-client" \
  -d "code=AUTH_CODE_FROM_REDIRECT" \
  -d "redirect_uri=https://viewer.example.com/callback"
```

The resulting JWT payload:
```json
{
  "iss":       "https://keycloak/realms/myrealm",
  "sub":       "scanner-service-user-id",
  "aud":       "scanner-client",
  "exp":       1712345678,
  "patientId": "PAT-001",
  "studyId":   "1.2.840.10008.5.1.4.1.1.4.20240101"
}
```

### Step 4 — Viewer uses the bearer token for API calls

```bash
curl -H "Authorization: Bearer <access_token>" \
     "https://scan-api.example.com/dicom/study/PAT-001"
```

Your resource server validates the JWT and reads `patientId` / `studyId` from claims.

---

## Frontend integration

The React dashboard (`irccs-react-dashboard`) calls `POST {ms-host}/scan-session/generate`
when opening a patient page. The request body is built from runtime config
(`window.APP_CONFIG` in `httpd-config/config.js`, fallback `import.meta.env`,
fallback hardcoded dev defaults in `src/fhir/config.ts`):

| Body field      | Config key                          | Note |
|-----------------|-------------------------------------|------|
| `scannerUserId` | `VITE_SCAN_SESSION_SCANNER_USER_ID` | Ignored by the server. Still sent only for environments with the old jar; do not set it. |
| `clientId`      | `VITE_SCAN_SESSION_CLIENT_ID`       | Ignored by the server (see step 1). |
| `redirectUri`   | `VITE_SCAN_SESSION_REDIRECT_URI`    | Viewer callback URL. |
| `expiresIn`     | `VITE_SCAN_SESSION_EXPIRES_IN`      | Token TTL seconds, capped by `SCAN_SESSION_MAX_EXPIRES_SECONDS`. |
| `state`         | `VITE_SCAN_SESSION_STATE`           | Default `scan-session`. |

**Per environment** set these in the deployed `config.js`:
- prod: `irccs-docker/httpd-config/config-prod.js`
- local: `pascale-local/httpd-config/config-local.js`

---

## Troubleshooting

| Status | Meaning |
|---|---|
| `401` | No valid login token in `Authorization` |
| `403` | Caller cannot read the patient or the study in the active context, or is itself a patient session |
| `503` `Scan session is not configured` | Scanner user missing, disabled or with administration roles: run the script of step 1 |
| `503` (other) | Patient registry or clinical study service unreachable from Keycloak |

---

## Multiple concurrent scans

Each call to `/scan-session/generate` produces a **separate** signed action token.
Each token bootstraps its own independent Keycloak `UserSession`.
Sessions are isolated — different bearer tokens, different `session_state` values.
Concurrent scans for the same patient on different workstations work without interference.

---

## Security notes

- The action token URL is single-use (Keycloak invalidates it after first redemption).
- Set `expiresIn` to the minimum useful window (e.g. 300s if the viewer opens immediately).
- The scanner-client should have no roles, no profile/email scopes — bearer tokens are claim-minimal by design.
- The generate endpoint requires a logged-in user with access to the patient and the study.
- Tokens issued for any user other than the current scanner user are refused when opened.
- All tokens are RS256-signed by Keycloak's realm key. Rotation is handled by Keycloak automatically.
