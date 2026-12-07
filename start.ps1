# start.ps1
Write-Host "启动后端..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "uvicorn src.api.main:app --reload --port 8000"

Write-Host "启动前端..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "streamlit run frontend/app.py"