@echo off
REM Arranca Belo sin Fronteras en http://localhost:8000 (cerrar esta ventana apaga la API).
cd /d "%~dp0"
set PGBIN=.pg\venv\Lib\site-packages\pgserver\pginstall\bin
if exist ".pg\data\PG_VERSION" (
  "%PGBIN%\pg_ctl.exe" -D ".pg\data" status >nul 2>&1
  if errorlevel 1 (
    echo Arrancando PostgreSQL local en el puerto 5432...
    "%PGBIN%\pg_ctl.exe" -D ".pg\data" -l ".pg\postgres.log" -o "-p 5432" -w start
  )
)
start "" http://localhost:8000
.venv\Scripts\python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1
pause
