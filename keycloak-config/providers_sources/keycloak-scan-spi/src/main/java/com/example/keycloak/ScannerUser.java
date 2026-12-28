package com.example.keycloak;

import org.keycloak.models.ClientModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.RoleModel;
import org.keycloak.models.UserModel;

import java.util.List;

/**
 * L'unico utente con cui si apre una scan-session: lo sceglie il server, mai la richiesta. La sessione finisce in mano al
 * paziente, quindi un utente con poteri di amministrazione viene rifiutato anche se configurato per errore.
 */
final class ScannerUser {

    private static final List<String> FORBIDDEN_REALM_MANAGEMENT = List.of("realm-admin", "manage-realm", "manage-users",
            "manage-clients", "manage-authorization", "manage-identity-providers", "impersonation", "create-client");

    private ScannerUser() {
    }

    /** L'utente scanner, o null se manca, e' disabilitato o ha ruoli di amministrazione. */
    static UserModel resolve(KeycloakSession session, RealmModel realm, ScanSessionConfig config) {
        UserModel user = session.users().getUserByUsername(realm, config.scannerUsername());
        if (user == null || !user.isEnabled() || isPrivileged(realm, user, config)) {
            return null;
        }
        return user;
    }

    /** hasRole considera anche ruoli composti e ruoli ereditati dai gruppi. */
    static boolean isPrivileged(RealmModel realm, UserModel user, ScanSessionConfig config) {
        if (has(user, realm.getRole("admin"))) {
            return true;
        }
        ClientModel app = realm.getClientByClientId(config.clientId());
        if (app != null && has(user, app.getRole("admin"))) {
            return true;
        }
        ClientModel management = realm.getClientByClientId("realm-management");
        return management != null
                && FORBIDDEN_REALM_MANAGEMENT.stream().anyMatch(name -> has(user, management.getRole(name)));
    }

    private static boolean has(UserModel user, RoleModel role) {
        return role != null && user.hasRole(role);
    }
}
