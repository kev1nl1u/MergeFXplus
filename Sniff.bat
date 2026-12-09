@echo off
title Sniff FLX6
rem Mostra e registra in sniff.log i messaggi MIDI della FLX6 (funziona anche con rekordbox aperto). Ctrl+C per uscire.
cd /d "%~dp0"
python sniff.py %*
pause
