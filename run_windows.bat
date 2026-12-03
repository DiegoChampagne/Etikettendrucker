@echo off
REM Startet den Etikettendrucker unter Windows.
REM Beim allerersten Start wird eine virtuelle Python-Umgebung angelegt
REM und Flask installiert. Danach genuegt ein Doppelklick auf diese Datei.

cd /d "%~dp0"

if not exist venv (
    echo Erstelle virtuelle Python-Umgebung ...
    python -m venv venv
)

call venv\Scripts\activate.bat
pip install -q -r requirements.txt

python app.py

pause
