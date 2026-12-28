package com.example.keycloak;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import org.jboss.logging.Logger;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserModel;
import org.keycloak.services.managers.AppAuthManager;
import org.keycloak.services.managers.AuthenticationManager;
import org.keycloak.services.resource.RealmResourceProvider;

import jakarta.ws.rs.*;
import jakarta.ws.rs.core.HttpHeaders;
import jakarta.ws.rs.core.MediaType;
import jakarta.ws.rs.core.Response;
import jakarta.ws.rs.core.UriInfo;
import jakarta.ws.rs.core.Context;

import java.time.Instant;
import java.util.HashMap;
import java.util.Map;

/**
 * Custom REST endpoint exposed at:
 *
 *   POST /realms/{realm}/scan-session/generate
 *
 * Richiede "Authorization: Bearer" di un utente che puo' leggere quel paziente e quello studio (verificato sui
 * microservizi proprietari col suo token e X-Context-Token / X-Active-Group). Utente scanner, client e durata massima
 * li decide il server (ScanSessionConfig).
 *
 * Request body (JSON):
 * {
 *   "patientId"    : "148414",
 *   "studyId"      : "31005",
 *   "expiresIn"    : 3600        // optional, seconds, capped by the server
 * }
 *
 * Response (JSON):
 * {
 *   "actionTokenUrl": "https://keycloak/realms/.../login-actions/action-token?key=..."
 * }
 *
 * The viewer app opens that URL in a browser / webview. Keycloak validates
 * the signed JWT and hands off to ScanActionTokenHandler.
 */
public class ScanSessionResourceProvider implements RealmResourceProvider {

    private static final Logger LOG = Logger.getLogger(ScanSessionResourceProvider.class);

    private static final ScanSessionConfig CONFIG = ScanSessionConfig.fromEnv();

    private final KeycloakSession session;

    public ScanSessionResourceProvider(KeycloakSession session) {
        this.session = session;
    }

    @Override
    public Object getResource() {
        return this; // "this" is the JAX-RS resource
    }

    @Override
    public void close() { /* nothing to close */ }

    // ── REST endpoint ──────────────────────────────────────────────────────

    @POST
    @Path("generate")
    @Consumes(MediaType.APPLICATION_JSON)
    @Produces(MediaType.APPLICATION_JSON)
    public Response generate(@Context UriInfo uriInfo, GenerateRequest req) {

        RealmModel realm = session.getContext().getRealm();

        // ── 1. Chi chiama deve essere un utente autenticato, non un paziente ─
        AuthenticationManager.AuthResult auth =
                new AppAuthManager.BearerTokenAuthenticator(session).authenticate();
        if (auth == null) {
            return error(Response.Status.UNAUTHORIZED, "Authentication required");
        }
        // Una sessione aperta da un QR non puo' generare altri QR.
        if (auth.getToken().getOtherClaims().containsKey("patientId")) {
            return error(Response.Status.FORBIDDEN, "Not allowed for a patient session");
        }

        if (req == null) {
            return error(Response.Status.BAD_REQUEST, "Request body is required");
        }
        if (!ScanSessionConfig.isFhirId(req.patientId)) {
            return error(Response.Status.BAD_REQUEST, "patientId is required");
        }
        if (!ScanSessionConfig.isFhirId(req.studyId)) {
            return error(Response.Status.BAD_REQUEST, "studyId is required");
        }

        // ── 2. Utente scanner (deciso dal server) e accesso di chi chiama ───
        UserModel scannerUser = ScannerUser.resolve(session, realm, CONFIG);
        if (scannerUser == null) {
            LOG.error("Scan-session: utente scanner assente, disabilitato o con ruoli di amministrazione: "
                    + "eseguire setup/10-keycloak/add-scan-session-user.py");
            return error(Response.Status.SERVICE_UNAVAILABLE, "Scan session is not configured");
        }
        if (scannerUser.getId().equals(auth.getUser().getId())) {
            return error(Response.Status.FORBIDDEN, "Not allowed for a patient session");
        }
        Response denied = checkAccess(CONFIG.patientUrl(), req.patientId);
        if (denied == null) {
            denied = checkAccess(CONFIG.studyUrl(), req.studyId);
        }
        if (denied != null) {
            LOG.warnf("Scan-session negata: userId=%s patientId=%s studyId=%s esito=%d",
                    auth.getUser().getId(), req.patientId, req.studyId, denied.getStatus());
            return denied;
        }

        // ── 3. Check for existing stable token ────────────────────────────
        String attrKey = "scan_token_" + req.patientId + "_" + req.studyId;
        if (req.force == null || !req.force) {
            String existingAttr = scannerUser.getFirstAttribute(attrKey);
            if (existingAttr != null && existingAttr.contains("::")) {
                String[] parts = existingAttr.split("::");
                if (parts.length == 2) {
                    try {
                        String url = parts[0];
                        long expiry = Long.parseLong(parts[1]);
                        long now = Instant.now().getEpochSecond();
                        
                        // If it's still valid with at least 60s grace, return the cached one
                        if (expiry > (now + 60)) {
                            LOG.infof("Returning existing stable token for patientId=%s studyId=%s", req.patientId, req.studyId);
                            return Response.ok(Map.of(
                                    "actionTokenUrl", url,
                                    "expiresIn",      (int)(expiry - now)
                            ))
                            .header("Access-Control-Allow-Origin", "*")
                            .header("Access-Control-Allow-Methods", "POST, OPTIONS")
                            .header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Context-Token, X-Active-Group")
                            .build();
                        }
                    } catch (NumberFormatException e) {
                        LOG.warnf("Malformed stable token attribute for patientId=%s: %s", req.patientId, existingAttr);
                    }
                }
            }
        }

        // ── 4. Build and sign the action token ────────────────────────────
        int expiresIn = CONFIG.expirySecs(req.expiresIn);

        int absoluteExpiry = (int) Instant.now().getEpochSecond() + expiresIn;

        ScanActionToken actionToken = new ScanActionToken(
                scannerUser.getId(),
                absoluteExpiry,
                req.patientId,
                req.studyId,
                req.redirectUri,
                req.state
        );

        // Logic to find the public hostname
        String publicBaseUrl = System.getenv("KC_HOSTNAME_URL");
        if (publicBaseUrl == null || publicBaseUrl.isBlank()) {
            publicBaseUrl = session.getContext().getUri().getBaseUri().toString();
        }
        if (publicBaseUrl.endsWith("/")) {
            publicBaseUrl = publicBaseUrl.substring(0, publicBaseUrl.length() - 1);
        }

        String realmBaseUrl = publicBaseUrl + "/realms/" + realm.getName();
        
        // MANUALLY set issuer and audience to match Keycloak's logical name
        actionToken.issuer(realmBaseUrl);
        actionToken.audience(realmBaseUrl);

        // ── 5. Build the action-token URL ─────────────────────────────────
        String clientId = CONFIG.clientId();

        // Set the client ID so the token is redeemable by this client
        actionToken.issuedFor(clientId);

        // serialize() signs the JWT with the realm's active key pair.
        String tokenString = actionToken.serialize(session, realm, uriInfo);

        String actionTokenUrl = realmBaseUrl + "/login-actions/action-token"
                + "?key=" + tokenString
                + "&client_id=" + clientId;

        // ── 6. Save stable token to user attributes ───────────────────────
        scannerUser.setAttribute(attrKey, java.util.List.of(actionTokenUrl + "::" + absoluteExpiry));

        LOG.infof("Generated new stable scan action token: userId=%s patientId=%s studyId=%s expiresIn=%ds force=%b",
                  auth.getUser().getId(), req.patientId, req.studyId, expiresIn, req.force);

        return Response.ok(Map.of(
                "actionTokenUrl", actionTokenUrl,
                "expiresIn",      expiresIn
        ))
        .header("Access-Control-Allow-Origin", "*")
        .header("Access-Control-Allow-Methods", "POST, OPTIONS")
        .header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Context-Token, X-Active-Group")
        .build();
    }

    @OPTIONS
    @Path("{any:.*}")
    public Response preflight() {
        return Response.ok()
                .header("Access-Control-Allow-Origin", "*")
                .header("Access-Control-Allow-Methods", "POST, OPTIONS")
                .header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Context-Token, X-Active-Group")
                .header("Access-Control-Max-Age", "86400")
                .build();
    }

    // ── Helpers ────────────────────────────────────────────────────────────

    /** null = accesso consentito. */
    private Response checkAccess(String baseUrl, String id) {
        HttpHeaders in = session.getContext().getRequestHeaders();
        Map<String, String> headers = new HashMap<>();
        for (String name : new String[] {"Authorization", "X-Context-Token", "X-Active-Group"}) {
            headers.put(name, in.getHeaderString(name));
        }
        return switch (CallerAccess.canRead(baseUrl, id, headers)) {
            case ALLOWED -> null;
            case DENIED -> error(Response.Status.FORBIDDEN, "Not allowed for this patient or study");
            case UNAVAILABLE -> error(Response.Status.SERVICE_UNAVAILABLE, "Access check not available");
        };
    }

    private Response error(Response.Status status, String message) {
        return Response.status(status)
                       .type(MediaType.APPLICATION_JSON)
                       .header("Access-Control-Allow-Origin", "*")
                       .entity(Map.of("error", message))
                       .build();
    }

    // ── Request DTO ────────────────────────────────────────────────────────

    /**
     * JSON body for POST /scan-session/generate.
     * Utente scanner e client li decide il server: se una dashboard precedente li manda, si ignorano.
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class GenerateRequest {
        public String  patientId;
        public String  studyId;
        public Integer expiresIn;   // seconds, optional
        public String  redirectUri; // optional
        public String  state;       // optional
        public Boolean force;       // optional
    }
}
