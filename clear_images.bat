@echo off
echo ========================================
echo Clear Images Folder
echo ========================================
echo.
echo This will delete all files in the images folder.
echo.
set /p confirm="Are you sure you want to continue? (Y/N): "
if /i "%confirm%" NEQ "Y" (
    echo.
    echo Operation cancelled.
    pause
    exit /b
)

echo.
echo Clearing images folder...
del /q "ez_writer\images\*.*" 2>nul
for /d %%p in ("ez_writer\images\*") do rmdir "%%p" /s /q 2>nul
if %errorlevel% equ 0 (
    echo.
    echo ✓ All files and folders in ez_writer\images folder have been deleted successfully!
) else (
    echo.
    echo × No files/folders found or error occurred.
)

echo.
pause
