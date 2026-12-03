#!/bin/bash
# Startet den Etikettendrucker unter Linux.
# Beim allerersten Start wird eine virtuelle Python-Umgebung angelegt
# und Flask installiert. Danach genuegt: ./run_linux.sh

set -e
cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
    echo "Erstelle virtuelle Python-Umgebung ..."
    python3 -m venv venv
fi

source venv/bin/activate
pip install -q -r requirements.txt

python3 app.py
