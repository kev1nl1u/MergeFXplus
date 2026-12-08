@echo off
title Time Knob
cd /d "%~dp0"
tasklist /fi "imagename eq loopMIDI.exe" | find /i "loopMIDI.exe" >nul || start "" "C:\Program Files (x86)\Tobias Erichsen\loopMIDI\loopMIDI.exe"
timeout /t 2 /nobreak >nul
python -W ignore time_knob.py
pause
