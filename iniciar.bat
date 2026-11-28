@echo off
REM Arranca la demo de Sobre Belo en http://localhost:8000 (cerrar esta ventana la apaga)
cd /d "%~dp0"
start "" http://localhost:8000
.venv\Scripts\python -m uvicorn api.main:app --reload --port 8000
pause
