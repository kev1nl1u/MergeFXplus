@echo off
title Time FX
cd /d "%~dp0"
rem Uscita: "flx6" (casse sul master della FLX6) oppure "pc" (casse del PC)
python -W ignore time_fx.py flx6
pause
