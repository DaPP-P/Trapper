@echo off
REM Check Luna can reach Strata and whether tool calling works.
cd /d "%~dp0"
if exist venv-win\Scripts\python.exe (set PY=venv-win\Scripts\python.exe) else (set PY=python)
%PY% -m pip install -q -r requirements-core.txt
%PY% scripts\test_llm.py
pause
