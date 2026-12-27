@echo off
setlocal
cd /d "%~dp0"

echo Installing build dependencies into the Python 3 environment...
py -3 -m pip install --upgrade pip
if errorlevel 1 goto :error
py -3 -m pip install --upgrade pyinstaller imageio-ffmpeg pillow send2trash tkinterdnd2
if errorlevel 1 goto :error

echo Checking that imageio_ffmpeg is available to this same Python...
py -3 -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
if errorlevel 1 goto :error

echo Building TOTALITY Converter.exe...
py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name "TConverter" --icon="icon.ico" --add-data "icon.ico;." --add-data "piz1.gif;." --add-data "piz2.gif;." --add-data "Adult-Swim-Font.ttf;." --collect-all send2trash --collect-all tkinterdnd2 --collect-all PIL --collect-all imageio_ffmpeg totality_converter.py
if errorlevel 1 goto :error

echo.
echo Build complete: dist\TConverter.exe
pause
exit /b 0

:error
echo.
echo Build failed. Read the error above.
pause
exit /b 1
