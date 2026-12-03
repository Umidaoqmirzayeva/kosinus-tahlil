@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Kosinus o'xshashlik tizimi

echo ============================================================
echo   Matnlarning kosinus o'xshashligini aniqlash tizimi
echo ============================================================
echo.

rem --- 0. Arxiv ichidan ishga tushirilmaganini tekshirish ----------
if not exist "%~dp0app.py" (
    echo [XATO] app.py topilmadi.
    echo.
    echo Siz faylni ZIP arxiv ichidan ishga tushirdingiz.
    echo Avval arxivni oching: kosinus_loyiha.zip ustida o'ng tugma -^> "Izvlech v kosinus_loyiha\",
    echo so'ng ochilgan papkadagi ISHGA_TUSHIRISH.bat ni bosing.
    echo.
    pause
    exit /b 1
)

rem --- 1. Python bor-yo'qligini tekshirish -------------------------
set "PY="
python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY (
    py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
    echo [XATO] Kompyuterda Python topilmadi.
    echo.
    echo Python 3 ni o'rnating: https://www.python.org/downloads/
    echo O'rnatishda "Add Python to PATH" belgisini albatta qo'ying,
    echo so'ng shu faylni qayta ishga tushiring.
    echo.
    start "" "https://www.python.org/downloads/"
    pause
    exit /b 1
)
echo [1/3] Python topildi.

rem --- 2. Kutubxonalarni tekshirish va kerak bo'lsa o'rnatish ------
%PY% -c "import streamlit, sklearn, numpy, pandas, altair, openpyxl" >nul 2>nul
if errorlevel 1 (
    echo [2/3] Kerakli kutubxonalar o'rnatilmoqda. Internet kerak, bir necha daqiqa kuting...
    %PY% -m pip install --upgrade pip --quiet
    %PY% -m pip install --default-timeout=120 -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [XATO] Kutubxonalarni o'rnatib bo'lmadi. Internetni tekshirib, qayta urinib ko'ring.
        pause
        exit /b 1
    )
) else (
    echo [2/3] Kutubxonalar allaqachon o'rnatilgan.
)

rem --- 3. Streamlit email so'rab to'xtab qolmasligi uchun -----------
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
    if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
    > "%USERPROFILE%\.streamlit\credentials.toml" (
        echo [general]
        echo email = ""
    )
)

echo [3/3] Tizim ishga tushirilmoqda. Brauzer o'zi ochiladi...
echo        Manzil: http://localhost:8501
echo        To'xtatish uchun shu oynani yoping.
echo.
%PY% -m streamlit run app.py --browser.gatherUsageStats false
pause
