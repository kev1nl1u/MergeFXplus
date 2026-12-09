@echo off
rem MergeFX+: finestra senza console. Uscita audio, effetti e posizione si scelgono nel programma (e restano salvati).
rem Per forzare l'uscita: aggiungi flx6 oppure pc dopo MergeFX+.py
cd /d "%~dp0"
start "" pythonw -W ignore "MergeFX+.py" %*
