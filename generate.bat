@echo off
rem Generate a new Broforce campaign. Extra arguments are passed through, e.g. generate.bat -d 3 -n 7
cd /d "%~dp0"
python -m brogen %*
pause
