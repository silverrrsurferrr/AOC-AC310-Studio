// AC310 Studio Camera: a Windows 11 virtual camera (Media Foundation software camera source).
//
// Windows' camera service (Frame Server) loads this DLL whenever an app opens
// "AC310 Studio Camera". Frames come from AC310 Studio through a shared-memory block;
// when AC310 Studio isn't feeding it, a "waiting" card is shown instead.
//
// Exports (besides COM): AC310_Install / AC310_Uninstall, called by AC310 Studio's
// elevated "--install-camera" step to register the COM class and the virtual camera.

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <sddl.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mferror.h>
#include <mfvirtualcamera.h>
#include <ks.h>
#include <ksmedia.h>
#include <ksproxy.h>
#include <new>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#pragma comment(lib, "mfplat.lib")
#pragma comment(lib, "mfuuid.lib")
#pragma comment(lib, "mf.lib")
#pragma comment(lib, "mfsensorgroup.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "shlwapi.lib")

// {A919CA54-74B0-4075-A62A-6A047ECB184C}
static const GUID CLSID_AC310Camera = {0xa919ca54, 0x74b0, 0x4075, {0xa6, 0x2a, 0x6a, 0x04, 0x7e, 0xcb, 0x18, 0x4c}};
static const wchar_t* CLSID_STR = L"{A919CA54-74B0-4075-A62A-6A047ECB184C}";
static const wchar_t* FRIENDLY = L"AC310 Studio Camera";
static const DWORD VERSION = 1;

static HMODULE g_module = nullptr;
static volatile LONG g_objects = 0;
static volatile LONG g_locks = 0;

// ------------------------------------------------------------------ logging (C:\ProgramData\AC310 Studio\camera.log)

static void Log(const char* fmt, ...) {
    wchar_t path[MAX_PATH];
    if (!GetEnvironmentVariableW(L"ProgramData", path, MAX_PATH)) return;
    wcscat_s(path, L"\\AC310 Studio\\camera.log");
    HANDLE f = CreateFileW(path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS, 0, nullptr);
    if (f == INVALID_HANDLE_VALUE) return;
    LARGE_INTEGER sz;
    if (GetFileSizeEx(f, &sz) && sz.QuadPart > 512 * 1024) { CloseHandle(f); return; }
    char buf[600];
    SYSTEMTIME st; GetLocalTime(&st);
    int n = sprintf_s(buf, "%04d-%02d-%02d %02d:%02d:%02d.%03d [%lu] ", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, st.wMilliseconds, GetCurrentProcessId());
    va_list ap; va_start(ap, fmt);
    n += vsprintf_s(buf + n, sizeof(buf) - n - 3, fmt, ap);
    va_end(ap);
    buf[n++] = '\r'; buf[n++] = '\n';
    DWORD w; WriteFile(f, buf, n, &w, nullptr);
    CloseHandle(f);
}

template <class T> static void SafeRelease(T*& p) { if (p) { p->Release(); p = nullptr; } }

// ------------------------------------------------------------------ shared memory with AC310 Studio

#pragma pack(push, 8)
struct SharedHeader {           // 64 bytes; AC310 Studio's nativecam.py mirrors this layout
    uint32_t magic;             // 'A310'
    uint32_t version;
    uint32_t maxBytes;          // capacity of one frame slot
    uint32_t reserved0;
    volatile LONG consumers;    // streams currently delivering frames
    uint32_t reqWidth, reqHeight, reqFps;
    volatile LONG64 consumerTick;   // GetTickCount64() at the last sample request
    volatile LONG64 writerTick;     // set by AC310 Studio with each frame
    volatile LONG frameSeq;
    uint32_t frameWidth, frameHeight;
    uint32_t frameSlot;
};
#pragma pack(pop)
static_assert(sizeof(SharedHeader) == 64, "layout");
static const uint32_t MAGIC = 0x30313341;   // "A310"
static const DWORD HEADER_BYTES = 128;
static const uint32_t SLOT_BYTES = 1920 * 1080 * 3 / 2;
static const DWORD MAP_BYTES = HEADER_BYTES + 2 * SLOT_BYTES;

class Shared {
public:
    HANDLE map = nullptr;
    uint8_t* base = nullptr;
    SharedHeader* hdr() { return (SharedHeader*)base; }
    uint8_t* slot(uint32_t i) { return base + HEADER_BYTES + (size_t)(i & 1) * SLOT_BYTES; }

    bool Open() {
        if (base) return true;
        SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, FALSE};
        PSECURITY_DESCRIPTOR sd = nullptr;
        // Everyone (incl. the signed-in user's AC310 Studio) may read/write; low integrity allowed.
        if (ConvertStringSecurityDescriptorToSecurityDescriptorW(L"D:(A;;GA;;;WD)(A;;GA;;;SY)(A;;GA;;;LS)(A;;GA;;;AC)S:(ML;;NW;;;LW)", SDDL_REVISION_1, &sd, nullptr))
            sa.lpSecurityDescriptor = sd;
        const wchar_t* names[] = {L"Global\\AC310StudioCamera.v1", L"Local\\AC310StudioCamera.v1"};
        for (auto name : names) {
            map = CreateFileMappingW(INVALID_HANDLE_VALUE, sd ? &sa : nullptr, PAGE_READWRITE, 0, MAP_BYTES, name);
            if (!map) map = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, name);
            if (map) { Log("shared memory %ls ok", name); break; }
            Log("shared memory %ls failed: %lu", name, GetLastError());
        }
        if (sd) LocalFree(sd);
        if (!map) return false;
        base = (uint8_t*)MapViewOfFile(map, FILE_MAP_ALL_ACCESS, 0, 0, MAP_BYTES);
        if (!base) { CloseHandle(map); map = nullptr; return false; }
        SharedHeader* h = hdr();
        if (h->magic != MAGIC) {
            ZeroMemory(h, HEADER_BYTES);
            h->version = 1;
            h->maxBytes = SLOT_BYTES;
            h->magic = MAGIC;
        }
        return true;
    }
    void Close() {
        if (base) UnmapViewOfFile(base);
        if (map) CloseHandle(map);
        base = nullptr; map = nullptr;
    }
};

// ------------------------------------------------------------------ the "waiting" card (drawn with GDI once per size)

static void BgraToNv12(const uint8_t* bgra, int w, int h, uint8_t* dst) {
    uint8_t* Y = dst;
    uint8_t* UV = dst + (size_t)w * h;
    for (int y = 0; y < h; y++) {
        const uint8_t* p = bgra + (size_t)y * w * 4;
        for (int x = 0; x < w; x++) {
            int b = p[x * 4], g = p[x * 4 + 1], r = p[x * 4 + 2];
            Y[(size_t)y * w + x] = (uint8_t)(((66 * r + 129 * g + 25 * b + 128) >> 8) + 16);
        }
    }
    for (int y = 0; y < h / 2; y++) {
        const uint8_t* p = bgra + (size_t)(y * 2) * w * 4;
        for (int x = 0; x < w / 2; x++) {
            int b = p[x * 8], g = p[x * 8 + 1], r = p[x * 8 + 2];
            UV[(size_t)y * w + x * 2] = (uint8_t)(((-38 * r - 74 * g + 112 * b + 128) >> 8) + 128);
            UV[(size_t)y * w + x * 2 + 1] = (uint8_t)(((112 * r - 94 * g - 18 * b + 128) >> 8) + 128);
        }
    }
}

static void DrawCard(int w, int h, uint8_t* nv12) {
    BITMAPINFO bi = {};
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = w;
    bi.bmiHeader.biHeight = -h;
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    void* bits = nullptr;
    HDC dc = CreateCompatibleDC(nullptr);
    HBITMAP bmp = dc ? CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0) : nullptr;
    if (!bmp) {
        memset(nv12, 16, (size_t)w * h);
        memset(nv12 + (size_t)w * h, 128, (size_t)w * h / 2);
        if (dc) DeleteDC(dc);
        return;
    }
    HGDIOBJ old = SelectObject(dc, bmp);
    // background: dark vertical gradient
    for (int y = 0; y < h; y++) {
        uint32_t* row = (uint32_t*)bits + (size_t)y * w;
        int t = y * 255 / h;
        uint32_t c = (uint32_t)((14 - t * 6 / 255) | ((17 - t * 6 / 255) << 8) | ((20 - t * 6 / 255) << 16));
        for (int x = 0; x < w; x++) row[x] = c;
    }
    double u = h / 720.0;
    // accent ring (logo-like)
    HBRUSH acc = CreateSolidBrush(RGB(46, 229, 157));
    HBRUSH dark = CreateSolidBrush(RGB(6, 18, 13));
    HGDIOBJ ob = SelectObject(dc, acc);
    SelectObject(dc, GetStockObject(NULL_PEN));
    int cx = w / 2, cy = (int)(h / 2 - 95 * u), r = (int)(44 * u);
    RoundRect(dc, cx - r, cy - r, cx + r, cy + r, (int)(26 * u), (int)(26 * u));
    SelectObject(dc, dark);
    Ellipse(dc, cx - (int)(20 * u), cy - (int)(20 * u), cx + (int)(20 * u), cy + (int)(20 * u));
    SelectObject(dc, ob);
    DeleteObject(acc); DeleteObject(dark);
    SetBkMode(dc, TRANSPARENT);
    HFONT big = CreateFontW((int)(46 * u), 0, 0, 0, FW_BOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
    HFONT fsmall = CreateFontW((int)(24 * u), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
    RECT rc = {0, (int)(h / 2 - 20 * u), w, (int)(h / 2 + 40 * u)};
    SelectObject(dc, big);
    SetTextColor(dc, RGB(255, 255, 255));
    DrawTextW(dc, L"AC310 Studio Camera", -1, &rc, DT_CENTER | DT_SINGLELINE | DT_VCENTER);
    SelectObject(dc, fsmall);
    SetTextColor(dc, RGB(170, 182, 188));
    RECT rc2 = {0, (int)(h / 2 + 50 * u), w, (int)(h / 2 + 90 * u)};
    DrawTextW(dc, L"Waiting for AC310 Studio\x2026", -1, &rc2, DT_CENTER | DT_SINGLELINE | DT_VCENTER);
    RECT rc3 = {0, (int)(h / 2 + 88 * u), w, (int)(h / 2 + 128 * u)};
    DrawTextW(dc, L"Turn on \x201C" L"Corrected camera\x201D in the app or its tray icon", -1, &rc3, DT_CENTER | DT_SINGLELINE | DT_VCENTER);
    GdiFlush();
    BgraToNv12((const uint8_t*)bits, w, h, nv12);
    DeleteObject(big); DeleteObject(fsmall);
    SelectObject(dc, old);
    DeleteObject(bmp);
    DeleteDC(dc);
}

static void ScaleNv12(const uint8_t* src, int sw, int sh, uint8_t* dst, int dw, int dh) {
    for (int y = 0; y < dh; y++) {
        const uint8_t* s = src + (size_t)(y * sh / dh) * sw;
        uint8_t* d = dst + (size_t)y * dw;
        for (int x = 0; x < dw; x++) d[x] = s[x * sw / dw];
    }
    const uint8_t* suv = src + (size_t)sw * sh;
    uint8_t* duv = dst + (size_t)dw * dh;
    for (int y = 0; y < dh / 2; y++) {
        const uint16_t* s = (const uint16_t*)(suv + (size_t)(y * (sh / 2) / (dh / 2)) * sw);
        uint16_t* d = (uint16_t*)(duv + (size_t)y * dw);
        for (int x = 0; x < dw / 2; x++) d[x] = s[x * (sw / 2) / (dw / 2)];
    }
}

// ------------------------------------------------------------------ the stream

class Source;

class Stream : public IMFMediaStream2, public IKsControl {
public:
    Stream(Source* src, IMFStreamDescriptor* sd) : m_ref(1), m_source(src), m_sd(sd) {
        InterlockedIncrement(&g_objects);
        InitializeCriticalSection(&m_cs);
        m_sd->AddRef();
    }
    HRESULT Init() {
        HRESULT hr = MFCreateEventQueue(&m_queue);
        if (FAILED(hr)) return hr;
        hr = MFCreateAttributes(&m_attrs, 8);
        if (FAILED(hr)) return hr;
        SetCaptureAttributes(m_attrs);
        return S_OK;
    }
    static void SetCaptureAttributes(IMFAttributes* a) {
        a->SetGUID(MF_DEVICESTREAM_STREAM_CATEGORY, PINNAME_VIDEO_CAPTURE);
        a->SetUINT32(MF_DEVICESTREAM_STREAM_ID, 0);
        a->SetUINT32(MF_DEVICESTREAM_FRAMESERVER_SHARED, 1);
        a->SetUINT32(MF_DEVICESTREAM_ATTRIBUTE_FRAMESOURCE_TYPES, MFFrameSourceTypes_Color);
    }
    IMFAttributes* Attributes() { return m_attrs; }

    // IUnknown
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == __uuidof(IMFMediaStream) || riid == __uuidof(IMFMediaStream2) || riid == __uuidof(IMFMediaEventGenerator))
            *ppv = static_cast<IMFMediaStream2*>(this);
        else if (riid == __uuidof(IKsControl))
            *ppv = static_cast<IKsControl*>(this);
        else { *ppv = nullptr; return E_NOINTERFACE; }
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&m_ref); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG r = InterlockedDecrement(&m_ref);
        if (!r) delete this;
        return r;
    }

    // IMFMediaEventGenerator
    STDMETHODIMP GetEvent(DWORD flags, IMFMediaEvent** e) override {
        IMFMediaEventQueue* q;
        EnterCriticalSection(&m_cs); q = m_queue; if (q) q->AddRef(); LeaveCriticalSection(&m_cs);
        if (!q) return MF_E_SHUTDOWN;
        HRESULT hr = q->GetEvent(flags, e);
        q->Release();
        return hr;
    }
    STDMETHODIMP BeginGetEvent(IMFAsyncCallback* cb, IUnknown* st) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_queue ? m_queue->BeginGetEvent(cb, st) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP EndGetEvent(IMFAsyncResult* r, IMFMediaEvent** e) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_queue ? m_queue->EndGetEvent(r, e) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP QueueEvent(MediaEventType t, REFGUID g, HRESULT s, const PROPVARIANT* v) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_queue ? m_queue->QueueEventParamVar(t, g, s, v) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }

    // IMFMediaStream
    STDMETHODIMP GetMediaSource(IMFMediaSource** pp) override;
    STDMETHODIMP GetStreamDescriptor(IMFStreamDescriptor** pp) override {
        if (!pp) return E_POINTER;
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_sd ? (*pp = m_sd, m_sd->AddRef(), S_OK) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP RequestSample(IUnknown* token) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = S_OK;
        if (!m_queue) hr = MF_E_SHUTDOWN;
        else if (m_state != MF_STREAM_STATE_RUNNING) hr = MF_E_MEDIA_SOURCE_WRONGSTATE;
        else {
            if (m_pending < 16) {
                if (token) token->AddRef();
                m_tokens[(m_head + m_pending) % 16] = token;
                m_pending++;
                SetEvent(m_wake);
            }
        }
        LeaveCriticalSection(&m_cs);
        return hr;
    }

    // IMFMediaStream2
    STDMETHODIMP SetStreamState(MF_STREAM_STATE s) override {
        EnterCriticalSection(&m_cs);
        bool run = s == MF_STREAM_STATE_RUNNING;
        m_state = s;
        LeaveCriticalSection(&m_cs);
        if (run) StartWorker(); else StopWorker();
        return S_OK;
    }
    STDMETHODIMP GetStreamState(MF_STREAM_STATE* s) override {
        if (!s) return E_POINTER;
        EnterCriticalSection(&m_cs); *s = m_state; LeaveCriticalSection(&m_cs);
        return S_OK;
    }

    // IKsControl: no custom properties
    STDMETHODIMP KsProperty(PKSPROPERTY, ULONG, LPVOID, ULONG, ULONG*) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
    STDMETHODIMP KsMethod(PKSMETHOD, ULONG, LPVOID, ULONG, ULONG*) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
    STDMETHODIMP KsEvent(PKSEVENT, ULONG, LPVOID, ULONG, ULONG*) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }

    // control from the source
    HRESULT Start() {
        IMFMediaTypeHandler* th = nullptr;
        IMFMediaType* mt = nullptr;
        HRESULT hr = m_sd->GetMediaTypeHandler(&th);
        if (SUCCEEDED(hr)) hr = th->GetCurrentMediaType(&mt);
        if (SUCCEEDED(hr)) {
            UINT32 w = 0, h = 0, n = 30, d = 1;
            MFGetAttributeSize(mt, MF_MT_FRAME_SIZE, &w, &h);
            MFGetAttributeRatio(mt, MF_MT_FRAME_RATE, &n, &d);
            m_w = (int)w; m_h = (int)h;
            m_interval = d ? 10000000LL * d / (n ? n : 30) : 333333;
            Log("stream start %dx%d @ %u/%u", m_w, m_h, n, d);
        }
        SafeRelease(mt); SafeRelease(th);
        if (FAILED(hr)) return hr;
        EnterCriticalSection(&m_cs);
        m_state = MF_STREAM_STATE_RUNNING;
        LeaveCriticalSection(&m_cs);
        StartWorker();
        return QueueEvent(MEStreamStarted, GUID_NULL, S_OK, nullptr);
    }
    HRESULT Stop() {
        EnterCriticalSection(&m_cs);
        m_state = MF_STREAM_STATE_STOPPED;
        LeaveCriticalSection(&m_cs);
        StopWorker();
        return QueueEvent(MEStreamStopped, GUID_NULL, S_OK, nullptr);
    }
    void Shutdown() {
        StopWorker();
        EnterCriticalSection(&m_cs);
        if (m_queue) m_queue->Shutdown();
        SafeRelease(m_queue);
        SafeRelease(m_sd);
        SafeRelease(m_attrs);
        m_state = MF_STREAM_STATE_STOPPED;
        LeaveCriticalSection(&m_cs);
    }

private:
    ~Stream() {
        StopWorker();
        SafeRelease(m_queue); SafeRelease(m_sd); SafeRelease(m_attrs);
        delete[] m_card;
        DeleteCriticalSection(&m_cs);
        InterlockedDecrement(&g_objects);
    }

    void StartWorker() {
        if (m_thread) return;
        m_stop = false;
        m_wake = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        if (m_shared.Open()) InterlockedIncrement(&m_shared.hdr()->consumers);
        AddRef();
        m_thread = CreateThread(nullptr, 0, ThreadProc, this, 0, nullptr);
    }
    void StopWorker() {
        HANDLE t = m_thread;
        if (!t) return;
        m_stop = true;
        SetEvent(m_wake);
        if (GetCurrentThreadId() != GetThreadId(t)) WaitForSingleObject(t, 3000);
        CloseHandle(t);
        m_thread = nullptr;
        CloseHandle(m_wake); m_wake = nullptr;
        EnterCriticalSection(&m_cs);
        while (m_pending) { SafeRelease(m_tokens[m_head]); m_head = (m_head + 1) % 16; m_pending--; }
        LeaveCriticalSection(&m_cs);
        if (m_shared.base) {
            InterlockedDecrement(&m_shared.hdr()->consumers);
            m_shared.Close();
        }
    }
    static DWORD WINAPI ThreadProc(void* p) {
        Stream* s = (Stream*)p;
        s->Run();
        s->Release();
        return 0;
    }

    void Run() {
        LONGLONG next = MFGetSystemTime();
        while (!m_stop) {
            WaitForSingleObject(m_wake, 50);
            if (m_stop) break;
            for (;;) {
                IUnknown* token = nullptr;
                EnterCriticalSection(&m_cs);
                bool have = m_pending > 0 && m_state == MF_STREAM_STATE_RUNNING;
                if (have) { token = m_tokens[m_head]; m_tokens[m_head] = nullptr; m_head = (m_head + 1) % 16; m_pending--; }
                LeaveCriticalSection(&m_cs);
                if (!have) break;
                // pace delivery to the frame rate
                LONGLONG now = MFGetSystemTime();
                if (next > now) {
                    DWORD ms = (DWORD)((next - now) / 10000);
                    if (ms) Sleep(ms);
                }
                now = MFGetSystemTime();
                next = (next + m_interval < now) ? now + m_interval : next + m_interval;
                Deliver(token, now);
                SafeRelease(token);
                if (m_stop) break;
            }
        }
    }

    void Fill(uint8_t* dst) {
        const size_t bytes = (size_t)m_w * m_h * 3 / 2;
        SharedHeader* h = m_shared.base ? m_shared.hdr() : nullptr;
        if (!h && m_shared.Open()) { h = m_shared.hdr(); InterlockedIncrement(&h->consumers); }
        if (h) {
            h->reqWidth = (uint32_t)m_w; h->reqHeight = (uint32_t)m_h; h->reqFps = (uint32_t)(10000000 / (m_interval ? m_interval : 333333));
            InterlockedExchange64(&h->consumerTick, (LONG64)GetTickCount64());
            LONG64 age = (LONG64)GetTickCount64() - h->writerTick;
            if (h->frameSeq && age >= 0 && age < 1500 && h->frameWidth && h->frameHeight &&
                (size_t)h->frameWidth * h->frameHeight * 3 / 2 <= SLOT_BYTES) {
                const uint8_t* src = m_shared.slot(h->frameSlot);
                if ((int)h->frameWidth == m_w && (int)h->frameHeight == m_h) memcpy(dst, src, bytes);
                else ScaleNv12(src, (int)h->frameWidth, (int)h->frameHeight, dst, m_w, m_h);
                return;
            }
        }
        if (!m_card || m_cardW != m_w || m_cardH != m_h) {
            delete[] m_card;
            m_card = new (std::nothrow) uint8_t[bytes];
            m_cardW = m_w; m_cardH = m_h;
            if (m_card) DrawCard(m_w, m_h, m_card);
        }
        if (m_card) memcpy(dst, m_card, bytes);
        else { memset(dst, 16, (size_t)m_w * m_h); memset(dst + (size_t)m_w * m_h, 128, (size_t)m_w * m_h / 2); }
    }

    void Deliver(IUnknown* token, LONGLONG now) {
        const DWORD bytes = (DWORD)((size_t)m_w * m_h * 3 / 2);
        IMFSample* sample = nullptr;
        IMFMediaBuffer* buf = nullptr;
        HRESULT hr = MFCreateMemoryBuffer(bytes, &buf);
        if (SUCCEEDED(hr)) {
            BYTE* p = nullptr;
            hr = buf->Lock(&p, nullptr, nullptr);
            if (SUCCEEDED(hr)) { Fill(p); buf->Unlock(); buf->SetCurrentLength(bytes); }
        }
        if (SUCCEEDED(hr)) hr = MFCreateSample(&sample);
        if (SUCCEEDED(hr)) hr = sample->AddBuffer(buf);
        if (SUCCEEDED(hr)) {
            sample->SetSampleTime(now);
            sample->SetSampleDuration(m_interval);
            sample->SetUINT32(MFSampleExtension_CleanPoint, 1);
            if (token) sample->SetUnknown(MFSampleExtension_Token, token);
            PROPVARIANT v; PropVariantInit(&v);
            v.vt = VT_UNKNOWN; v.punkVal = sample;
            QueueEvent(MEMediaSample, GUID_NULL, S_OK, &v);
        }
        if (FAILED(hr) && !m_loggedFail) { Log("deliver failed 0x%08lx", hr); m_loggedFail = true; }
        SafeRelease(buf);
        SafeRelease(sample);
    }

    volatile LONG m_ref;
    CRITICAL_SECTION m_cs;
    Source* m_source;
    IMFStreamDescriptor* m_sd;
    IMFMediaEventQueue* m_queue = nullptr;
    IMFAttributes* m_attrs = nullptr;
    MF_STREAM_STATE m_state = MF_STREAM_STATE_STOPPED;
    IUnknown* m_tokens[16] = {};
    int m_head = 0, m_pending = 0;
    HANDLE m_thread = nullptr, m_wake = nullptr;
    volatile bool m_stop = false;
    int m_w = 1280, m_h = 720;
    LONGLONG m_interval = 333333;
    Shared m_shared;
    uint8_t* m_card = nullptr;
    int m_cardW = 0, m_cardH = 0;
    bool m_loggedFail = false;
};

// ------------------------------------------------------------------ the media source

class Source : public IMFMediaSourceEx, public IMFGetService, public IKsControl, public IMFSampleAllocatorControl {
public:
    Source() : m_ref(1) { InterlockedIncrement(&g_objects); InitializeCriticalSection(&m_cs); }

    HRESULT Init() {
        HRESULT hr = MFCreateEventQueue(&m_queue);
        if (FAILED(hr)) return hr;
        hr = MFCreateAttributes(&m_attrs, 4);
        if (FAILED(hr)) return hr;
        static const struct { UINT32 w, h; } sizes[] = {{1920, 1080}, {1280, 720}, {960, 540}, {640, 360}};
        const int N = sizeof(sizes) / sizeof(sizes[0]);
        IMFMediaType* types[N] = {};
        for (int i = 0; i < N && SUCCEEDED(hr); i++) {
            hr = MFCreateMediaType(&types[i]);
            if (FAILED(hr)) break;
            IMFMediaType* t = types[i];
            t->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
            t->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_NV12);
            MFSetAttributeSize(t, MF_MT_FRAME_SIZE, sizes[i].w, sizes[i].h);
            MFSetAttributeRatio(t, MF_MT_FRAME_RATE, 30, 1);
            MFSetAttributeRatio(t, MF_MT_FRAME_RATE_RANGE_MAX, 30, 1);
            MFSetAttributeRatio(t, MF_MT_FRAME_RATE_RANGE_MIN, 30, 1);
            MFSetAttributeRatio(t, MF_MT_PIXEL_ASPECT_RATIO, 1, 1);
            t->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
            t->SetUINT32(MF_MT_ALL_SAMPLES_INDEPENDENT, TRUE);
            t->SetUINT32(MF_MT_FIXED_SIZE_SAMPLES, TRUE);
            t->SetUINT32(MF_MT_DEFAULT_STRIDE, sizes[i].w);
            t->SetUINT32(MF_MT_SAMPLE_SIZE, sizes[i].w * sizes[i].h * 3 / 2);
            t->SetUINT32(MF_MT_AVG_BITRATE, sizes[i].w * sizes[i].h * 12 * 30);
        }
        IMFStreamDescriptor* sd = nullptr;
        if (SUCCEEDED(hr)) hr = MFCreateStreamDescriptor(0, N, types, &sd);
        if (SUCCEEDED(hr)) {
            IMFMediaTypeHandler* th = nullptr;
            if (SUCCEEDED(sd->GetMediaTypeHandler(&th))) { th->SetCurrentMediaType(types[1]); th->Release(); }
            Stream::SetCaptureAttributes(sd);
            hr = MFCreatePresentationDescriptor(1, &sd, &m_pd);
        }
        if (SUCCEEDED(hr)) hr = m_pd->SelectStream(0);
        if (SUCCEEDED(hr)) {
            m_stream = new (std::nothrow) Stream(this, sd);
            hr = m_stream ? m_stream->Init() : E_OUTOFMEMORY;
        }
        SafeRelease(sd);
        for (int i = 0; i < N; i++) SafeRelease(types[i]);
        Log("source init 0x%08lx", hr);
        return hr;
    }

    // IUnknown
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == __uuidof(IMFMediaSource) || riid == __uuidof(IMFMediaSourceEx) || riid == __uuidof(IMFMediaEventGenerator))
            *ppv = static_cast<IMFMediaSourceEx*>(this);
        else if (riid == __uuidof(IMFGetService)) *ppv = static_cast<IMFGetService*>(this);
        else if (riid == __uuidof(IKsControl)) *ppv = static_cast<IKsControl*>(this);
        else if (riid == __uuidof(IMFSampleAllocatorControl)) *ppv = static_cast<IMFSampleAllocatorControl*>(this);
        else { *ppv = nullptr; return E_NOINTERFACE; }
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&m_ref); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG r = InterlockedDecrement(&m_ref);
        if (!r) delete this;
        return r;
    }

    // IMFMediaEventGenerator
    STDMETHODIMP GetEvent(DWORD flags, IMFMediaEvent** e) override {
        IMFMediaEventQueue* q;
        EnterCriticalSection(&m_cs); q = m_queue; if (q) q->AddRef(); LeaveCriticalSection(&m_cs);
        if (!q) return MF_E_SHUTDOWN;
        HRESULT hr = q->GetEvent(flags, e);
        q->Release();
        return hr;
    }
    STDMETHODIMP BeginGetEvent(IMFAsyncCallback* cb, IUnknown* st) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_queue ? m_queue->BeginGetEvent(cb, st) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP EndGetEvent(IMFAsyncResult* r, IMFMediaEvent** e) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_queue ? m_queue->EndGetEvent(r, e) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP QueueEvent(MediaEventType t, REFGUID g, HRESULT s, const PROPVARIANT* v) override {
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_queue ? m_queue->QueueEventParamVar(t, g, s, v) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }

    // IMFMediaSource
    STDMETHODIMP GetCharacteristics(DWORD* c) override {
        if (!c) return E_POINTER;
        *c = MFMEDIASOURCE_IS_LIVE;
        return m_queue ? S_OK : MF_E_SHUTDOWN;
    }
    STDMETHODIMP CreatePresentationDescriptor(IMFPresentationDescriptor** pp) override {
        if (!pp) return E_POINTER;
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_pd ? m_pd->Clone(pp) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP Start(IMFPresentationDescriptor* pd, const GUID* fmt, const PROPVARIANT* start) override {
        if (!pd) return E_INVALIDARG;
        if (fmt && *fmt != GUID_NULL) return MF_E_UNSUPPORTED_TIME_FORMAT;
        EnterCriticalSection(&m_cs);
        if (!m_queue) { LeaveCriticalSection(&m_cs); return MF_E_SHUTDOWN; }
        // apply the media type the app chose to our stream descriptor
        DWORD count = 0;
        HRESULT hr = pd->GetStreamDescriptorCount(&count);
        for (DWORD i = 0; SUCCEEDED(hr) && i < count; i++) {
            BOOL sel = FALSE;
            IMFStreamDescriptor* sd = nullptr;
            if (FAILED(pd->GetStreamDescriptorByIndex(i, &sel, &sd))) continue;
            DWORD id = 0;
            sd->GetStreamIdentifier(&id);
            if (id == 0 && sel) {
                IMFMediaTypeHandler *th = nullptr, *mine = nullptr;
                IMFMediaType* mt = nullptr;
                IMFStreamDescriptor* own = nullptr;
                BOOL s2;
                if (SUCCEEDED(sd->GetMediaTypeHandler(&th)) && SUCCEEDED(th->GetCurrentMediaType(&mt)) &&
                    SUCCEEDED(m_pd->GetStreamDescriptorByIndex(0, &s2, &own)) && SUCCEEDED(own->GetMediaTypeHandler(&mine)))
                    mine->SetCurrentMediaType(mt);
                SafeRelease(mine); SafeRelease(own); SafeRelease(mt); SafeRelease(th);
                m_pd->SelectStream(0);
            }
            sd->Release();
        }
        bool first = !m_started;
        m_started = true;
        Stream* st = m_stream;
        if (st) st->AddRef();
        LeaveCriticalSection(&m_cs);
        if (!st) return MF_E_SHUTDOWN;
        PROPVARIANT v; PropVariantInit(&v);
        v.vt = VT_UNKNOWN; v.punkVal = static_cast<IMFMediaStream2*>(st);
        hr = QueueEvent(first ? MENewStream : MEUpdatedStream, GUID_NULL, S_OK, &v);
        if (SUCCEEDED(hr)) hr = st->Start();
        PROPVARIANT t; PropVariantInit(&t);
        if (start && start->vt == VT_I8) t = *start; else { t.vt = VT_I8; t.hVal.QuadPart = MFGetSystemTime(); }
        if (SUCCEEDED(hr)) hr = QueueEvent(MESourceStarted, GUID_NULL, S_OK, &t);
        st->Release();
        Log("source start 0x%08lx", hr);
        return hr;
    }
    STDMETHODIMP Stop() override {
        Stream* st;
        EnterCriticalSection(&m_cs);
        if (!m_queue) { LeaveCriticalSection(&m_cs); return MF_E_SHUTDOWN; }
        st = m_stream; if (st) st->AddRef();
        LeaveCriticalSection(&m_cs);
        if (st) { st->Stop(); st->Release(); }
        Log("source stop");
        return QueueEvent(MESourceStopped, GUID_NULL, S_OK, nullptr);
    }
    STDMETHODIMP Pause() override { return MF_E_INVALID_STATE_TRANSITION; }
    STDMETHODIMP Shutdown() override {
        Stream* st;
        EnterCriticalSection(&m_cs);
        if (m_queue) m_queue->Shutdown();
        SafeRelease(m_queue);
        st = m_stream; m_stream = nullptr;
        SafeRelease(m_pd);
        SafeRelease(m_attrs);
        SafeRelease(m_allocator);
        LeaveCriticalSection(&m_cs);
        if (st) { st->Shutdown(); st->Release(); }
        Log("source shutdown");
        return S_OK;
    }

    // IMFMediaSourceEx
    STDMETHODIMP GetSourceAttributes(IMFAttributes** pp) override {
        if (!pp) return E_POINTER;
        EnterCriticalSection(&m_cs);
        HRESULT hr = m_attrs ? (*pp = m_attrs, m_attrs->AddRef(), S_OK) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP GetStreamAttributes(DWORD id, IMFAttributes** pp) override {
        if (!pp) return E_POINTER;
        if (id != 0) return MF_E_INVALIDSTREAMNUMBER;
        EnterCriticalSection(&m_cs);
        IMFAttributes* a = m_stream ? m_stream->Attributes() : nullptr;
        HRESULT hr = a ? (*pp = a, a->AddRef(), S_OK) : MF_E_SHUTDOWN;
        LeaveCriticalSection(&m_cs);
        return hr;
    }
    STDMETHODIMP SetD3DManager(IUnknown*) override { return S_OK; }

    // IMFGetService
    STDMETHODIMP GetService(REFGUID, REFIID, LPVOID* pp) override { if (pp) *pp = nullptr; return MF_E_UNSUPPORTED_SERVICE; }

    // IKsControl
    STDMETHODIMP KsProperty(PKSPROPERTY, ULONG, LPVOID, ULONG, ULONG*) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
    STDMETHODIMP KsMethod(PKSMETHOD, ULONG, LPVOID, ULONG, ULONG*) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
    STDMETHODIMP KsEvent(PKSEVENT, ULONG, LPVOID, ULONG, ULONG*) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }

    // IMFSampleAllocatorControl: we hand out system-memory samples of our own
    STDMETHODIMP SetDefaultAllocator(DWORD, IUnknown* a) override {
        EnterCriticalSection(&m_cs);
        SafeRelease(m_allocator);
        m_allocator = a; if (a) a->AddRef();
        LeaveCriticalSection(&m_cs);
        return S_OK;
    }
    STDMETHODIMP GetAllocatorUsage(DWORD id, DWORD* inId, MFSampleAllocatorUsage* usage) override {
        if (!inId || !usage) return E_POINTER;
        *inId = id;
        *usage = MFSampleAllocatorUsage_UsesCustomAllocator;
        return S_OK;
    }

private:
    ~Source() {
        SafeRelease(m_queue); SafeRelease(m_pd); SafeRelease(m_attrs); SafeRelease(m_allocator);
        if (m_stream) m_stream->Release();
        DeleteCriticalSection(&m_cs);
        InterlockedDecrement(&g_objects);
    }
    volatile LONG m_ref;
    CRITICAL_SECTION m_cs;
    IMFMediaEventQueue* m_queue = nullptr;
    IMFPresentationDescriptor* m_pd = nullptr;
    IMFAttributes* m_attrs = nullptr;
    IUnknown* m_allocator = nullptr;
    Stream* m_stream = nullptr;
    bool m_started = false;
};

STDMETHODIMP Stream::GetMediaSource(IMFMediaSource** pp) {
    if (!pp) return E_POINTER;
    EnterCriticalSection(&m_cs);
    HRESULT hr = (m_queue && m_source) ? m_source->QueryInterface(IID_PPV_ARGS(pp)) : MF_E_SHUTDOWN;
    LeaveCriticalSection(&m_cs);
    return hr;
}

// ------------------------------------------------------------------ IMFActivate (what Frame Server creates)

#define FWD(name, args, call) STDMETHODIMP name args override { return m_attrs->name call; }

class Activator : public IMFActivate {
public:
    Activator() : m_ref(1) { InterlockedIncrement(&g_objects); }
    HRESULT Init() { return MFCreateAttributes(&m_attrs, 4); }

    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == __uuidof(IMFActivate) || riid == __uuidof(IMFAttributes)) {
            *ppv = static_cast<IMFActivate*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&m_ref); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG r = InterlockedDecrement(&m_ref);
        if (!r) delete this;
        return r;
    }

    STDMETHODIMP ActivateObject(REFIID riid, void** ppv) override {
        Source* s = new (std::nothrow) Source();
        if (!s) return E_OUTOFMEMORY;
        HRESULT hr = s->Init();
        if (SUCCEEDED(hr)) hr = s->QueryInterface(riid, ppv);
        s->Release();
        Log("activate 0x%08lx", hr);
        return hr;
    }
    STDMETHODIMP ShutdownObject() override { return S_OK; }
    STDMETHODIMP DetachObject() override { return S_OK; }

    FWD(GetItem, (REFGUID k, PROPVARIANT* v), (k, v))
    FWD(GetItemType, (REFGUID k, MF_ATTRIBUTE_TYPE* t), (k, t))
    FWD(CompareItem, (REFGUID k, REFPROPVARIANT v, BOOL* r), (k, v, r))
    FWD(Compare, (IMFAttributes* a, MF_ATTRIBUTES_MATCH_TYPE t, BOOL* r), (a, t, r))
    FWD(GetUINT32, (REFGUID k, UINT32* v), (k, v))
    FWD(GetUINT64, (REFGUID k, UINT64* v), (k, v))
    FWD(GetDouble, (REFGUID k, double* v), (k, v))
    FWD(GetGUID, (REFGUID k, GUID* v), (k, v))
    FWD(GetStringLength, (REFGUID k, UINT32* v), (k, v))
    FWD(GetString, (REFGUID k, LPWSTR v, UINT32 n, UINT32* l), (k, v, n, l))
    FWD(GetAllocatedString, (REFGUID k, LPWSTR* v, UINT32* l), (k, v, l))
    FWD(GetBlobSize, (REFGUID k, UINT32* v), (k, v))
    FWD(GetBlob, (REFGUID k, UINT8* b, UINT32 n, UINT32* l), (k, b, n, l))
    FWD(GetAllocatedBlob, (REFGUID k, UINT8** b, UINT32* l), (k, b, l))
    FWD(GetUnknown, (REFGUID k, REFIID r, LPVOID* p), (k, r, p))
    FWD(SetItem, (REFGUID k, REFPROPVARIANT v), (k, v))
    FWD(DeleteItem, (REFGUID k), (k))
    FWD(DeleteAllItems, (), ())
    FWD(SetUINT32, (REFGUID k, UINT32 v), (k, v))
    FWD(SetUINT64, (REFGUID k, UINT64 v), (k, v))
    FWD(SetDouble, (REFGUID k, double v), (k, v))
    FWD(SetGUID, (REFGUID k, REFGUID v), (k, v))
    FWD(SetString, (REFGUID k, LPCWSTR v), (k, v))
    FWD(SetBlob, (REFGUID k, const UINT8* b, UINT32 n), (k, b, n))
    FWD(SetUnknown, (REFGUID k, IUnknown* u), (k, u))
    FWD(LockStore, (), ())
    FWD(UnlockStore, (), ())
    FWD(GetCount, (UINT32* c), (c))
    FWD(GetItemByIndex, (UINT32 i, GUID* k, PROPVARIANT* v), (i, k, v))
    FWD(CopyAllItems, (IMFAttributes* d), (d))

private:
    ~Activator() { SafeRelease(m_attrs); InterlockedDecrement(&g_objects); }
    volatile LONG m_ref;
    IMFAttributes* m_attrs = nullptr;
};

// ------------------------------------------------------------------ class factory & DLL exports

class Factory : public IClassFactory {
public:
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IClassFactory) { *ppv = this; return S_OK; }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return 2; }
    STDMETHODIMP_(ULONG) Release() override { return 1; }
    STDMETHODIMP CreateInstance(IUnknown* outer, REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        *ppv = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        HRESULT hr;
        if (riid == __uuidof(IMFActivate) || riid == IID_IUnknown || riid == __uuidof(IMFAttributes)) {
            Activator* a = new (std::nothrow) Activator();
            if (!a) return E_OUTOFMEMORY;
            hr = a->Init();
            if (SUCCEEDED(hr)) hr = a->QueryInterface(riid, ppv);
            a->Release();
        } else {
            Source* s = new (std::nothrow) Source();
            if (!s) return E_OUTOFMEMORY;
            hr = s->Init();
            if (SUCCEEDED(hr)) hr = s->QueryInterface(riid, ppv);
            s->Release();
        }
        Log("CreateInstance 0x%08lx", hr);
        return hr;
    }
    STDMETHODIMP LockServer(BOOL lock) override {
        if (lock) InterlockedIncrement(&g_locks); else InterlockedDecrement(&g_locks);
        return S_OK;
    }
};
static Factory g_factory;

BOOL APIENTRY DllMain(HMODULE m, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) { g_module = m; DisableThreadLibraryCalls(m); }
    return TRUE;
}

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, LPVOID* ppv) {
    if (clsid != CLSID_AC310Camera) return CLASS_E_CLASSNOTAVAILABLE;
    return g_factory.QueryInterface(riid, ppv);
}

STDAPI DllCanUnloadNow() { return (g_objects == 0 && g_locks == 0) ? S_OK : S_FALSE; }

static HRESULT SetKey(HKEY root, const wchar_t* sub, const wchar_t* name, const wchar_t* value) {
    HKEY k;
    LSTATUS s = RegCreateKeyExW(root, sub, 0, nullptr, 0, KEY_WRITE | KEY_WOW64_64KEY, nullptr, &k, nullptr);
    if (s != ERROR_SUCCESS) return HRESULT_FROM_WIN32(s);
    s = RegSetValueExW(k, name, 0, REG_SZ, (const BYTE*)value, (DWORD)((wcslen(value) + 1) * sizeof(wchar_t)));
    RegCloseKey(k);
    return HRESULT_FROM_WIN32(s);
}

STDAPI DllRegisterServer() {
    wchar_t path[MAX_PATH];
    GetModuleFileNameW(g_module, path, MAX_PATH);
    wchar_t key[200];
    swprintf_s(key, L"Software\\Classes\\CLSID\\%s", CLSID_STR);
    HRESULT hr = SetKey(HKEY_LOCAL_MACHINE, key, nullptr, FRIENDLY);
    wcscat_s(key, L"\\InprocServer32");
    if (SUCCEEDED(hr)) hr = SetKey(HKEY_LOCAL_MACHINE, key, nullptr, path);
    if (SUCCEEDED(hr)) hr = SetKey(HKEY_LOCAL_MACHINE, key, L"ThreadingModel", L"Both");
    return hr;
}

STDAPI DllUnregisterServer() {
    wchar_t key[200];
    swprintf_s(key, L"Software\\Classes\\CLSID\\%s", CLSID_STR);
    LSTATUS s = RegDeleteTreeW(HKEY_LOCAL_MACHINE, key);
    return (s == ERROR_SUCCESS || s == ERROR_FILE_NOT_FOUND) ? S_OK : HRESULT_FROM_WIN32(s);
}

static void MakeLogFolder() {
    wchar_t path[MAX_PATH];
    if (!GetEnvironmentVariableW(L"ProgramData", path, MAX_PATH)) return;
    wcscat_s(path, L"\\AC310 Studio");
    PSECURITY_DESCRIPTOR sd = nullptr;
    SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, FALSE};
    if (ConvertStringSecurityDescriptorToSecurityDescriptorW(L"D:(A;OICI;GA;;;WD)(A;OICI;GA;;;SY)(A;OICI;GA;;;LS)", SDDL_REVISION_1, &sd, nullptr))
        sa.lpSecurityDescriptor = sd;
    if (!CreateDirectoryW(path, sd ? &sa : nullptr) && sd)
        SetFileSecurityW(path, DACL_SECURITY_INFORMATION, sd);
    if (sd) LocalFree(sd);
}

static HRESULT VirtualCamera(bool remove) {
    HRESULT hr = MFStartup(MF_VERSION);
    if (FAILED(hr)) return hr;
    IMFVirtualCamera* vc = nullptr;
    hr = MFCreateVirtualCamera(MFVirtualCameraType_SoftwareCameraSource, MFVirtualCameraLifetime_System,
                               MFVirtualCameraAccess_AllUsers, FRIENDLY, CLSID_STR, nullptr, 0, &vc);
    Log("MFCreateVirtualCamera 0x%08lx", hr);
    if (SUCCEEDED(hr)) {
        hr = remove ? vc->Remove() : vc->Start(nullptr);
        Log("%s 0x%08lx", remove ? "Remove" : "Start", hr);
        vc->Shutdown();
        vc->Release();
    }
    MFShutdown();
    return hr;
}

extern "C" __declspec(dllexport) HRESULT __stdcall AC310_Install() {
    MakeLogFolder();
    HRESULT hr = DllRegisterServer();
    Log("install: register 0x%08lx", hr);
    if (SUCCEEDED(hr)) hr = VirtualCamera(false);
    return hr;
}

extern "C" __declspec(dllexport) HRESULT __stdcall AC310_Uninstall() {
    HRESULT hr = VirtualCamera(true);
    HRESULT hr2 = DllUnregisterServer();
    Log("uninstall 0x%08lx / 0x%08lx", hr, hr2);
    return FAILED(hr) ? hr : hr2;
}

extern "C" __declspec(dllexport) DWORD __stdcall AC310_Version() { return VERSION; }
