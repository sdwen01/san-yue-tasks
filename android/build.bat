@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem JDK / Android SDK 由 build.py 自动探测：
rem   优先读环境变量 JAVA_HOME、ANDROID_SDK_ROOT，
rem   其次找 %USERPROFILE%\android-build\{jdk,sdk}。
rem 装在别处的话，先设置这两个环境变量再运行本脚本。
rem 签名口令放在 keystore.properties（不会进仓库）。

python build.py %*

echo.
pause
