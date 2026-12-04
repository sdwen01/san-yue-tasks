#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
三月任务管理 · Android 打包脚本（不用 Gradle，直接调 aapt2 / javac / d8 / apksigner）

用法：
    python build.py            按 version.json 的版本号构建
    python build.py --bump     先把 versionCode +1、versionName 末位 +1，再构建
    python build.py --clean    清理中间产物

依赖（路径可用环境变量覆盖）：
    JAVA_HOME            JDK 17
    ANDROID_SDK_ROOT     Android SDK（需 platforms/android-34 与 build-tools/34.0.0）

产物：../dist/三月任务管理-v<versionName>.apk
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.normpath(os.path.join(HERE, "..", "dist"))
APP_HTML = os.path.normpath(os.path.join(HERE, "..", "三月任务管理.html"))
VERSION_FILE = os.path.join(HERE, "version.json")

# aapt2 / zipalign 是原生程序，走 ANSI 文件接口，路径里有中文就会报「找不到文件」。
# 所以中间产物全部放在纯英文的临时目录，最后把成品拷回来。
WORK = os.path.join(tempfile.gettempdir(), "tm3_apk_build")
BUILD = os.path.join(WORK, "build")
ASSETS = os.path.join(WORK, "assets")
KEYSTORE = os.path.join(HERE, "keystore", "tm3.jks")
KS_ALIAS = os.environ.get("TM3_KS_ALIAS", "tm3")
HOME = os.path.expanduser("~")


def pick_dir(candidates, probe):
    """环境变量可能是空的或指向已卸载的旧 JDK，按顺序挑一个真正可用的。"""
    for c in candidates:
        if c and os.path.exists(os.path.join(c, probe)):
            return c
    return candidates[-1]


def find_jdk(home):
    """在 ~/android-build/jdk/ 下找任意版本的 JDK。"""
    base = os.path.join(home, "android-build", "jdk")
    if os.path.isdir(base):
        for name in sorted(os.listdir(base), reverse=True):
            cand = os.path.join(base, name)
            if os.path.exists(os.path.join(cand, "bin", "javac.exe")):
                return cand
    return os.path.join(base, "jdk-17")


def load_ks_pass():
    """签名口令只从环境变量或 keystore.properties 读，不写进代码。"""
    pw = os.environ.get("TM3_KS_PASS")
    if pw:
        return pw
    cfg = os.path.join(HERE, "keystore.properties")
    if os.path.exists(cfg):
        with open(cfg, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip().lower() in ("storepassword", "keypassword", "password", "pass"):
                    return v.strip()
    return None


KS_PASS = load_ks_pass()

SDK = pick_dir([
    os.environ.get("ANDROID_SDK_ROOT"),
    os.environ.get("ANDROID_HOME"),
    os.path.join(HOME, "android-build", "sdk"),
    os.path.join(os.environ.get("LOCALAPPDATA") or "", "Android", "Sdk"),
], os.path.join("build-tools", "34.0.0", "aapt2.exe"))

JAVA_HOME = pick_dir([
    os.environ.get("JAVA_HOME"),
    find_jdk(HOME),
    os.path.join("C:" + os.sep, "Program Files", "Java", "jdk-17"),
], os.path.join("bin", "javac.exe"))

BUILD_TOOLS = os.path.join(SDK, "build-tools", "34.0.0")
ANDROID_JAR = os.path.join(SDK, "platforms", "android-34", "android.jar")
MIN_SDK = "24"
TARGET_SDK = "34"


def die(msg):
    print("\n[失败] " + msg)
    sys.exit(1)


def env():
    e = dict(os.environ)
    e["JAVA_HOME"] = JAVA_HOME
    e["PATH"] = os.path.join(JAVA_HOME, "bin") + os.pathsep + e.get("PATH", "")
    return e


def run(args, **kw):
    print("  > " + " ".join(args))
    p = subprocess.run(args, env=env(), **kw)
    if p.returncode != 0:
        die("命令返回 %d" % p.returncode)


def check_tools():
    for path, name in [
        (os.path.join(BUILD_TOOLS, "aapt2.exe"), "aapt2"),
        (os.path.join(BUILD_TOOLS, "d8.bat"), "d8"),
        (os.path.join(BUILD_TOOLS, "zipalign.exe"), "zipalign"),
        (os.path.join(BUILD_TOOLS, "apksigner.bat"), "apksigner"),
        (ANDROID_JAR, "android.jar"),
        (os.path.join(JAVA_HOME, "bin", "javac.exe"), "javac"),
        (os.path.join(JAVA_HOME, "bin", "keytool.exe"), "keytool"),
    ]:
        if not os.path.exists(path):
            die("找不到 %s：%s\n请检查 JAVA_HOME / ANDROID_SDK_ROOT" % (name, path))
    if not KS_PASS:
        die("缺少签名口令。\n"
            "新建 android/keystore.properties，写一行：storePassword=你的口令\n"
            "或设置环境变量 TM3_KS_PASS。这个文件不会进仓库。")


def read_version(bump):
    if not os.path.exists(VERSION_FILE):
        v = {"versionCode": 1, "versionName": "1.0.0"}
    else:
        with open(VERSION_FILE, "r", encoding="utf-8") as f:
            v = json.load(f)
    if bump:
        v["versionCode"] = int(v.get("versionCode", 1)) + 1
        parts = str(v.get("versionName", "1.0.0")).split(".")
        while len(parts) < 3:
            parts.append("0")
        try:
            parts[-1] = str(int(parts[-1]) + 1)
        except ValueError:
            parts[-1] = "1"
        v["versionName"] = ".".join(parts)
        with open(VERSION_FILE, "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False, indent=2)
        print("版本号已提升到 v%s (code %s)" % (v["versionName"], v["versionCode"]))
    return v


def ensure_keystore():
    """首次构建生成签名；以后一直复用，换了就无法覆盖升级。"""
    if os.path.exists(KEYSTORE):
        return
    os.makedirs(os.path.dirname(KEYSTORE), exist_ok=True)
    print("  生成签名文件 keystore/tm3.jks（请妥善保存，升级必须用它）")
    run([
        os.path.join(JAVA_HOME, "bin", "keytool.exe"), "-genkeypair",
        "-keystore", KEYSTORE,
        "-alias", KS_ALIAS,
        "-keyalg", "RSA", "-keysize", "2048", "-validity", "10950",
        "-storepass", KS_PASS, "-keypass", KS_PASS,
        "-dname", "CN=SanYue Task, OU=Personal, O=Personal, L=Nanjing, C=CN",
    ])


def stage(v):
    """把工程拷进纯英文临时目录（路径安全），页面也在这里落位。"""
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    os.makedirs(WORK)
    shutil.copyfile(os.path.join(HERE, "AndroidManifest.xml"),
                    os.path.join(WORK, "AndroidManifest.xml"))
    shutil.copytree(os.path.join(HERE, "res"), os.path.join(WORK, "res"))
    shutil.copytree(os.path.join(HERE, "src"), os.path.join(WORK, "src"))
    os.makedirs(ASSETS)
    dst = os.path.join(ASSETS, "index.html")
    shutil.copyfile(APP_HTML, dst)

    # 把版本号写进页面，设置页能看到当前装的是哪一版
    with open(dst, "r", encoding="utf-8") as f:
        html = f.read()
    html = html.replace("__APP_VERSION__", "v%s (%s)" % (v["versionName"], v["versionCode"]))
    with open(dst, "w", encoding="utf-8") as f:
        f.write(html)

    # 签名文件也拷一份，避免 Java 工具在中文路径上出问题
    shutil.copyfile(KEYSTORE, os.path.join(WORK, "sign.jks"))
    print("  页面已放入 assets/index.html（%.1f KB）"
          % (os.path.getsize(os.path.join(ASSETS, "index.html")) / 1024.0))


def build(v):
    print("\n[1/7] 准备")
    if not os.path.exists(APP_HTML):
        die("找不到页面文件：%s" % APP_HTML)
    ensure_keystore()
    stage(v)
    for d in ["gen", "classes", "dex"]:
        os.makedirs(os.path.join(BUILD, d))

    aapt2 = os.path.join(BUILD_TOOLS, "aapt2.exe")
    manifest = os.path.join(WORK, "AndroidManifest.xml")
    res_dir = os.path.join(WORK, "res")

    print("[2/7] 编译资源 (aapt2 compile)")
    res_zip = os.path.join(BUILD, "res.zip")
    run([aapt2, "compile", "--dir", res_dir, "-o", res_zip])

    print("[3/7] 链接资源与清单 (aapt2 link)")
    base_apk = os.path.join(BUILD, "base.apk")
    gen_dir = os.path.join(BUILD, "gen")
    run([aapt2, "link",
         "-o", base_apk,
         "-I", ANDROID_JAR,
         "--manifest", manifest,
         "-R", res_zip,
         "-A", ASSETS,
         "--java", gen_dir,
         "--min-sdk-version", MIN_SDK,
         "--target-sdk-version", TARGET_SDK,
         "--version-code", str(v["versionCode"]),
         "--version-name", str(v["versionName"]),
         "--replace-version",
         "--auto-add-overlay"])

    print("[4/7] 编译 Java (javac)")
    classes = os.path.join(BUILD, "classes")
    srcs = []
    for root, _, files in os.walk(os.path.join(WORK, "src")):
        for f in files:
            if f.endswith(".java"):
                srcs.append(os.path.join(root, f))
    srcs.append(os.path.join(gen_dir, "com", "sdwen", "taskmanager", "R.java"))
    for s in srcs:
        if not os.path.exists(s):
            die("源文件缺失：%s" % s)
    run([os.path.join(JAVA_HOME, "bin", "javac.exe"),
         "-encoding", "UTF-8", "-source", "8", "-target", "8",
         "-bootclasspath", ANDROID_JAR, "-nowarn",
         "-d", classes] + srcs)

    print("[5/7] 转 dex (d8)")
    class_files = []
    for root, _, files in os.walk(classes):
        for f in files:
            if f.endswith(".class"):
                class_files.append(os.path.join(root, f))
    if not class_files:
        die("没有编译出 class 文件")
    dex_dir = os.path.join(BUILD, "dex")
    run(["cmd", "/c", os.path.join(BUILD_TOOLS, "d8.bat"),
         "--release", "--min-api", MIN_SDK,
         "--lib", ANDROID_JAR,
         "--output", dex_dir] + class_files)
    dex = os.path.join(dex_dir, "classes.dex")
    if not os.path.exists(dex):
        die("d8 没有产出 classes.dex")

    print("[6/7] 组装 APK")
    unaligned = os.path.join(BUILD, "unaligned.apk")
    with zipfile.ZipFile(base_apk, "r") as zin, \
            zipfile.ZipFile(unaligned, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            # 保留原压缩方式：resources.arsc 必须是 STORED，否则 Android 11+ 装不上
            info = zipfile.ZipInfo(item.filename, date_time=item.date_time)
            info.compress_type = item.compress_type
            info.external_attr = item.external_attr
            zout.writestr(info, zin.read(item.filename))
        with open(dex, "rb") as f:
            zout.writestr("classes.dex", f.read())

    aligned = os.path.join(BUILD, "aligned.apk")
    run([os.path.join(BUILD_TOOLS, "zipalign.exe"), "-f", "-p", "4", unaligned, aligned])

    print("[7/7] 签名 (apksigner)")
    signed = os.path.join(BUILD, "signed.apk")
    run(["cmd", "/c", os.path.join(BUILD_TOOLS, "apksigner.bat"), "sign",
         "--ks", os.path.join(WORK, "sign.jks"), "--ks-key-alias", KS_ALIAS,
         "--ks-pass", "pass:" + KS_PASS, "--key-pass", "pass:" + KS_PASS,
         "--v1-signing-enabled", "true", "--v2-signing-enabled", "true",
         "--v3-signing-enabled", "true",
         "--out", signed, aligned])

    os.makedirs(DIST, exist_ok=True)
    final = os.path.join(DIST, "三月任务管理-v%s.apk" % v["versionName"])
    if os.path.exists(final):
        os.remove(final)
    shutil.copyfile(signed, final)

    verify(final, v)
    return final


def verify(apk, v):
    print("\n[校验]")
    p = subprocess.run(["cmd", "/c", os.path.join(BUILD_TOOLS, "apksigner.bat"),
                        "verify", "--print-certs", apk],
                       env=env(), capture_output=True, text=True)
    ok_sign = p.returncode == 0
    print("  签名校验：" + ("通过" if ok_sign else "失败\n" + (p.stdout or "") + (p.stderr or "")))

    p2 = subprocess.run([os.path.join(BUILD_TOOLS, "aapt2.exe"), "dump", "badging", apk],
                        env=env(), capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    info = {}
    for line in (p2.stdout or "").splitlines():
        if line.startswith("package:"):
            for m in re.finditer(r"(\w+)=[\"']([^\"']*)[\"']", line):
                info[m.group(1)] = m.group(2)
        if line.startswith("sdkVersion") or line.startswith("targetSdkVersion"):
            print("  " + line.strip())
        if line.startswith("application-label"):
            print("  " + line.strip())

    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        arsc = z.getinfo("resources.arsc")
    size = os.path.getsize(apk) / 1024.0 / 1024.0

    print("  包名 %s / 版本 %s (code %s)"
          % (info.get("name"), info.get("versionName"), info.get("versionCode")))
    print("  classes.dex：%s" % ("有" if "classes.dex" in names else "缺失"))
    print("  assets/index.html：%s" % ("有" if "assets/index.html" in names else "缺失"))
    print("  resources.arsc：%s" % ("STORED（正确）" if arsc.compress_type == 0 else "被压缩（Android 11+ 会装不上）"))
    print("  签名方案：v1 / v2 / v3 均已开启")
    print("  体积：%.2f MB" % size)

    ok = ok_sign and "classes.dex" in names and "assets/index.html" in names and arsc.compress_type == 0
    print("\n%s" % ("[完成] " + apk if ok else "[注意] 产物可能有问题，请查看上面输出"))
    if not ok:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description="三月任务管理 APK 构建")
    ap.add_argument("--bump", action="store_true", help="构建前提升版本号")
    ap.add_argument("--clean", action="store_true", help="只清理中间产物")
    args = ap.parse_args()

    if args.clean:
        if os.path.exists(WORK):
            shutil.rmtree(WORK)
        print("已清理临时构建目录：" + WORK)
        return

    print("三月任务管理 · APK 构建")
    print("  SDK  : " + SDK)
    print("  JDK  : " + JAVA_HOME)
    print("  工作目录: " + WORK)
    check_tools()
    v = read_version(args.bump)
    print("  版本 : v%s (code %s)" % (v["versionName"], v["versionCode"]))
    build(v)


if __name__ == "__main__":
    main()
