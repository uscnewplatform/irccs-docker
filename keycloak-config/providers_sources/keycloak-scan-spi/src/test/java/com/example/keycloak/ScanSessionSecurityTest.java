package com.example.keycloak;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;
import org.keycloak.models.ClientModel;
import org.keycloak.models.RealmModel;
import org.keycloak.models.RoleModel;
import org.keycloak.models.UserModel;

import java.lang.reflect.Proxy;
import java.net.InetSocketAddress;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.BiFunction;

import static org.junit.jupiter.api.Assertions.*;

class ScanSessionSecurityTest {

    private static final ScanSessionConfig CONFIG = ScanSessionConfig.from(Map.of());

    @Test
    void duration_is_capped() {
        assertEquals(3600, CONFIG.expirySecs(null));
        assertEquals(3600, CONFIG.expirySecs(-1));
        assertEquals(3600, CONFIG.expirySecs(Integer.MAX_VALUE));
        assertEquals(600, CONFIG.expirySecs(600));
        assertEquals(3600, ScanSessionConfig.from(Map.of("SCAN_SESSION_MAX_EXPIRES_SECONDS", "x")).maxExpirySecs());
        assertEquals(900, ScanSessionConfig.from(Map.of("SCAN_SESSION_MAX_EXPIRES_SECONDS", "900")).expirySecs(3600));
    }

    @Test
    void only_fhir_ids_reach_the_url() {
        assertTrue(ScanSessionConfig.isFhirId("148414"));
        assertTrue(ScanSessionConfig.isFhirId("a1b2-c3.d4"));
        for (String bad : new String[] {null, "", "..", ".", "1/../2", "1?x=1", "1#", "a::b", "a b", "x".repeat(65)}) {
            assertFalse(ScanSessionConfig.isFhirId(bad), String.valueOf(bad));
        }
    }

    @Test
    void only_200_allows() {
        assertEquals(CallerAccess.Outcome.ALLOWED, CallerAccess.outcomeOf(200));
        for (int s : new int[] {400, 401, 403, 404, 410}) {
            assertEquals(CallerAccess.Outcome.DENIED, CallerAccess.outcomeOf(s));
        }
        for (int s : new int[] {204, 302, 500, 503}) {
            assertEquals(CallerAccess.Outcome.UNAVAILABLE, CallerAccess.outcomeOf(s));
        }
    }

    @Test
    void forwards_the_caller_context_and_fails_closed() throws Exception {
        AtomicReference<String> seen = new AtomicReference<>();
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/Patient", ex -> {
            seen.set(ex.getRequestURI() + "|" + ex.getRequestHeaders().getFirst("Authorization") + "|"
                    + ex.getRequestHeaders().getFirst("X-Context-Token"));
            ex.sendResponseHeaders(ex.getRequestURI().getPath().endsWith("/42") ? 200 : 403, -1);
            ex.close();
        });
        server.start();
        String base = "http://127.0.0.1:" + server.getAddress().getPort() + "/Patient";
        Map<String, String> headers = Map.of("Authorization", "Bearer t", "X-Context-Token", "c", "X-Active-Group", "");
        try {
            assertEquals(CallerAccess.Outcome.ALLOWED, CallerAccess.canRead(base, "42", headers));
            assertEquals("/Patient/42|Bearer t|c", seen.get());
            assertEquals(CallerAccess.Outcome.DENIED, CallerAccess.canRead(base, "43", headers));
            seen.set(null);
            assertEquals(CallerAccess.Outcome.DENIED, CallerAccess.canRead(base, "42/../42", headers));
            assertNull(seen.get());
        } finally {
            server.stop(0);
        }
        assertEquals(CallerAccess.Outcome.UNAVAILABLE, CallerAccess.canRead(base, "42", headers));
    }

    @Test
    void admin_accounts_are_never_the_scanner() {
        assertTrue(privilegedWith("realm:admin"));
        assertTrue(privilegedWith("irccs:admin"));
        assertTrue(privilegedWith("realm-management:realm-admin"));
        assertTrue(privilegedWith("realm-management:impersonation"));
        assertFalse(privilegedWith("irccs:scanner", "realm-management:view-realm"));
        assertFalse(privilegedWith());
    }

    private static boolean privilegedWith(String... roles) {
        Set<String> held = Set.of(roles);
        UserModel user = stub(UserModel.class, (m, a) -> m.equals("hasRole") ? held.contains(((RoleModel) a[0]).getName()) : null);
        RealmModel realm = stub(RealmModel.class, (m, a) -> switch (m) {
            case "getRole" -> role("realm:" + a[0]);
            case "getClientByClientId" -> stub(ClientModel.class, (n, b) -> n.equals("getRole") ? role(a[0] + ":" + b[0]) : null);
            default -> null;
        });
        return ScannerUser.isPrivileged(realm, user, CONFIG);
    }

    private static RoleModel role(String name) {
        return stub(RoleModel.class, (m, a) -> m.equals("getName") ? name : null);
    }

    @SuppressWarnings("unchecked")
    private static <T> T stub(Class<T> type, BiFunction<String, Object[], Object> answer) {
        return (T) Proxy.newProxyInstance(type.getClassLoader(), new Class<?>[] {type},
                (p, m, a) -> answer.apply(m.getName(), a));
    }
}
