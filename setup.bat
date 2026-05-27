@echo off
echo ============================================
echo   DROPSHIP AUTOMATION — Setup
echo ============================================
echo.

REM Verifica Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado. Instale Python 3.11+
    pause
    exit /b 1
)

REM Cria virtualenv
if not exist "venv" (
    echo Criando ambiente virtual...
    python -m venv venv
)

REM Ativa e instala dependencias
echo Instalando dependencias...
call venv\Scripts\activate.bat
pip install -r requirements.txt --quiet

REM Copia .env
if not exist ".env" (
    copy .env.example .env
    echo.
    echo [IMPORTANTE] Arquivo .env criado!
    echo Configure suas credenciais em: %CD%\.env
    echo.
)

REM Inicializa banco
echo Inicializando banco de dados...
python -c "from database.connection import init_db; init_db(); print('Banco criado!')"

echo.
echo ============================================
echo   Setup concluido!
echo.
echo   Para rodar o demo (sem credenciais):
echo   python main.py demo
echo.
echo   Para iniciar o servidor:
echo   python main.py
echo.
echo   Dashboard: http://localhost:8000
echo ============================================
pause
