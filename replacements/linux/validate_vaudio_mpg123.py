#!/usr/bin/env python3
"""Direct interface validation harness for replacement vaudio_miles.so (VAudio002 / libmpg123).

Generates known scratch WAV/MP3 fixtures under /var/tmp/l4d2-linux-vaudio-test/ using LAME,
loads /var/tmp/l4d2-linux-vaudio/vaudio_miles.so in a 32-bit C++ harness via
CreateInterface("VAudio002"), and validates:
  1. Factory creation + CreateMilesAudioEngine() == NULL fail-closed contract.
  2. 44100 Hz stereo 440/660 Hz MP3 decode: rate, channels, bits, duration, RMS,
     per-channel frequency estimate, GetPosition(), clean EOF, and SetPosition(0) rewind.
  3. 22050 Hz mono 880 Hz ID3v2-tagged MP3 decode: proves format comes from stream headers
     (not hardcoded defaults), duration, RMS, frequency estimate, clean EOF.
  4. Error handling: empty input, non-MPEG garbage input, NULL event handler, clean teardown.
"""
import math
import os
import struct
import subprocess
import wave
from pathlib import Path

SRC_ROOT = Path(os.environ.get("SRC_ROOT", "/var/tmp/l4d2-src"))
VAUDIO_DIR = Path(os.environ.get("VAUDIO_DIR", "/var/tmp/l4d2-linux-vaudio"))
CORE_DIR = Path(os.environ.get("CORE_DIR", "/var/tmp/l4d2-linux-core"))
OUT_DIR = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-vaudio-test"))


def make_wav(path: Path, rate: int, channels: int, secs: float, freqs: list[float], amp: float) -> None:
    n = int(rate * secs)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        buf = bytearray()
        for i in range(n):
            t = i / rate
            for ch in range(channels):
                s = int(amp * math.sin(2.0 * math.pi * freqs[ch] * t))
                buf.extend(struct.pack("<h", s))
        wf.writeframes(bytes(buf))


HARNESS_CPP = r"""
#include <dlfcn.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>

#include "tier1/interface.h"
#include "vaudio/ivaudio.h"

class CMemAudioStreamEvent : public IAudioStreamEvent {
public:
    CMemAudioStreamEvent(const uint8_t *data, size_t len)
        : m_data(data), m_len(len), m_pos(0) {}

    virtual int StreamRequestData(void *pBuffer, int nBytesRequested, int inByteRequested) {
        if (!pBuffer || nBytesRequested <= 0)
            return 0;
        if (inByteRequested >= 0) {
            m_pos = static_cast<size_t>(inByteRequested);
        }
        if (m_pos >= m_len)
            return 0;
        size_t avail = m_len - m_pos;
        size_t take = static_cast<size_t>(nBytesRequested);
        if (take > avail) take = avail;
        memcpy(pBuffer, m_data + m_pos, take);
        m_pos += take;
        return static_cast<int>(take);
    }

private:
    const uint8_t *m_data;
    size_t m_len;
    size_t m_pos;
};

static bool ReadFile(const char *path, std::vector<uint8_t> &out) {
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz < 0) { fclose(f); return false; }
    out.resize(static_cast<size_t>(sz));
    if (sz > 0 && fread(&out[0], 1, static_cast<size_t>(sz), f) != static_cast<size_t>(sz)) {
        fclose(f);
        return false;
    }
    fclose(f);
    return true;
}

static void AnalyzePCM(const std::vector<uint8_t> &pcm, int rate, int channels,
                       double &rmsOut, double &freqCh0, double &freqCh1) {
    size_t totalSamples = pcm.size() / 2;
    size_t frames = totalSamples / static_cast<size_t>(channels);
    const int16_t *s = reinterpret_cast<const int16_t *>(&pcm[0]);
    double sumSq = 0.0;
    for (size_t i = 0; i < totalSamples; ++i) {
        double v = static_cast<double>(s[i]);
        sumSq += v * v;
    }
    rmsOut = totalSamples > 0 ? sqrt(sumSq / static_cast<double>(totalSamples)) : 0.0;

    // Estimate frequency on middle 50% of stream via positive-going zero crossings
    size_t start = frames / 4;
    size_t end = (frames * 3) / 4;
    double dur = static_cast<double>(end - start) / static_cast<double>(rate);
    int zc0 = 0, zc1 = 0;
    for (size_t i = start + 1; i < end; ++i) {
        if (s[(i - 1) * channels] <= 0 && s[i * channels] > 0) ++zc0;
        if (channels >= 2 && s[(i - 1) * channels + 1] <= 0 && s[i * channels + 1] > 0) ++zc1;
    }
    freqCh0 = dur > 0.0 ? static_cast<double>(zc0) / dur : 0.0;
    freqCh1 = (channels >= 2 && dur > 0.0) ? static_cast<double>(zc1) / dur : 0.0;
}

static int TestValidMP3(IVAudio *vaudio, const char *label, const char *path,
                        int expectRate, int expectCh, double expectSecs,
                        double expectRms, double expectFreq0, double expectFreq1,
                        bool testRewind) {
    std::vector<uint8_t> mp3;
    if (!ReadFile(path, mp3)) {
        fprintf(stderr, "FAIL [%s]: could not read %s\n", label, path);
        return 1;
    }
    CMemAudioStreamEvent ev(&mp3[0], mp3.size());
    IAudioStream *stream = vaudio->CreateMP3StreamDecoder(&ev);
    if (!stream) {
        fprintf(stderr, "FAIL [%s]: CreateMP3StreamDecoder returned NULL\n", label);
        return 1;
    }

    int rate = stream->GetOutputRate();
    int ch = stream->GetOutputChannels();
    int bits = stream->GetOutputBits();

    std::vector<uint8_t> pcm;
    uint8_t chunk[4096];
    int calls = 0;
    while (true) {
        int n = stream->Decode(chunk, sizeof(chunk));
        if (n <= 0) break;
        pcm.insert(pcm.end(), chunk, chunk + n);
        ++calls;
    }
    // Verify clean EOF on subsequent decode call
    int postEof = stream->Decode(chunk, sizeof(chunk));
    unsigned int posAfter = stream->GetPosition();

    double rms = 0.0, f0 = 0.0, f1 = 0.0;
    AnalyzePCM(pcm, rate, ch, rms, f0, f1);
    double frames = static_cast<double>(pcm.size()) / static_cast<double>(ch * (bits / 8));
    double dur = rate > 0 ? frames / static_cast<double>(rate) : 0.0;

    printf("[%s] mp3=%zu B -> rate=%d ch=%d bits=%d decoded=%zu B (%.3fs, %d chunks) pos=%u postEof=%d rms=%.1f freq=(%.1f, %.1f) Hz\n",
           label, mp3.size(), rate, ch, bits, pcm.size(), dur, calls, posAfter, postEof, rms, f0, f1);

    int fail = 0;
    if (rate != expectRate) { fprintf(stderr, "FAIL [%s]: rate %d != %d\n", label, rate, expectRate); fail = 1; }
    if (ch != expectCh) { fprintf(stderr, "FAIL [%s]: ch %d != %d\n", label, ch, expectCh); fail = 1; }
    if (bits != 16) { fprintf(stderr, "FAIL [%s]: bits %d != 16\n", label, bits); fail = 1; }
    if (posAfter != pcm.size()) { fprintf(stderr, "FAIL [%s]: GetPosition %u != decoded %zu\n", label, posAfter, pcm.size()); fail = 1; }
    if (postEof != 0) { fprintf(stderr, "FAIL [%s]: post-EOF Decode returned %d\n", label, postEof); fail = 1; }
    if (fabs(dur - expectSecs) > 0.15) { fprintf(stderr, "FAIL [%s]: dur %.3fs vs expected %.3fs\n", label, dur, expectSecs); fail = 1; }
    if (fabs(rms - expectRms) > expectRms * 0.15) { fprintf(stderr, "FAIL [%s]: rms %.1f vs expected %.1f\n", label, rms, expectRms); fail = 1; }
    if (fabs(f0 - expectFreq0) > 15.0) { fprintf(stderr, "FAIL [%s]: freq0 %.1f vs expected %.1f\n", label, f0, expectFreq0); fail = 1; }
    if (expectCh >= 2 && fabs(f1 - expectFreq1) > 15.0) { fprintf(stderr, "FAIL [%s]: freq1 %.1f vs expected %.1f\n", label, f1, expectFreq1); fail = 1; }

    if (testRewind) {
        stream->SetPosition(0);
        std::vector<uint8_t> pcm2;
        while (true) {
            int n = stream->Decode(chunk, sizeof(chunk));
            if (n <= 0) break;
            pcm2.insert(pcm2.end(), chunk, chunk + n);
        }
        double rms2 = 0.0, rf0 = 0.0, rf1 = 0.0;
        AnalyzePCM(pcm2, rate, ch, rms2, rf0, rf1);
        printf("[%s/rewind] SetPosition(0) -> re-decoded=%zu B rms=%.1f freq=(%.1f, %.1f) Hz\n",
               label, pcm2.size(), rms2, rf0, rf1);
        if (pcm2.size() != pcm.size() || fabs(rms2 - rms) > 5.0) {
            fprintf(stderr, "FAIL [%s/rewind]: mismatch (%zu vs %zu B, rms %.1f vs %.1f)\n",
                    label, pcm2.size(), pcm.size(), rms2, rms);
            fail = 1;
        }
    }

    vaudio->DestroyMP3StreamDecoder(stream);
    return fail;
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "Usage: %s <vaudio_miles.so> <stereo44k.mp3> <mono22k_id3.mp3>\n", argv[0]);
        return 2;
    }
    void *h = dlopen(argv[1], RTLD_NOW);
    if (!h) {
        fprintf(stderr, "FAIL: dlopen(%s): %s\n", argv[1], dlerror());
        return 1;
    }
    CreateInterfaceFn fn = reinterpret_cast<CreateInterfaceFn>(dlsym(h, "CreateInterface"));
    if (!fn) {
        fprintf(stderr, "FAIL: dlsym(CreateInterface)\n");
        return 1;
    }
    int rc = -1;
    IVAudio *vaudio = static_cast<IVAudio *>(fn(VAUDIO_INTERFACE_VERSION, &rc));
    if (!vaudio || rc != IFACE_OK) {
        fprintf(stderr, "FAIL: CreateInterface(%s) -> %p rc=%d\n", VAUDIO_INTERFACE_VERSION, (void *)vaudio, rc);
        return 1;
    }
    printf("[factory] CreateInterface(%s) = %p (rc=%d)\n", VAUDIO_INTERFACE_VERSION, (void *)vaudio, rc);

    void *miles = vaudio->CreateMilesAudioEngine();
    printf("[factory] CreateMilesAudioEngine() = %p (expected NULL)\n", miles);
    vaudio->DestroyMilesAudioEngine(miles);
    if (miles != NULL) {
        fprintf(stderr, "FAIL: expected CreateMilesAudioEngine() == NULL\n");
        return 1;
    }

    int fail = 0;
    fail |= TestValidMP3(vaudio, "stereo_44100", argv[2], 44100, 2, 2.0, 11313.7, 440.0, 660.0, true);
    fail |= TestValidMP3(vaudio, "mono_22050_id3", argv[3], 22050, 1, 1.5, 9899.5, 880.0, 0.0, false);

    // Error / edge cases: empty stream, garbage stream, NULL event handler
    {
        uint8_t dummy = 0;
        CMemAudioStreamEvent emptyEv(&dummy, 0);
        IAudioStream *sEmpty = vaudio->CreateMP3StreamDecoder(&emptyEv);
        int nEmpty = -1;
        if (sEmpty) {
            uint8_t buf[1024];
            nEmpty = sEmpty->Decode(buf, sizeof(buf));
            vaudio->DestroyMP3StreamDecoder(sEmpty);
        }
        printf("[edge/empty] stream=%p decode=%d\n", (void *)sEmpty, nEmpty);
        if (sEmpty && nEmpty != 0) fail = 1;

        std::vector<uint8_t> garbage(4096);
        for (size_t i = 0; i < garbage.size(); ++i) garbage[i] = static_cast<uint8_t>((i * 37 + 13) & 0x7F);
        CMemAudioStreamEvent garbEv(&garbage[0], garbage.size());
        IAudioStream *sGarb = vaudio->CreateMP3StreamDecoder(&garbEv);
        int nGarb = -1;
        if (sGarb) {
            uint8_t buf[1024];
            nGarb = sGarb->Decode(buf, sizeof(buf));
            vaudio->DestroyMP3StreamDecoder(sGarb);
        }
        printf("[edge/garbage] stream=%p decode=%d\n", (void *)sGarb, nGarb);
        if (sGarb && nGarb != 0) fail = 1;

        IAudioStream *sNull = vaudio->CreateMP3StreamDecoder(NULL);
        int nNull = -1;
        if (sNull) {
            uint8_t buf[1024];
            nNull = sNull->Decode(buf, sizeof(buf));
            vaudio->DestroyMP3StreamDecoder(sNull);
        }
        printf("[edge/null_event] stream=%p decode=%d\n", (void *)sNull, nNull);
        if (sNull && nNull != 0) fail = 1;
    }

    dlclose(h);
    printf(fail == 0 ? "ALL VAUDIO_MILES MPG123 TESTS PASSED\n" : "VAUDIO_MILES MPG123 TESTS FAILED\n");
    return fail;
}
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wav_s = OUT_DIR / "tone_44k_stereo.wav"
    mp3_s = OUT_DIR / "tone_44k_stereo.mp3"
    wav_m = OUT_DIR / "tone_22k_mono.wav"
    mp3_m = OUT_DIR / "tone_22k_mono_id3.mp3"

    make_wav(wav_s, 44100, 2, 2.0, [440.0, 660.0], 16000.0)
    make_wav(wav_m, 22050, 1, 1.5, [880.0], 14000.0)

    subprocess.run(["lame", "--silent", "-b", "128", str(wav_s), str(mp3_s)], check=True)
    subprocess.run(
        ["lame", "--silent", "-b", "64", "--add-id3v2", "--tt", "TestTone", "--ta", "L4D2Test", str(wav_m), str(mp3_m)],
        check=True,
    )

    cpp = OUT_DIR / "test_vaudio_mpg123.cpp"
    exe = OUT_DIR / "test_vaudio_mpg123"
    cpp.write_text(HARNESS_CPP)

    subprocess.run(
        [
            "g++", "-m32", "-O2", "-std=gnu++98",
            f"-I{SRC_ROOT}/public", f"-I{SRC_ROOT}/public/tier0", f"-I{SRC_ROOT}/public/tier1",
            "-DLINUX=1", "-D_LINUX=1", "-DPOSIX=1", "-D_POSIX=1",
            str(cpp), "-ldl", "-lm", "-o", str(exe),
        ],
        check=True,
    )

    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{CORE_DIR}:{VAUDIO_DIR}"
    env["VAUDIO_TRACE"] = "1"
    subprocess.run([str(exe), str(VAUDIO_DIR / "vaudio_miles.so"), str(mp3_s), str(mp3_m)], env=env, check=True)


if __name__ == "__main__":
    main()
