@echo off
cd /d "%~dp0"
where uv >nul 2>&1 || (echo Installez uv. & pause & exit /b 1)
docker compose up -d valhalla || (echo Demarrez Docker Desktop. & pause & exit /b 1)
set "VALHALLA_URL=http://127.0.0.1:8002"
echo Construction du reseau routier au premier demarrage. Suivi: docker compose logs -f valhalla
start "" http://localhost:8000
uv run --python 3.12 --with-requirements requirements.txt python app.py
pause
