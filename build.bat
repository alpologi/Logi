@echo off
cd /d "%~dp0"
title Logi - GitHub Release Builder (EXE + Portable ZIP)

echo Calisma klasoru: %CD%
echo.

if not exist "main.py" goto NO_MAIN
if not exist "index.html" goto NO_HTML

echo [1/6] Bagimliliklar kontrol ediliyor...
if exist "requirements.txt" goto USE_REQ
echo [BILGI] requirements.txt yok, paketler dogrudan kuruluyor...
python -m pip install --upgrade pywebview pystray Pillow pyinstaller
if errorlevel 1 goto PIP_ERR
goto CHECK_DDU

:USE_REQ
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto PIP_ERR

:CHECK_DDU
echo.
echo [2/6] DDU klasoru kontrol ediliyor...
if exist "DDU\Display Driver Uninstaller.exe" goto DDU_OK
echo [BILGI] DDU klasoru bos veya eksik. DDU gomulmeden derlenecek.
echo         Kullanicilar sonradan Logi.exe yanina DDU klasoru koyabilir.
if not exist "DDU" mkdir "DDU"
goto CHECK_ICON

:DDU_OK
echo [OK] Gomulu DDU bulundu.

:CHECK_ICON
echo.
echo [3/6] Ozel ikon kontrol ediliyor...
set "ICON_FLAG="
set "ICON_DATA="
if not exist "icon.ico" goto NO_ICON
echo [OK] icon.ico bulundu, EXE ve sistem tepsisine gomulecek.
set "ICON_FLAG=--icon=icon.ico"
set "ICON_DATA=--add-data icon.ico;."
goto BUILD_ONEFILE

:NO_ICON
echo [BILGI] icon.ico bulunamadi, varsayilan OLED tepsi ikonu kullanilacak.

:BUILD_ONEFILE
echo.
echo [4/6] Tek dosya EXE derleniyor (Logi.exe)...
if exist "release" rmdir /s /q "release"
mkdir "release"
python -m PyInstaller --noconfirm --clean --onefile --noconsole --uac-admin --name "Logi" %ICON_FLAG% --add-data "index.html;." --add-data "DDU;DDU" %ICON_DATA% main.py
if errorlevel 1 goto BUILD_ERR
copy /y "dist\Logi.exe" "release\Logi.exe" >nul

echo.
echo [5/6] Portable klasor surumu derleniyor (Logi-Portable.zip)...
python -m PyInstaller --noconfirm --clean --onedir --noconsole --uac-admin --name "Logi-Portable" %ICON_FLAG% --add-data "index.html;." --add-data "DDU;DDU" %ICON_DATA% main.py
if errorlevel 1 goto BUILD_ERR
if exist "dist\Logi-Portable\Logi-Portable.exe" ren "dist\Logi-Portable\Logi-Portable.exe" "Logi.exe"
python -c "from pathlib import Path; q=chr(34); Path('dist/Logi-Portable/Logi.exe.config').write_text(f'<?xml version={q}1.0{q} encoding={q}utf-8{q}?><configuration><runtime><loadFromRemoteSources enabled={q}true{q}/></runtime></configuration>', encoding='utf-8')"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\Logi-Portable\*' -DestinationPath 'release\Logi-Portable.zip' -Force"
if errorlevel 1 goto ZIP_ERR

echo.
echo [6/6] SHA-256 dogrulama dosyalari olusturuluyor (SHA256SUMS.txt)...
powershell -NoProfile -Command "$files = Get-ChildItem 'release\Logi.exe','release\Logi-Portable.zip'; $lines = foreach ($f in $files) { $h = (Get-FileHash $f.FullName -Algorithm SHA256).Hash.ToLower(); \"$h  $($f.Name)\" }; Set-Content -Path 'release\SHA256SUMS.txt' -Value $lines -Encoding ASCII"

echo.
echo =====================================================================
echo [TAMAM] GitHub Release dosyalari hazir (%CD%\release):
echo   1. release\Logi.exe            (Tek Dosya - Indir ve Calistir)
echo   2. release\Logi-Portable.zip   (Portable Klasor - Hizli Acilis)
echo   3. release\SHA256SUMS.txt      (SHA-256 Guvenlik Ozeti)
echo =====================================================================
pause
exit /b 0

:NO_MAIN
echo [HATA] main.py bu klasorde bulunamadi: %CD%
echo Lutfen main.py, index.html ve build.bat dosyalarini ayni klasore koyun.
pause
exit /b 1

:NO_HTML
echo [HATA] index.html bu klasorde bulunamadi: %CD%
echo Lutfen main.py, index.html ve build.bat dosyalarini ayni klasore koyun.
pause
exit /b 1

:PIP_ERR
echo.
echo [HATA] Bagimlilik kurulumu basarisiz oldu.
echo Not: Python 3.12 veya 3.13 kurulu oldugundan emin olun.
pause
exit /b 1

:BUILD_ERR
echo.
echo [HATA] PyInstaller derlemesi basarisiz oldu.
pause
exit /b 1

:ZIP_ERR
echo.
echo [HATA] Logi-Portable.zip arsivi olusturulamadi.
pause
exit /b 1
