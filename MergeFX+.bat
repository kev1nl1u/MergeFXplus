@echo off
rem MergeFX+: window without console. Audio output, effects and position are chosen in the program (and saved).
rem To force the output: add flx6 or pc after MergeFX+.py
cd /d "%~dp0"
start "" pythonw -W ignore "MergeFX+.py" %*
