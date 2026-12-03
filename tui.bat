@echo off
rem Open the brogen text UI (needs: pip install textual).
cd /d "%~dp0"
python -m brogen tui %*
if errorlevel 1 pause
