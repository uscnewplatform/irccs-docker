package com.example.keycloak;

import java.util.Map;
import java.util.regex.Pattern;

/**
 * Configurazione lato server della scan-session, letta dall'ambiente del container Keycloak.
 * Nessuno di questi valori arriva dal browser. I default valgono per tutti gli ambienti dello stack.
 */
record ScanSessionConfig(String scannerUsername, String clientId, int maxExpirySecs,
                         String patientUrl, String studyUrl) {

    /** Id logico FHIR R4: esclude '/', '?', '#', quindi non puo' cambiare l'URL del controllo di accesso. */
    private static final Pattern FHIR_ID = Pattern.compile("[A-Za-z0-9\\-.]{1,64}");

    static ScanSessionConfig fromEnv() {
        return from(System.getenv());
    }

    static ScanSessionConfig from(Map<String, String> env) {
        return new ScanSessionConfig(
                value(env, "SCAN_SESSION_SCANNER_USERNAME", "scanner-svc@pascale.invalid"),
                value(env, "SCAN_SESSION_CLIENT_ID", "irccs"),
                positive(value(env, "SCAN_SESSION_MAX_EXPIRES_SECONDS", "3600")),
                value(env, "SCAN_SESSION_PATIENT_URL", "http://irccs-anagrafica-pazienti:8080/fhir/Patient"),
                value(env, "SCAN_SESSION_STUDY_URL", "http://irccs-studio-clinico:8080/fhir/ResearchStudy"));
    }

    static boolean isFhirId(String id) {
        return id != null && FHIR_ID.matcher(id).matches() && !id.equals(".") && !id.equals("..");
    }

    /** Durata richiesta, mai oltre il massimo; assente o non valida = massimo. */
    int expirySecs(Integer requested) {
        return requested == null || requested <= 0 ? maxExpirySecs : Math.min(requested, maxExpirySecs);
    }

    private static String value(Map<String, String> env, String key, String fallback) {
        String v = env.get(key);
        return v == null || v.isBlank() ? fallback : v.trim();
    }

    private static int positive(String v) {
        try {
            int n = Integer.parseInt(v);
            return n > 0 ? n : 3600;
        } catch (NumberFormatException e) {
            return 3600;
        }
    }
}
