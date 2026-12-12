@echo off
where docker >nul 2>nul || (echo Install Docker Desktop first: https://www.docker.com/products/docker-desktop & exit /b 1)
docker compose up --build -d
echo.
echo Website : http://localhost:5173  (wait about 1 minute on first start)
echo API docs: http://localhost:8000/api/docs/
echo Admin   : http://localhost:8000/admin/  (9000000001 / ChangeMe#2026)
echo Stop    : docker compose down
