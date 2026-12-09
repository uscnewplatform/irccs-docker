#!/usr/bin/env python3
"""Pagina documentale del profilo (HTML autonomo, leggibile e stampabile) in ../data-import/fhir-profiles.

Cardinalita', estensioni e codifiche vengono dalle risorse compilate da SUSHI; i testi che spiegano da dove
arriva ogni dato sono qui. Un elemento descritto qui ma sparito dal profilo ferma la build.
"""
import html, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data-import", "fhir-profiles", "profilo-sae-adverseevent.html")
BASE = "http://irccs.pascale.napoli.it/fhir"


def resource(name):
    with open(os.path.join(HERE, "fsh-generated", "resources", name + ".json"), encoding="utf-8") as f:
        return json.load(f)


profile = resource("StructureDefinition-pascale-sae-adverseevent")
drug = resource("StructureDefinition-pascale-sae-drug")


def card(definition, element, base_min, base_max):
    """Cardinalita' risultante: quella del profilo dove l'ha ristretta, altrimenti quella di FHIR R4."""
    found = {e["id"]: e for e in definition["differential"]["element"]}.get(element, {})
    return f"{found.get('min', base_min)}..{found.get('max', base_max)}"


# (dato, elemento, min R4, max R4, cosa contiene, da dove arriva nella SAE)
ROWS = [
    ("Paziente", "subject", 1, "1", "Riferimento al paziente", "Paziente della compilazione"),
    ("Studio", "study", 0, "*", "Riferimento allo studio clinico", "Percorso di cura in cui si compila la SAE"),
    ("Evento", "event", 0, "1", "Termine CTCAE (versioni 4, 5, 6)", "Domanda «Evento (e Grado)»"),
    ("Classe organo (SOC)", "category", 0, "*", "Nome della SOC, solo testo", "Scelta dell'evento"),
    ("Gravità", "severity", 0, "1",
     "Due codici: gravità HL7 e grado CTCAE 1-5. Come testo, la descrizione CTCAE del grado", "Grado dell'evento"),
    ("Serietà", "seriousness", 0, "1",
     "Sempre «Serious», più i motivi scelti e l'eventuale testo libero", "Domande sui criteri di serietà"),
    ("Data di insorgenza", "date", 0, "1", "Data", "Domanda sulla data di insorgenza"),
    ("Esito", "outcome", 0, "1", "Codice HL7 dell'esito", "Domanda sull'esito"),
    ("Medico che riporta", "contributor", 0, "*", "Riferimento al medico", "Medico scelto dall'elenco"),
    ("Chi ha registrato", "recorder", 0, "1",
     "Riferimento all'operatore; resta quello del primo salvataggio", "Utente che salva"),
    ("Data di registrazione", "recordedDate", 0, "1", "Primo salvataggio, non cambia più", "Automatica"),
    ("Farmaci sospetti", "suspectEntity", 0, "*", "Un elemento per farmaco, vedi sotto", "Domande per farmaco"),
    ("Nesso di causalità", "suspectEntity.causality", 0, "*",
     "Valutazione HL7, esclusa «improbabile»", "Domanda sul nesso, per farmaco"),
    ("Tipo di evento", "actuality", 1, "1", "Sempre «actual» (evento avvenuto)", "Automatico"),
]

DRUG_ROWS = [
    ("Farmaco", "medication[x]", 1, "1", "Nome del farmaco in studio, con codice locale", "Farmaci in studio"),
    ("Paziente", "subject", 1, "1", "Stesso paziente dell'evento", "Automatico"),
    ("Periodo di trattamento", "effective[x]", 0, "1", "Inizio e ultimo trattamento", "Date del farmaco"),
    ("Stato", "status", 1, "1", "Sempre «unknown»: la SAE non lo raccoglie", "Automatico"),
]

e = html.escape


def table(headers, rows):
    head = "".join(f"<th>{e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def fields(definition, root, rows):
    known = {el["id"] for el in definition["differential"]["element"]}
    out = []
    for label, element, low, high, what, origin in rows:
        if f"{root}.{element}" not in known:
            raise SystemExit(f"{root}.{element} descritto in doc.py ma non vincolato nel profilo")
        value = card(definition, f"{root}.{element}", low, high)
        required = "obbligatorio" if value.startswith("1") else "facoltativo"
        out.append([f"<strong>{e(label)}</strong><code>{e(element)}</code>",
                    f'<span class="{required}">{required}</span><code>{value}</code>', e(what), e(origin)])
    return table(["Dato", "Presenza", "Contenuto", "Origine nella SAE"], out)


def extensions():
    rows = []
    for name in ("sae-description", "sae-outcome-date", "sae-careplan", "sae-source-response", "sae-drug-action",
                 "adverse-event-answer-code", "adverse-event-suspect-drug"):
        sd = resource("StructureDefinition-" + name)
        where = sd["context"][0]["expression"]
        rows.append([f"<strong>{e(sd['title'])}</strong><code>{name}</code>", e(sd["description"].replace(" e' ", " è ")),
                     f"<code>{e(where)}</code>"])
    return table(["Estensione", "A cosa serve", "Dove si trova"], rows)


def example():
    with open(os.path.join(HERE, "examples", "sae-adverseevent-completo.json"), encoding="utf-8") as f:
        return e(f.read())


causality = [c["code"] for inc in resource("ValueSet-pascale-sae-causality")["compose"]["include"]
             for c in inc["concept"]]
CAUSALITY_IT = {"Certain": "certo", "Probably-Likely": "probabile", "Possible": "possibile",
                "Conditional-Classified": "condizionale", "Unassessable-Unclassifiable": "non valutabile"}
grades = resource("CodeSystem-ctcae-grade")["concept"]
SEVERITY = {"1": "mild (lieve)", "2": "moderate (moderata)", "3": "severe (grave)", "4": "severe (grave)",
            "5": "severe (grave)"}

CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1c2430;--mute:#5b6573;--line:#d9dee6;--soft:#f4f6f9;--accent:#0b5394}
@media(prefers-color-scheme:dark){:root{--bg:#12161c;--fg:#e6e9ee;--mute:#9aa5b4;--line:#2c333e;--soft:#1a2029;--accent:#7db4ec}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,sans-serif}
main{max-width:60rem;margin:0 auto;padding:2rem 1.25rem 4rem}
h1{font-size:1.6rem;line-height:1.25;margin:0 0 .25rem}
h2{font-size:1.15rem;margin:2.5rem 0 .75rem;border-bottom:2px solid var(--accent);padding-bottom:.25rem}
.sub{color:var(--mute);margin:0 0 1.5rem}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;margin:.5rem 0}
th,td{border:1px solid var(--line);padding:.45rem .6rem;text-align:left;vertical-align:top}
th{background:var(--soft)}
td code{display:block;color:var(--mute);font-size:.8rem}
code,pre{font-family:ui-monospace,monospace;overflow-wrap:anywhere}
pre{background:var(--soft);border:1px solid var(--line);padding:1rem;overflow:auto;font-size:.8rem;white-space:pre}
.obbligatorio{font-weight:600;color:var(--accent)}
.facoltativo{color:var(--mute)}
@media print{main{max-width:none;padding:0}h2{break-after:avoid}tr{break-inside:avoid}details{display:none}}
"""

page = f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Profilo FHIR evento avverso da SAE</title>
<style>{CSS}</style>
</head>
<body>
<main>
<h1>Profilo FHIR dell'evento avverso serio (SAE)</h1>
<p class="sub">IRCCS Istituto Nazionale Tumori Fondazione G. Pascale · <code>{e(profile['name'])}</code> ·
versione {e(profile['version'])} · <strong>bozza, in attesa di approvazione</strong> · FHIR R4 ({e(profile['fhirVersion'])})</p>

<p>Ogni SAE compilata in uno studio clinico genera una risorsa FHIR <code>AdverseEvent</code>. Modificando la SAE si
aggiorna la stessa risorsa; cancellandola si cancella anche la risorsa. Questo documento descrive quali dati
contiene, quali sono obbligatori e con quali codifiche.</p>

<h2>Dati registrati</h2>
{fields(profile, "AdverseEvent", ROWS)}

<h2>Regole</h2>
<ul>
<li>Se manca un dato obbligatorio la SAE <strong>non viene salvata</strong>, nemmeno in bozza, e l'operatore vede
quale dato completare.</li>
<li>Se l'evento avverso non può essere registrato per un problema tecnico, la SAE non viene salvata.</li>
<li>Un farmaco con nesso <strong>«improbabile»</strong> o <strong>«non correlato»</strong> non è sospetto e non
compare nell'evento. La valutazione resta nella SAE.</li>
<li>Un farmaco senza nesso compilato è sospetto se è fra i trattamenti in corso o ha date di trattamento.</li>
<li>La data di ultimo trattamento non può precedere quella di inizio: il salvataggio è rifiutato.</li>
<li>Ogni risposta sul nesso deve essere abbinata nel questionario, anche «N/A» (nessuna valutazione): una risposta
non abbinata blocca il salvataggio.</li>
<li>L'evento avverso non si modifica né si cancella direttamente: cambia solo attraverso la SAE.</li>
<li>Un controllo notturno segnala le SAE il cui evento manca o non è aggiornato.</li>
</ul>

<h2>Farmaco sospetto</h2>
<p>Ogni farmaco sospetto è un <code>MedicationStatement</code> contenuto nell'evento (profilo
<code>{e(drug['name'])}</code>). Accanto può esserci il provvedimento preso sul farmaco.</p>
{fields(drug, "MedicationStatement", DRUG_ROWS)}

<h2>Codifiche</h2>
<h3>Gravità</h3>
{table(["Grado CTCAE", "Gravità HL7"], [[e(g["display"]), e(SEVERITY[g["code"]])] for g in grades])}
<h3>Nesso di causalità ammesso per un farmaco sospetto</h3>
{table(["Codice HL7", "Significato"], [[f"<code>{c}</code>", e(CAUSALITY_IT[c])] for c in causality])}
<p>Le risposte del questionario su esito e nesso sono abbinate ai codici HL7 nel designer del questionario.</p>

<h2>Estensioni</h2>
<p>Usate solo dove FHIR R4 non ha un campo adatto. Le ultime due stanno sul questionario SAE e dicono come leggere
le risposte.</p>
{extensions()}

<h2>Identificativi e installazione</h2>
{table(["Elemento", "Valore"], [
    ["Base canonica", f"<code>{BASE}</code>"],
    ["Profilo evento", f"<code>{e(profile['url'])}</code>"],
    ["Profilo farmaco", f"<code>{e(drug['url'])}</code>"],
    ["Pacchetto", "<code>it.napoli.pascale.fhir.sae.tgz</code>"],
    ["Installazione su un server FHIR", "<code>./install.sh &lt;URL del server&gt;</code>"]])}
<p>Gli indirizzi sono identificativi: il profilo non è ancora pubblicato su quel dominio.</p>
<p>Il profilo deriva dall'<code>AdverseEvent</code> di FHIR R4: fra i pacchetti HL7 Italia esaminati (base, core,
terminology, dossier-pharma, lab-report) non c'è un profilo su questa risorsa.</p>

<h2>Da completare prima della versione 1.0.0</h2>
<ul>
<li>Conferma delle regole da parte della farmacovigilanza.</li>
<li>Verifica con il validatore ufficiale HL7. La verifica su server HAPI 8.0.0 dà un falso errore sulla gravità,
dovuto alla presenza dei due codici.</li>
<li>Autorizzazione dell'Istituto alla pubblicazione.</li>
</ul>

<details>
<summary>Esempio completo (dati fittizi)</summary>
<pre>{example()}</pre>
</details>
</main>
</body>
</html>
"""

with open(OUT, "w", encoding="utf-8") as out:
    out.write(page)
print(f"Documentazione in {os.path.normpath(OUT)}")
