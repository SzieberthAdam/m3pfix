@echo off
rem Builds m3pfix.exe with the w64devkit GCC bundled with raylib (C:\raylib).
rem Usage: build.bat          release build, no console window
rem        build.bat debug    debug build with a console window
rem        build.bat test     console self-tests: the code page table logic (build\test_charsets.exe), the
rem                           window's language files (build\test_i18n.exe), the rules of the player's language
rem                           list (build\test_slots.exe), and
rem                           the bug fixes and home order against the stock player (build\test_mods.exe)
rem        build.bat console  the console driver build\test_apply.exe (tests\test_apply.c)
rem m3pfix.exe is one file: the default files of resources\ are built into it (src\m3pfix.rc, read by src\resources.c);
rem a file of the same name next to m3pfix.exe wins over the built-in copy.
setlocal
cd /d "%~dp0"
set PATH=C:\raylib\w64devkit\bin;%PATH%

set CFLAGS=-std=c11 -Wall -Wextra -Wno-missing-field-initializers -I src -I C:\raylib\raylib\src
set LIBS=-L C:\raylib\raylib\src -lraylib -lopengl32 -lgdi32 -lwinmm -lwinusb -lsetupapi -lwininet -lcomdlg32 -static -pthread
set CORE=src\charsets.c src\mods.c src\md5.c src\adb.c src\device_adbexe.c src\device_winusb.c src\device.c src\player_patch.c src\backup.c src\zipw.c src\settings.c src\firmware.c src\font.c src\language.c src\resources.c src\worker.c src\i18n.c src\eq.c src\datetime.c

if /i "%1"=="test" (
    if not exist build mkdir build
    gcc %CFLAGS% -O2 tests\test_charsets.c src\charsets.c src\md5.c -o build\test_charsets.exe
    if errorlevel 1 (echo Test build failed & exit /b 1)
    build\test_charsets.exe
    if errorlevel 1 exit /b 1
    gcc %CFLAGS% -O2 tests\test_i18n.c src\i18n.c src\resources.c -o build\test_i18n.exe
    if errorlevel 1 (echo Test build failed & exit /b 1)
    build\test_i18n.exe
    if errorlevel 1 exit /b 1
    windres src\m3pfix.rc -O coff -o build\m3pfix_res.o
    if errorlevel 1 (echo Resource build failed & exit /b 1)
    gcc %CFLAGS% -O2 tests\test_slots.c %CORE% build\m3pfix_res.o -o build\test_slots.exe %LIBS%
    if errorlevel 1 (echo Test build failed & exit /b 1)
    build\test_slots.exe
    if errorlevel 1 exit /b 1
    gcc %CFLAGS% -O2 tests\test_mods.c src\mods.c src\eq.c src\datetime.c src\md5.c -o build\test_mods.exe
    if errorlevel 1 (echo Test build failed & exit /b 1)
    if not exist firmware\rootfs\out\usr\project\bin\player (
        echo The mod test needs the stock FW1.1.1 player at firmware\rootfs\out\usr\project\bin\player:
        echo see "Building" in README.md. The code page test passed.
        exit /b 0
    )
    build\test_mods.exe firmware\rootfs\out\usr\project\bin\player
    exit /b %errorlevel%
)

if not exist build mkdir build
windres src\m3pfix.rc -O coff -o build\m3pfix_res.o
if errorlevel 1 (echo Resource build failed & exit /b 1)

if /i "%1"=="console" (
    gcc %CFLAGS% -O2 tests\test_apply.c %CORE% build\m3pfix_res.o -o build\test_apply.exe %LIBS%
    if errorlevel 1 (echo Build failed & exit /b 1)
    echo Build OK: build\test_apply.exe
    exit /b 0
)

if /i "%1"=="debug" (
    set OPT=-O0 -g
) else (
    set OPT=-O2 -mwindows
)

gcc %CFLAGS% %OPT% src\main.c src\ui.c src\filedlg.c %CORE% build\m3pfix_res.o -o m3pfix.exe %LIBS%
if errorlevel 1 (echo Build failed & exit /b 1)
echo Build OK: m3pfix.exe
