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

function scenario(exec) {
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

function login() {
  const res = http.post(`${BASE}/auth/users/token`,
    { grant_type: 'password', username: __ENV.K6_USER, password: __ENV.K6_PASSWORD },
    { tags: { scenario: 'login' } });
  if (res.status !== 200) {
    fail(`login fallito: HTTP ${res.status}`);
  }
  return res.json('access_token');
}

// Token per utente virtuale, rinnovato ogni 4 minuti: misure lunghe non scadono in 401.
let tokenVu = null;
let tokenPresoAlle = 0;
function token() {
  if (tokenVu === null || Date.now() - tokenPresoAlle > 4 * 60 * 1000) {
    tokenVu = login();
    tokenPresoAlle = Date.now();
  }
  return tokenVu;
}

export function setup() {
  if (!__ENV.K6_USER || !__ENV.K6_PASSWORD || !PATIENT_ID) {
    fail('servono K6_USER, K6_PASSWORD e PATIENT_ID');
  }
  // Il paziente accumula Consent a ogni misura: il numero di partenza va annotato con i risultati,
  // perche' misure con storie molto diverse non sono confrontabili.
  const c = http.get(`${BASE}/Consent?patient=Patient/${PATIENT_ID}&_summary=count`, headers(login()));
  console.log(`Consent del paziente ${PATIENT_ID} prima della misura: ${c.status === 200 ? c.json('total') : 'HTTP ' + c.status}`);
}

export function lettura() {
  const r = http.get(`${BASE}/Patient/${PATIENT_ID}`, headers(token()));
  check(r, { 'lettura 200': (x) => x.status === 200 });
}

export function ricerca() {
  const r = http.get(`${BASE}/Observation?subject=Patient/${PATIENT_ID}&_count=20`, headers(token()));
  check(r, { 'ricerca 200': (x) => x.status === 200 });
}

// Una Observation per utente virtuale: update concorrenti sulla stessa risorsa misurerebbero
// i conflitti di versione, non il costo dell'audit.
let mieObservation = null;

export function update() {
  if (mieObservation === null) {
    const created = http.post(`${BASE}/Observation`, observation(null, 'preliminary'), headers(token()));
    if (created.status !== 200 && created.status !== 201) {
      fail(`creazione Observation di prova fallita: HTTP ${created.status}`);
    }
    mieObservation = created.json('id');
  }
  const status = __ITER % 2 === 0 ? 'final' : 'preliminary';
  const r = http.put(`${BASE}/Observation/${mieObservation}`, observation(mieObservation, status), headers(token()));
  check(r, { 'update 2xx': (x) => x.status >= 200 && x.status < 300 });
  if (r.status >= 300) {
    console.warn(`update HTTP ${r.status}`);
  }
}

export function critico() {
  const consent = JSON.stringify({
    resourceType: 'Consent',
    status: 'active',
    scope: { coding: [{ system: 'http://terminology.hl7.org/CodeSystem/consentscope', code: 'research' }] },
    category: [{ coding: [{ system: 'http://terminology.hl7.org/CodeSystem/consentcategorycodes', code: 'research' }] }],
    patient: { reference: `Patient/${PATIENT_ID}` },
    dateTime: new Date().toISOString(),
  });
  const r = http.post(`${BASE}/Consent`, consent, headers(token()));
  check(r, { 'critico 2xx': (x) => x.status >= 200 && x.status < 300 });
}
