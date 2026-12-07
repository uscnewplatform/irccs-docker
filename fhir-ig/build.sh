#!/usr/bin/env bash
# Compila il profilo FSH e aggiorna bundle, pacchetto e pagina documentale in ../data-import/fhir-profiles.
set -euo pipefail
cd "$(dirname "$0")"
npm ci --ignore-scripts --no-audit --no-fund
npx sushi build -s .
python3 pack.py
python3 doc.py
