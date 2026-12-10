@echo off
rem Builds native\ac310cam.dll (needs Visual Studio 2022 Build Tools + Windows 11 SDK)
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
cd /d "%~dp0"
cl /nologo /LD /EHsc /O2 /MT /W3 /DUNICODE /D_UNICODE ac310cam.cpp /link /DEF:ac310cam.def /OUT:ac310cam.dll >build.log 2>&1 && echo BUILD_OK || type build.log
del /q ac310cam.obj ac310cam.exp 2>nul
