#!/usr/bin/env python3
"""Direct Win32 MSVC 2010 interface validation for replacement unicode.dll & vaudio_miles.dll."""
import math
import os
import subprocess
from pathlib import Path

SRC_ROOT = Path(r"C:\Users\Administrator\repos\left-4-dead-2")
OUT_DIR = Path(os.environ.get("TEMP", r"C:\Temp")) / "l4d2-win-repl-out"
BUILD_DIR = Path(os.environ.get("TEMP", r"C:\Temp")) / "l4d2-win-repl-build"
VCVARS = r"C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\bin\vcvars32.bat"

HARNESS_CPP = r"""
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>

#include "tier1/interface.h"
#include "unicode/unicode.h"
#include "vaudio/ivaudio.h"

static LRESULT CALLBACK TestWndProc(HWND hWnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    return ::DefWindowProcW(hWnd, msg, wParam, lParam);
}

static int TestUnicodeDll(const char *dllPath) {
    HMODULE h = LoadLibraryA(dllPath);
    if (!h) { fprintf(stderr, "FAIL [unicode]: LoadLibraryA(%s) err=%lu\n", dllPath, GetLastError()); return 1; }
    CreateInterfaceFn fn = reinterpret_cast<CreateInterfaceFn>(GetProcAddress(h, "CreateInterface"));
    if (!fn) { fprintf(stderr, "FAIL [unicode]: GetProcAddress(CreateInterface)\n"); return 1; }

    int rc = -1;
    IUnicodeWindows *uni = static_cast<IUnicodeWindows *>(fn(VENGINE_UNICODEINTERFACE_VERSION, &rc));
    if (!uni || rc != IFACE_OK) {
        fprintf(stderr, "FAIL [unicode]: CreateInterface(%s) -> %p rc=%d\n", VENGINE_UNICODEINTERFACE_VERSION, (void*)uni, rc);
        return 1;
    }

    WNDCLASSW wc;
    memset(&wc, 0, sizeof(wc));
    wc.lpfnWndProc = TestWndProc;
    wc.hInstance = GetModuleHandleW(NULL);
    wc.lpszClassName = L"L4D2UnicodeTestClass";

    ATOM atom = uni->RegisterClassW(&wc);
    if (!atom) { fprintf(stderr, "FAIL [unicode]: RegisterClassW err=%lu\n", GetLastError()); return 1; }

    const wchar_t *kTitle = L"L4D2 Unicode Test \x03A9";
    HWND hwnd = uni->CreateWindowExW(0, L"L4D2UnicodeTestClass", kTitle, WS_OVERLAPPEDWINDOW,
                                     0, 0, 320, 240, NULL, NULL, wc.hInstance, NULL);
    if (!hwnd) { fprintf(stderr, "FAIL [unicode]: CreateWindowExW err=%lu\n", GetLastError()); return 1; }

    wchar_t gotTitle[128];
    memset(gotTitle, 0, sizeof(gotTitle));
    GetWindowTextW(hwnd, gotTitle, 128);
    int titleOk = (wcscmp(gotTitle, kTitle) == 0);

    LRESULT lr = uni->DefWindowProcW(hwnd, WM_NULL, 0, 0);
    DestroyWindow(hwnd);
    BOOL unreg = uni->UnregisterClassW(L"L4D2UnicodeTestClass", wc.hInstance);

    printf("[unicode] CreateInterface(%s)=%p atom=%u hwnd=%p title_match=%d DefWindowProcW(WM_NULL)=%ld unreg=%d\n",
           VENGINE_UNICODEINTERFACE_VERSION, (void*)uni, (unsigned)atom, (void*)hwnd, titleOk, (long)lr, (int)unreg);

    FreeLibrary(h);
    if (!titleOk || !unreg) return 1;
    return 0;
}

class CMemAudioStreamEvent : public IAudioStreamEvent {
public:
    CMemAudioStreamEvent(const unsigned char *data, size_t len) : m_data(data), m_len(len), m_pos(0) {}
    virtual int StreamRequestData(void *pBuffer, int nBytesRequested, int inByteRequested) {
        if (!pBuffer || nBytesRequested <= 0) return 0;
        if (inByteRequested >= 0) m_pos = static_cast<size_t>(inByteRequested);
        if (m_pos >= m_len) return 0;
        size_t avail = m_len - m_pos;
        size_t take = static_cast<size_t>(nBytesRequested);
        if (take > avail) take = avail;
        memcpy(pBuffer, m_data + m_pos, take);
        m_pos += take;
        return static_cast<int>(take);
    }
private:
    const unsigned char *m_data;
    size_t m_len;
    size_t m_pos;
};

static bool ReadFileBytes(const char *path, std::vector<unsigned char> &out) {
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz < 0) { fclose(f); return false; }
    out.resize(static_cast<size_t>(sz));
    if (sz > 0 && fread(&out[0], 1, static_cast<size_t>(sz), f) != static_cast<size_t>(sz)) {
        fclose(f); return false;
    }
    fclose(f);
    return true;
}

static void AnalyzePCM(const std::vector<unsigned char> &pcm, int rate, int ch,
                       double &rmsOut, double &f0, double &f1) {
    size_t nSamp = pcm.size() / 2;
    size_t frames = nSamp / static_cast<size_t>(ch);
    const short *s = reinterpret_cast<const short *>(&pcm[0]);
    double sumSq = 0.0;
    for (size_t i = 0; i < nSamp; ++i) sumSq += static_cast<double>(s[i]) * static_cast<double>(s[i]);
    rmsOut = nSamp > 0 ? sqrt(sumSq / static_cast<double>(nSamp)) : 0.0;
    size_t a = frames / 4, b = (frames * 3) / 4;
    double dur = static_cast<double>(b - a) / static_cast<double>(rate);
    int z0 = 0, z1 = 0;
    for (size_t i = a + 1; i < b; ++i) {
        if (s[(i - 1) * ch] <= 0 && s[i * ch] > 0) ++z0;
        if (ch >= 2 && s[(i - 1) * ch + 1] <= 0 && s[i * ch + 1] > 0) ++z1;
    }
    f0 = dur > 0 ? z0 / dur : 0;
    f1 = (ch >= 2 && dur > 0) ? z1 / dur : 0;
}

static int TestMp3(IVAudio *va, const char *label, const char *path,
                   int expRate, int expCh, double expSecs, double expRms, double expF0, double expF1, bool rewind) {
    std::vector<unsigned char> mp3;
    if (!ReadFileBytes(path, mp3)) { fprintf(stderr, "FAIL [%s]: cannot read %s\n", label, path); return 1; }
    CMemAudioStreamEvent ev(&mp3[0], mp3.size());
    IAudioStream *st = va->CreateMP3StreamDecoder(&ev);
    if (!st) { fprintf(stderr, "FAIL [%s]: CreateMP3StreamDecoder returned NULL\n", label); return 1; }

    int rate = st->GetOutputRate(), ch = st->GetOutputChannels(), bits = st->GetOutputBits();
    std::vector<unsigned char> pcm;
    unsigned char chunk[4096];
    int calls = 0;
    while (true) {
        int n = st->Decode(chunk, sizeof(chunk));
        if (n <= 0) break;
        pcm.insert(pcm.end(), chunk, chunk + n);
        ++calls;
    }
    int postEof = st->Decode(chunk, sizeof(chunk));
    unsigned int posAfter = st->GetPosition();
    double rms = 0, f0 = 0, f1 = 0;
    AnalyzePCM(pcm, rate, ch, rms, f0, f1);
    double dur = (rate > 0 && ch > 0) ? (double)pcm.size() / (double)(rate * ch * 2) : 0.0;

    printf("[%s] mp3=%u B -> rate=%d ch=%d bits=%d decoded=%u B (%.3fs, %d chunks) pos=%u postEof=%d rms=%.1f freq=(%.1f, %.1f) Hz\n",
           label, (unsigned)mp3.size(), rate, ch, bits, (unsigned)pcm.size(), dur, calls, posAfter, postEof, rms, f0, f1);

    int fail = 0;
    if (rate != expRate || ch != expCh || bits != 16 || posAfter != pcm.size() || postEof != 0) fail = 1;
    if (fabs(dur - expSecs) > 0.15 || fabs(rms - expRms) > expRms * 0.15) fail = 1;
    if (fabs(f0 - expF0) > 15.0 || (expCh >= 2 && fabs(f1 - expF1) > 15.0)) fail = 1;

    if (rewind) {
        st->SetPosition(0);
        std::vector<unsigned char> pcm2;
        while (true) {
            int n = st->Decode(chunk, sizeof(chunk));
            if (n <= 0) break;
            pcm2.insert(pcm2.end(), chunk, chunk + n);
        }
        double rms2 = 0, rf0 = 0, rf1 = 0;
        AnalyzePCM(pcm2, rate, ch, rms2, rf0, rf1);
        printf("[%s/rewind] SetPosition(0) -> re-decoded=%u B rms=%.1f freq=(%.1f, %.1f) Hz\n",
               label, (unsigned)pcm2.size(), rms2, rf0, rf1);
        if (pcm2.size() != pcm.size() || fabs(rms2 - rms) > 5.0) fail = 1;
    }

    va->DestroyMP3StreamDecoder(st);
    return fail;
}

static int TestVaudioDll(const char *dllPath, const char *mp3Stereo, const char *mp3Mono) {
    HMODULE h = LoadLibraryA(dllPath);
    if (!h) { fprintf(stderr, "FAIL [vaudio]: LoadLibraryA(%s) err=%lu\n", dllPath, GetLastError()); return 1; }
    CreateInterfaceFn fn = reinterpret_cast<CreateInterfaceFn>(GetProcAddress(h, "CreateInterface"));
    if (!fn) { fprintf(stderr, "FAIL [vaudio]: GetProcAddress(CreateInterface)\n"); return 1; }

    int rc = -1;
    IVAudio *va = static_cast<IVAudio *>(fn(VAUDIO_INTERFACE_VERSION, &rc));
    if (!va || rc != IFACE_OK) { fprintf(stderr, "FAIL [vaudio]: CreateInterface rc=%d\n", rc); return 1; }
    void *miles = va->CreateMilesAudioEngine();
    va->DestroyMilesAudioEngine(miles);
    printf("[vaudio] CreateInterface(%s)=%p (rc=%d) CreateMilesAudioEngine()=%p\n",
           VAUDIO_INTERFACE_VERSION, (void*)va, rc, miles);
    if (miles != NULL) return 1;

    int fail = 0;
    fail |= TestMp3(va, "stereo_44100", mp3Stereo, 44100, 2, 2.0, 11313.7, 440.0, 660.0, true);
    fail |= TestMp3(va, "mono_22050_id3", mp3Mono, 22050, 1, 1.5, 9899.5, 880.0, 0.0, false);

    // Edge cases: empty, garbage, NULL event handler -> must return NULL cleanly
    unsigned char dummy = 0;
    CMemAudioStreamEvent emptyEv(&dummy, 0);
    IAudioStream *sEmpty = va->CreateMP3StreamDecoder(&emptyEv);
    std::vector<unsigned char> garb(4096);
    for (size_t i = 0; i < garb.size(); ++i) garb[i] = static_cast<unsigned char>((i * 37 + 13) & 0x7F);
    CMemAudioStreamEvent garbEv(&garb[0], garb.size());
    IAudioStream *sGarb = va->CreateMP3StreamDecoder(&garbEv);
    IAudioStream *sNull = va->CreateMP3StreamDecoder(NULL);
    printf("[vaudio/edge] empty=%p garbage=%p null=%p (all expected NULL)\n", (void*)sEmpty, (void*)sGarb, (void*)sNull);
    if (sEmpty) { va->DestroyMP3StreamDecoder(sEmpty); fail = 1; }
    if (sGarb) { va->DestroyMP3StreamDecoder(sGarb); fail = 1; }
    if (sNull) { va->DestroyMP3StreamDecoder(sNull); fail = 1; }

    FreeLibrary(h);
    return fail;
}

int main(int argc, char **argv) {
    if (argc < 5) return 2;
    int fail = 0;
    fail |= TestUnicodeDll(argv[1]);
    fail |= TestVaudioDll(argv[2], argv[3], argv[4]);
    printf(fail == 0 ? "ALL WIN32 REPLACEMENT INTERFACE TESTS PASSED\n" : "WIN32 REPLACEMENT INTERFACE TESTS FAILED\n");
    return fail;
}
"""


def main() -> None:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    # Copy the two scratch LAME MP3s from WSL /var/tmp/l4d2-linux-vaudio-test/ into Windows %TEMP%
    mp3_s = BUILD_DIR / "tone_44k_stereo.mp3"
    mp3_m = BUILD_DIR / "tone_22k_mono_id3.mp3"
    subprocess.run(
        ["wsl", "-d", "Ubuntu", "--", "cp",
         "/var/tmp/l4d2-linux-vaudio-test/tone_44k_stereo.mp3",
         "/var/tmp/l4d2-linux-vaudio-test/tone_22k_mono_id3.mp3",
         f"/mnt/c/{str(BUILD_DIR)[3:].replace(os.sep, '/')}/"],
        check=True,
    )

    cpp = BUILD_DIR / "test_win32_repl.cpp"
    exe = BUILD_DIR / "test_win32_repl.exe"
    cpp.write_text(HARNESS_CPP)

    cmd = (
        f'"{VCVARS}" >nul 2>&1 && '
        f'cl /nologo /O2 /MT /W3 /EHsc /D_CRT_SECURE_NO_WARNINGS '
        f'/I"{SRC_ROOT}\\public" /I"{SRC_ROOT}\\public\\tier1" '
        f'"{cpp}" user32.lib /Fe"{exe}"'
    )
    subprocess.run(cmd, shell=True, check=True)
    subprocess.run(
        [str(exe), str(OUT_DIR / "unicode.dll"), str(OUT_DIR / "vaudio_miles.dll"), str(mp3_s), str(mp3_m)],
        check=True,
    )


if __name__ == "__main__":
    main()
