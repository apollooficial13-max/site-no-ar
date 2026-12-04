@echo off
chcp 65001 >nul
title Site de Ovitrampas
cd /d "%~dp0"

rem Verifica o arquivo .env (connection string do Neon)
if not exist ".env" (
  echo.
  echo ATENCAO: falta o arquivo .env nesta pasta.
  echo Copie o .env.example para .env e cole a DATABASE_URL do Neon.
  echo.
  pause
  exit /b 1
)
findstr /b /c:"DATABASE_URL=postgres" ".env" >nul
if errorlevel 1 (
  echo.
  echo ATENCAO: o arquivo .env nao tem uma linha DATABASE_URL=postgresql://... preenchida.
  echo Cole a connection string do Neon nessa linha ^(sem espacos antes e sem # no inicio^).
  echo.
  pause
  exit /b 1
)

rem Abre o navegador em 3 segundos e inicia o site (o Python e as dependencias ja devem estar instalados).
start "" /min cmd /c "timeout /t 3 >nul & start http://localhost:5000"
echo.
echo Site rodando em http://localhost:5000
echo Para encerrar, feche esta janela ou aperte Ctrl+C.
echo.
python app.py

echo.
echo O site foi encerrado.
pause
