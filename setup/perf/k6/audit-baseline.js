// Misura di riferimento delle prestazioni con l'audit trail (tappa 1 del modulo audit separato).
// Quattro scenari, ognuno con un percorso di audit diverso:
//   lettura  GET Patient/{id}          -> audit asincrono (consultazione dato sensibile)
//   ricerca  GET Observation?subject   -> audit asincrono (search)
//   update   PUT Observation/{id}      -> audit sincrono + lettura _history per il diff
//   critico  POST Consent              -> audit sincrono con blocco se fallisce
// Credenziali SOLO da variabili d'ambiente; mai stampate. I dati di prova non vengono cancellati.
import http from 'k6/http';
import { check, fail } from 'k6';

const BASE = __ENV.BASE_URL || 'http://pascale-local-httpd:80';
const DURATA = __ENV.PERF_DURATION || '3m';
const VU = parseInt(__ENV.PERF_VUS || '20', 10);
if (!(VU >= 4 && VU % 4 === 0)) {
  throw new Error(`PERF_VUS deve essere un multiplo di 4 (uno stesso numero per ognuno dei 4 scenari), ricevuto '${__ENV.PERF_VUS}'`);
}
const PATIENT_ID = __ENV.PATIENT_ID;

// PERF_EXECUTOR=vus (predefinito): utenti costanti, ciclo chiuso (chi risponde prima fa piu' richieste).
// PERF_EXECUTOR=rate: ritmo fisso per scenario (constant-arrival-rate), stesso carico in ogni modalita';
//   richieste/s da PERF_RATE_LETTURA, PERF_RATE_RICERCA, PERF_RATE_UPDATE, PERF_RATE_CRITICO.
//   Se dropped_iterations > 0 il ritmo non e' stato tenuto (utenti virtuali esauriti).
const EXECUTOR = __ENV.PERF_EXECUTOR || 'vus';
if (EXECUTOR !== 'vus' && EXECUTOR !== 'rate') {
  throw new Error(`PERF_EXECUTOR deve essere 'vus' o 'rate', ricevuto '${__ENV.PERF_EXECUTOR}'`);
}
const PRE_VU = parseInt(__ENV.PERF_RATE_PREALLOCATED_VUS || '10', 10);
const MAX_VU = parseInt(__ENV.PERF_RATE_MAX_VUS || '50', 10);

function rate(exec) {
  const v = parseFloat(__ENV[`PERF_RATE_${exec.toUpperCase()}`] || '');
  if (!(v > 0)) {
    throw new Error(`PERF_EXECUTOR=rate: serve PERF_RATE_${exec.toUpperCase()} (richieste/s, > 0)`);
  }
  return v;
}

function scenario(exec) {
  if (EXECUTOR === 'rate') {
    return {
      executor: 'constant-arrival-rate', rate: rate(exec), timeUnit: '1s', duration: DURATA,
      preAllocatedVUs: PRE_VU, maxVUs: MAX_VU, exec, tags: { scenario: exec },
    };
  }
  return { executor: 'constant-vus', vus: VU / 4, duration: DURATA, exec, tags: { scenario: exec } };
}

export const options = {
  scenarios: {
    lettura: scenario('lettura'),
    ricerca: scenario('ricerca'),
    update: scenario('update'),
    critico: scenario('critico'),
  },
  // Soglie solo informative: servono a far comparire nel riepilogo i tempi per scenario.
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{scenario:lettura}': ['p(95)<60000'],
    'http_req_duration{scenario:ricerca}': ['p(95)<60000'],
    'http_req_duration{scenario:update}': ['p(95)<60000'],
    'http_req_duration{scenario:critico}': ['p(95)<60000'],
    'http_reqs{scenario:lettura}': ['count>=0'],
    'http_reqs{scenario:ricerca}': ['count>=0'],
    'http_reqs{scenario:update}': ['count>=0'],
    'http_reqs{scenario:critico}': ['count>=0'],
    // a ritmo fisso: iterazioni non partite per mancanza di utenti virtuali (0 = ritmo tenuto)
    ...(EXECUTOR === 'rate' ? { dropped_iterations: ['count>=0'] } : {}),
  },
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

function headers(token) {
  const h = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/fhir+json' };
  if (__ENV.ACTIVE_GROUP) {
    // gruppo di lavoro: X-Active-Group per letture/update, X-Create-Scope per le creazioni
    h['X-Active-Group'] = __ENV.ACTIVE_GROUP;
    h['X-Create-Scope'] = __ENV.ACTIVE_GROUP;
  }
  return { headers: h };
}

function observation(id, status) {
  const o = {
    resourceType: 'Observation',
    status,
    code: { text: 'K6 Prova peso' },
    subject: { reference: `Patient/${PATIENT_ID}` },
    valueQuantity: { value: 70, unit: 'kg' },
  };
  if (id) {
    o.id = id;
  }
  return JSON.stringify(o);
}

// Login FUORI dalla misura: un solo login con password in setup(), token condiviso da tutti gli utenti virtuali
// (data). Un login per utente virtuale dentro la misura falsava i tempi: con constant-arrival-rate, quando le risposte
// rallentano k6 crea utenti nuovi e ognuno faceva un login con password (raffiche di login, 403/500).
// Rinnovo solo se la misura dura piu' del token: refresh_token (niente password), una volta per utente virtuale.
const MARGINE_MS = 30 * 1000;

function tokenDa(res, cosa) {
  if (res.status !== 200) {
    fail(`${cosa} fallito: HTTP ${res.status}`);
  }
  return {
    access: res.json('access_token'),
    refresh: res.json('refresh_token'),
    scade: Date.now() + Number(res.json('expires_in') || 0) * 1000,
  };
}

function login() {
  return tokenDa(http.post(`${BASE}/auth/users/token`,
    { grant_type: 'password', username: __ENV.K6_USER, password: __ENV.K6_PASSWORD },
    { tags: { scenario: 'login' } }), 'login');
}

function rinnova(t) {
  return tokenDa(http.post(`${BASE}/auth/users/token`,
    { grant_type: 'refresh_token', refresh_token: t.refresh },
    { tags: { scenario: 'login' } }), 'rinnovo del token');
}

// Token dell'utente virtuale: quello di setup() finche' e' valido, poi un rinnovo.
let tokenVu = null;
function token(data) {
  if (tokenVu === null) {
    tokenVu = data.token;
  }
  if (Date.now() > tokenVu.scade - MARGINE_MS) {
    tokenVu = rinnova(tokenVu);
  }
  return tokenVu.access;
}

export function setup() {
  if (!__ENV.K6_USER || !__ENV.K6_PASSWORD || !PATIENT_ID) {
    fail('servono K6_USER, K6_PASSWORD e PATIENT_ID');
  }
  // Il paziente accumula Consent a ogni misura: il numero di partenza va annotato con i risultati,
  // perche' misure con storie molto diverse non sono confrontabili.
  const t = login();
  const validita = Math.round((t.scade - Date.now()) / 1000);
  console.log(`Token preso in setup(): valido ${validita} s (oltre: un rinnovo per utente virtuale)`);
  const c = http.get(`${BASE}/Consent?patient=Patient/${PATIENT_ID}&_summary=count`, headers(t.access));
  console.log(`Consent del paziente ${PATIENT_ID} prima della misura: ${c.status === 200 ? c.json('total') : 'HTTP ' + c.status}`);
  return { token: t };
}

export function lettura(data) {
  const r = http.get(`${BASE}/Patient/${PATIENT_ID}`, headers(token(data)));
  check(r, { 'lettura 200': (x) => x.status === 200 });
}

export function ricerca(data) {
  const r = http.get(`${BASE}/Observation?subject=Patient/${PATIENT_ID}&_count=20`, headers(token(data)));
  check(r, { 'ricerca 200': (x) => x.status === 200 });
}

// Una Observation per utente virtuale: update concorrenti sulla stessa risorsa misurerebbero
// i conflitti di versione, non il costo dell'audit.
let mieObservation = null;

export function update(data) {
  if (mieObservation === null) {
    const created = http.post(`${BASE}/Observation`, observation(null, 'preliminary'), headers(token(data)));
    if (created.status !== 200 && created.status !== 201) {
      fail(`creazione Observation di prova fallita: HTTP ${created.status}`);
    }
    mieObservation = created.json('id');
  }
  const status = __ITER % 2 === 0 ? 'final' : 'preliminary';
  const r = http.put(`${BASE}/Observation/${mieObservation}`, observation(mieObservation, status), headers(token(data)));
  check(r, { 'update 2xx': (x) => x.status >= 200 && x.status < 300 });
  if (r.status >= 300) {
    console.warn(`update HTTP ${r.status}`);
  }
}

export function critico(data) {
  const consent = JSON.stringify({
    resourceType: 'Consent',
    status: 'active',
    scope: { coding: [{ system: 'http://terminology.hl7.org/CodeSystem/consentscope', code: 'research' }] },
    category: [{ coding: [{ system: 'http://terminology.hl7.org/CodeSystem/consentcategorycodes', code: 'research' }] }],
    patient: { reference: `Patient/${PATIENT_ID}` },
    dateTime: new Date().toISOString(),
  });
  const r = http.post(`${BASE}/Consent`, consent, headers(token(data)));
  check(r, { 'critico 2xx': (x) => x.status >= 200 && x.status < 300 });
}
