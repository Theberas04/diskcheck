@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Python-afhankelijkheden installeren...
pip install pyinstaller pillow --quiet

echo [2/4] Icon genereren...
python branding\make_icon.py

echo [3/4] PyInstaller build...
pyinstaller ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --onedir ^
  --name "DiskCheck" ^
  --icon "branding\app.ico" ^
  main.py

echo [4/4] ZIP inpakken...
powershell -Command "Compress-Archive -Path 'dist\DiskCheck' -DestinationPath 'dist\DiskCheck-Windows.zip' -Force"

echo.
echo Build klaar: dist\DiskCheck-Windows.zip
