@echo off
chcp 65001 >nul
cls

echo.
echo ═══════════════════════════════════════════════════════════
echo   🎵  Hu Tao Voice Converter
echo       Local AI Voice Conversion
echo ═══════════════════════════════════════════════════════════
echo.

:: Cek apakah venv sudah ada
if not exist "venv\Scripts\activate.bat" (
    echo [!] Virtual environment belum dibuat.
    echo     Menjalankan setup...
    echo.
    call :setup
    if errorlevel 1 goto :error
)

:: Aktifkan venv
call venv\Scripts\activate.bat

:: Pilih mode
if "%1"=="cli" goto :cli_mode
if "%1"=="api" goto :api_mode
if "%1"=="setup" goto :setup
if "%1"=="help" goto :help_mode

:: Default: tampilkan menu
:menu
echo   Pilih mode:
echo.
echo   [1] Jalankan Web UI  (FastAPI + browser)
echo   [2] Jalankan CLI     (konversi langsung)
echo   [3] Setup / Install  (pertama kali)
echo   [4] Keluar
echo.
set /p CHOICE="   Pilihan [1-4]: "

if "%CHOICE%"=="1" goto :api_mode
if "%CHOICE%"=="2" goto :cli_mode_input
if "%CHOICE%"=="3" goto :setup
if "%CHOICE%"=="4" exit /b 0
goto :menu

:api_mode
echo.
echo [*] Memulai FastAPI server...
echo     Buka browser: http://127.0.0.1:8000
echo     Tekan Ctrl+C untuk berhenti
echo.
python app\main.py
goto :end

:cli_mode
echo.
if "%2"=="" (
    echo [!] Gunakan: run.bat cli input\audio.mp3
    echo.
    goto :end
)
python scripts\convert.py %2 %3 %4 %5 %6 %7 %8 %9
goto :end

:cli_mode_input
echo.
set /p AUDIO_FILE="   Path file audio (contoh: input\test.wav): "
echo.
python scripts\convert.py "%AUDIO_FILE%"
goto :end

:help_mode
echo.
echo USAGE:
echo   run.bat              → Menu interaktif
echo   run.bat api          → Jalankan FastAPI server
echo   run.bat cli input\audio.mp3 [options]  → CLI langsung
echo   run.bat setup        → Install dependencies
echo   run.bat help         → Tampilkan bantuan ini
echo.
echo CLI OPTIONS:
echo   --pitch N            Transpose semitones (-12 sampai +12)
echo   --f0-method METHOD   rmvpe / harvest / pm
echo   --chunk-duration N   Detik per chunk (default 30)
echo   --format FORMAT      wav / mp3 / both
echo   --no-index           Konversi tanpa file index
echo.
goto :end

:setup
echo.
echo ───────────────────────────────────────────────────────────
echo   SETUP — Install Dependencies
echo ───────────────────────────────────────────────────────────
echo.

:: Cek Python 3.10
py -3.10 --version >nul 2>&1
if errorlevel 1 (
    echo [!] Python 3.10 tidak ditemukan!
    echo     Download dari: https://www.python.org/downloads/release/python-31012/
    echo     Pastikan centang "Add to PATH" saat instalasi.
    pause
    exit /b 1
)

echo [1/4] Membuat virtual environment Python 3.10...
py -3.10 -m venv venv
if errorlevel 1 goto :error

echo [2/4] Mengaktifkan virtual environment...
call venv\Scripts\activate.bat

echo [3/4] Install PyTorch CPU-only...
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu --quiet
if errorlevel 1 (
    echo [!] Gagal install PyTorch. Coba jalankan manual:
    echo     pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
    goto :error
)

echo [4/4] Install dependencies lainnya...
pip install -r requirements.txt --quiet
if errorlevel 1 goto :error

echo.
echo ───────────────────────────────────────────────────────────
echo   ✓ Setup selesai!
echo ───────────────────────────────────────────────────────────
echo.
echo   Langkah selanjutnya:
echo   1. Pastikan model Hu Tao ada di folder yang benar
echo      (sudah terdeteksi: Hu_Tao_V2_48000Hz_Magio_Crepe\)
echo.
echo   2. Test CLI:
echo      run.bat cli input\test.wav
echo.
echo   3. Jalankan Web UI:
echo      run.bat api
echo.
pause
goto :end

:error
echo.
echo [ERROR] Terjadi kesalahan. Lihat pesan di atas.
echo.
pause
exit /b 1

:end
echo.
