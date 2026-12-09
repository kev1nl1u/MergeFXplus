@echo off
rem Time FX: finestra senza console. Uscita audio, effetti e posizione si scelgono nel programma (e restano salvati).
rem Per forzare l'uscita: aggiungi flx6 oppure pc dopo time_fx.py
cd /d "%~dp0"
start "" pythonw -W ignore time_fx.py %*
