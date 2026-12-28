package com.example.keycloak;

import org.jboss.logging.Logger;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Map;

/**
 * Chi genera il QR deve poter leggere quel paziente e quello studio. La regola non e' riscritta qui: si rilegge la
 * risorsa dal microservizio proprietario col token e il contesto di chi chiama. Qualunque dubbio = accesso negato.
 */
final class CallerAccess {

    enum Outcome { ALLOWED, DENIED, UNAVAILABLE }

    private static final Logger LOG = Logger.getLogger(CallerAccess.class);

    private static final HttpClient HTTP = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .followRedirects(HttpClient.Redirect.NEVER)
            .connectTimeout(Duration.ofSeconds(3))
            .build();

    private CallerAccess() {
    }

    static Outcome canRead(String baseUrl, String id, Map<String, String> headers) {
        if (!ScanSessionConfig.isFhirId(id)) {
            return Outcome.DENIED;
        }
        HttpRequest.Builder request = HttpRequest.newBuilder(URI.create(baseUrl + "/" + id))
                .timeout(Duration.ofSeconds(10)).header("Accept", "application/fhir+json, application/json").GET();
        headers.forEach((name, value) -> {
            if (value != null && !value.isBlank()) {
                request.header(name, value);
            }
        });
        try {
            int status = HTTP.send(request.build(), HttpResponse.BodyHandlers.discarding()).statusCode();
            LOG.infof("Scan-session: controllo accesso %s/%s esito=%d", baseUrl, id, status);
            return outcomeOf(status);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return Outcome.UNAVAILABLE;
        } catch (Exception e) {
            LOG.warnf("Scan-session: controllo accesso non riuscito su %s: %s", baseUrl, e.getClass().getSimpleName());
            return Outcome.UNAVAILABLE;
        }
    }

    static Outcome outcomeOf(int status) {
        if (status == 200) {
            return Outcome.ALLOWED;
        }
        return status >= 400 && status < 500 ? Outcome.DENIED : Outcome.UNAVAILABLE;
    }
}
