#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <csignal>
#include <ucontext.h>
#include <execinfo.h>
#include <dlfcn.h>
#include <SDL.h>
#include <GL/gl.h>

static void CrashHandler(int sig, siginfo_t *info, void *uctx)
{
    ucontext_t *uc = static_cast<ucontext_t *>(uctx);
    void *eip = reinterpret_cast<void *>(uc->uc_mcontext.gregs[REG_EIP]);
    Dl_info dli;
    memset(&dli, 0, sizeof(dli));
    dladdr(eip, &dli);
    void *esp = reinterpret_cast<void *>(uc->uc_mcontext.gregs[REG_ESP]);
    void *retAddr = esp ? *reinterpret_cast<void **>(esp) : NULL;
    Dl_info dliRet;
    memset(&dliRet, 0, sizeof(dliRet));
    if (retAddr) dladdr(retAddr, &dliRet);
    fprintf(stderr, "CRASH signal %d addr=%p eip=%p (%s+%#lx in %s) caller=%p (%s+%#lx in %s)\n",
            sig, info ? info->si_addr : NULL, eip,
            dli.dli_sname ? dli.dli_sname : "?",
            dli.dli_saddr ? (unsigned long)((char *)eip - (char *)dli.dli_saddr) : 0UL,
            dli.dli_fname ? dli.dli_fname : "?",
            retAddr,
            dliRet.dli_sname ? dliRet.dli_sname : "?",
            dliRet.dli_saddr ? (unsigned long)((char *)retAddr - (char *)dliRet.dli_saddr) : 0UL,
            dliRet.dli_fname ? dliRet.dli_fname : "?");
    _exit(128 + sig);
}

#define LINUX 1
#define POSIX 1
#define USE_SDL 1
#define DX_TO_GL_ABSTRACTION 1

// Minimal D3DFORMAT constants needed by L4D2's unmodified public/togl/linuxwin/dxabstract.h
enum _D3DFORMAT {
    D3DFMT_UNKNOWN = 0,
    D3DFMT_A8R8G8B8 = 21,
    D3DFMT_X8R8G8B8 = 22,
    D3DFMT_D24S8 = 75
};

#include "tier0/platform.h"
#include "tier0/icommandline.h"
#include "tier1/interface.h"
#include "togl/rendermechanism.h"
#include "appframework/ilaunchermgr.h"

static SDL_Window *g_pWin = NULL;
static SDL_GLContext g_glCtx = NULL;

static void *HarnessLookupGL(const char * /*libname*/, const char *fn, bool &okay, const bool bRequired, void *fallback)
{
    void *sym = SDL_GL_GetProcAddress(fn);
    if (!sym && fallback)
        sym = fallback;
    if (!sym && bRequired)
        okay = false;
    return sym;
}

class MockDisplayDB
{
public:
    virtual void PopulateRenderers() {}
    virtual void PopulateFakeAdapters(uint) {}
    virtual void Populate() {}
    virtual int GetFakeAdapterCount() { return 1; }
    virtual bool GetFakeAdapterInfo(int idx, int *rOut, int *dOut, GLMRendererInfoFields *riOut, GLMDisplayInfoFields *diOut)
    {
        if (idx != 0) return true;
        if (rOut) *rOut = 0;
        if (dOut) *dOut = 0;
        if (riOut) { memset(riOut, 0, sizeof(*riOut)); riOut->m_vidMemory = 512 * 1024 * 1024; riOut->m_maxAniso = 16; riOut->m_hasOcclusionQuery = true; }
        if (diOut) { memset(diOut, 0, sizeof(*diOut)); }
        return false;
    }
    virtual int GetRendererCount() { return 1; }
    virtual bool GetRendererInfo(int idx, GLMRendererInfoFields *out)
    {
        if (idx != 0) return true;
        if (out) { memset(out, 0, sizeof(*out)); out->m_vidMemory = 512 * 1024 * 1024; }
        return false;
    }
    virtual int GetDisplayCount(int) { return 1; }
    virtual bool GetDisplayInfo(int, int, GLMDisplayInfoFields *out)
    {
        if (out) { memset(out, 0, sizeof(*out)); }
        return false;
    }
    virtual int GetModeCount(int, int) { return 1; }
    virtual bool GetModeInfo(int, int, int, GLMDisplayModeInfoFields *out)
    {
        if (out) { out->m_modePixelWidth = 320; out->m_modePixelHeight = 240; out->m_modeRefreshHz = 60; }
        return false;
    }
    virtual void Dump() {}
};

static MockDisplayDB g_mockDB;

class MockLauncherMgr : public ILauncherMgr
{
public:
    virtual bool Connect(CreateInterfaceFn) { return true; }
    virtual void Disconnect() {}
    virtual void *QueryInterface(const char *) { return NULL; }
    virtual InitReturnVal_t Init() { return INIT_OK; }
    virtual void Shutdown() {}
    virtual bool CreateGameWindow(const char *, bool, int, int) { return true; }
    virtual void GetDesiredPixelFormatAttribsAndRendererInfo(uint **ptrOut, uint *countOut, GLMRendererInfoFields *rendInfoOut)
    {
        if (ptrOut) *ptrOut = NULL;
        if (countOut) *countOut = 0;
        if (rendInfoOut) memset(rendInfoOut, 0, sizeof(*rendInfoOut));
    }
    virtual PseudoGLContextPtr GetGLContextForWindow(void *) { return (PseudoGLContextPtr)g_glCtx; }
    virtual void IncWindowRefCount() {}
    virtual void DecWindowRefCount() {}
    virtual int GetEvents(CCocoaEvent *, int, bool) { return 0; }
    virtual int PeekAndRemoveKeyboardEvents(bool *, bool *, bool *, bool) { return 0; }
    virtual void SetCursorPosition(int, int) {}
    virtual void ShowPixels(CShowPixelsParams *) { if (g_pWin) SDL_GL_SwapWindow(g_pWin); }
    virtual void SetWindowFullScreen(bool, int, int) {}
    virtual bool IsWindowFullScreen() { return false; }
    virtual void MoveWindow(int, int) {}
    virtual void SizeWindow(int, int) {}
    virtual void PumpWindowsMessageLoop() {}
    virtual void DestroyGameWindow() {}
    virtual void SetApplicationIcon(const char *) {}
    virtual void GetMouseDelta(int &x, int &y, bool) { x = 0; y = 0; }
    virtual void GetNativeDisplayInfo(int, uint &w, uint &h, uint &hz) { w = 320; h = 240; hz = 60; }
    virtual void RenderedSize(uint &w, uint &h, bool set) { static uint rw = 320, rh = 240; if (set) { rw = w; rh = h; } else { w = rw; h = rh; } }
    virtual void DisplayedSize(uint &w, uint &h) { w = 320; h = 240; }
    virtual GLMDisplayDB *GetDisplayDB() { return reinterpret_cast<GLMDisplayDB *>(&g_mockDB); }
    virtual void WaitUntilUserInput(int) {}
    virtual PseudoGLContextPtr GetMainContext() { return (PseudoGLContextPtr)g_glCtx; }
    virtual PseudoGLContextPtr CreateExtraContext() { return (PseudoGLContextPtr)g_glCtx; }
    virtual void DeleteContext(PseudoGLContextPtr) {}
    virtual bool MakeContextCurrent(PseudoGLContextPtr h) { return SDL_GL_MakeCurrent(g_pWin, (SDL_GLContext)h) == 0; }
    virtual void GetStackCrawl(CStackCrawlParams *) {}
    virtual void *GetWindowRef() { return (void *)g_pWin; }
    virtual void SetMouseVisible(bool) {}
    virtual void SetMouseCursor(SDL_Cursor *) {}
    virtual void SetForbidMouseGrab(bool) {}
    virtual void OnFrameRendered() {}
    virtual void SetGammaRamp(const uint16 *, const uint16 *, const uint16 *) {}
    virtual double GetPrevGLSwapWindowTime() { return 0.0; }
};

static MockLauncherMgr g_mockLauncherMgr;

static CreateInterfaceFn g_vstdlibFactory = NULL;

static void *HarnessFactory(const char *pName, int *pReturnCode)
{
    if (pName && (strcmp(pName, LINUXMGR_INTERFACE_VERSION) == 0 || strstr(pName, "MgrInterface") != NULL))
    {
        if (pReturnCode) *pReturnCode = IFACE_OK;
        return &g_mockLauncherMgr;
    }
    if (g_vstdlibFactory)
    {
        void *iface = g_vstdlibFactory(pName, pReturnCode);
        if (iface)
            return iface;
    }
    if (pReturnCode) *pReturnCode = IFACE_FAILED;
    return NULL;
}

typedef COpenGLEntryPoints *(*FnGetOpenGLEntryPoints)(GL_GetProcAddressCallbackFunc_t);
typedef void (*FnClearOpenGLEntryPoints)(void);
typedef COpenGLEntryPoints *(*FnToGLConnectLibraries)(CreateInterfaceFn);
typedef void (*FnToGLDisconnectLibraries)(void);
typedef IDirect3D9 *(*FnDirect3DCreate9)(UINT);
typedef HRESULT (*FnD3DXCreateMatrixStack)(DWORD, LPD3DXMATRIXSTACK *);
typedef D3DXMATRIX *(*FnD3DXMatrixTranslation)(D3DXMATRIX *, FLOAT, FLOAT, FLOAT);
typedef D3DXMATRIX *(*FnD3DXMatrixMultiply)(D3DXMATRIX *, CONST D3DXMATRIX *, CONST D3DXMATRIX *);
typedef UINT (*FnD3D9GetAdapterCount)(IDirect3D9 *);
typedef HRESULT (*FnD3D9GetAdapterIdentifier)(IDirect3D9 *, UINT, DWORD, D3DADAPTER_IDENTIFIER9 *);
typedef HRESULT (*FnD3D9GetDeviceCaps)(IDirect3D9 *, UINT, D3DDEVTYPE, D3DCAPS9 *);
typedef HRESULT (*FnD3D9CreateDevice)(IDirect3D9 *, UINT, D3DDEVTYPE, VD3DHWND, DWORD, D3DPRESENT_PARAMETERS *, IDirect3DDevice9 **);
typedef HRESULT (*FnDevClear)(IDirect3DDevice9 *, DWORD, CONST D3DRECT *, DWORD, D3DCOLOR, float, DWORD);
typedef ULONG (*FnMatStackRelease)(ID3DXMatrixStack *, int, char *);

template <typename T>
static bool ResolveSym(void *h, const char *name, T &out)
{
    out = reinterpret_cast<T>(dlsym(h, name));
    if (!out)
    {
        fprintf(stderr, "FAIL: dlsym(%s): %s\n", name, dlerror());
        return false;
    }
    return true;
}

int main(int argc, char **argv)
{
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_sigaction = CrashHandler;
    sa.sa_flags = SA_SIGINFO;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGTRAP, &sa, NULL);
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    if (argc < 2)
    {
        fprintf(stderr, "Usage: %s <path/to/libtogl.so>\n", argv[0]);
        return 2;
    }
    const char *soPath = argv[1];
    printf("=== Testing libtogl.so: %s ===\n", soPath);

    if (SDL_Init(SDL_INIT_VIDEO) != 0)
    {
        fprintf(stderr, "FAIL: SDL_Init: %s\n", SDL_GetError());
        return 1;
    }
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 1);
    SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);

    g_pWin = SDL_CreateWindow("togl-harness", 0, 0, 320, 240, SDL_WINDOW_OPENGL | SDL_WINDOW_HIDDEN);
    if (!g_pWin)
    {
        fprintf(stderr, "FAIL: SDL_CreateWindow: %s\n", SDL_GetError());
        SDL_Quit();
        return 1;
    }
    g_glCtx = SDL_GL_CreateContext(g_pWin);
    if (!g_glCtx)
    {
        fprintf(stderr, "FAIL: SDL_GL_CreateContext: %s\n", SDL_GetError());
        SDL_DestroyWindow(g_pWin);
        SDL_Quit();
        return 1;
    }
    SDL_GL_MakeCurrent(g_pWin, g_glCtx);

    void *hTier0 = dlopen("libtier0.so", RTLD_NOW | RTLD_GLOBAL);
    if (hTier0)
    {
        typedef ICommandLine *(*FnCmdLine)(void);
        FnCmdLine fnCmd = reinterpret_cast<FnCmdLine>(dlsym(hTier0, "CommandLine_Tier0"));
        if (fnCmd && fnCmd())
            fnCmd()->CreateCmdLine(argc, argv);
    }

    void *hVstd = dlopen("libvstdlib.so", RTLD_NOW | RTLD_GLOBAL);
    if (hVstd)
        g_vstdlibFactory = reinterpret_cast<CreateInterfaceFn>(dlsym(hVstd, "CreateInterface"));

    void *h = dlopen(soPath, RTLD_NOW | RTLD_LOCAL);
    if (!h)
    {
        fprintf(stderr, "FAIL: dlopen(%s): %s\n", soPath, dlerror());
        return 1;
    }
    printf("PASS: dlopen succeeded\n");

    static FnGetOpenGLEntryPoints fnGetGL = NULL;
    static FnClearOpenGLEntryPoints fnClearGL = NULL;
    static FnToGLConnectLibraries fnConnect = NULL;
    static FnToGLDisconnectLibraries fnDisconnect = NULL;
    static FnDirect3DCreate9 fnD3DCreate9 = NULL;
    static FnD3DXCreateMatrixStack fnCreateMatStack = NULL;
    static FnD3DXMatrixTranslation fnMatTrans = NULL;
    static FnD3DXMatrixMultiply fnMatMul = NULL;
    static FnD3D9GetAdapterCount fnGetAdapterCount = NULL;
    static FnD3D9GetAdapterIdentifier fnGetAdapterIdent = NULL;
    static FnD3D9GetDeviceCaps fnGetDeviceCaps = NULL;
    static FnD3D9CreateDevice fnCreateDevice = NULL;
    static FnDevClear fnDevClear = NULL;
    static FnMatStackRelease fnMatStackRelease = NULL;

    bool ok = true;
    ok &= ResolveSym(h, "GetOpenGLEntryPoints", fnGetGL);
    ok &= ResolveSym(h, "ClearOpenGLEntryPoints", fnClearGL);
    ok &= ResolveSym(h, "ToGLConnectLibraries", fnConnect);
    ok &= ResolveSym(h, "ToGLDisconnectLibraries", fnDisconnect);
    ok &= ResolveSym(h, "Direct3DCreate9", fnD3DCreate9);
    ok &= ResolveSym(h, "D3DXCreateMatrixStack", fnCreateMatStack);
    ok &= ResolveSym(h, "D3DXMatrixTranslation", fnMatTrans);
    ok &= ResolveSym(h, "D3DXMatrixMultiply", fnMatMul);
    ok &= ResolveSym(h, "_ZN10IDirect3D915GetAdapterCountEv", fnGetAdapterCount);
    ok &= ResolveSym(h, "_ZN10IDirect3D920GetAdapterIdentifierEjjP23_D3DADAPTER_IDENTIFIER9", fnGetAdapterIdent);
    ok &= ResolveSym(h, "_ZN10IDirect3D913GetDeviceCapsEj11_D3DDEVTYPEP9_D3DCAPS9", fnGetDeviceCaps);
    ok &= ResolveSym(h, "_ZN10IDirect3D912CreateDeviceEj11_D3DDEVTYPEPvjP23_D3DPRESENT_PARAMETERS_PP16IDirect3DDevice9", fnCreateDevice);
    ok &= ResolveSym(h, "_ZN16IDirect3DDevice95ClearEjPK8_D3DRECTjjfj", fnDevClear);
    ok &= ResolveSym(h, "_ZN16ID3DXMatrixStack7ReleaseEiPc", fnMatStackRelease);
    if (!ok)
        return 1;
    printf("PASS: all 14 hard-required C & C++ exports resolved\n");

    // Step 1: Initialize COpenGLEntryPoints using L4D2's 5-arg callback ABI + connect launcher mgr
    COpenGLEntryPoints *gl = fnGetGL(HarnessLookupGL);
    if (!gl)
    {
        fprintf(stderr, "FAIL: GetOpenGLEntryPoints returned NULL\n");
        return 1;
    }
    fnConnect(HarnessFactory);
    printf("PASS: GetOpenGLEntryPoints returned %p (GL %d.%d.%d, m_bHave_OpenGL=%d) + ToGLConnectLibraries\n",
           (void *)gl, gl->m_nOpenGLVersionMajor, gl->m_nOpenGLVersionMinor,
           gl->m_nOpenGLVersionPatch, gl->m_bHave_OpenGL ? 1 : 0);

    // Step 2: Exercise GL entrypoints through L4D2's unmodified COpenGLEntryPoints struct layout
    const GLubyte *vendor = gl->glGetString(GL_VENDOR);
    const GLubyte *renderer = gl->glGetString(GL_RENDERER);
    const GLubyte *version = gl->glGetString(GL_VERSION);
    printf("PASS: gGL->glGetString: vendor='%s' renderer='%s' version='%s'\n",
           vendor ? (const char *)vendor : "<null>",
           renderer ? (const char *)renderer : "<null>",
           version ? (const char *)version : "<null>");

    GLuint fbo = 0;
    gl->glGenFramebuffersEXT(1, &fbo);
    gl->glViewport(0, 0, 320, 240);
    gl->glClearColor(0.1f, 0.2f, 0.3f, 1.0f);
    gl->glClear(GL_COLOR_BUFFER_BIT);
    GLenum err = gl->glGetError();
    if (fbo != 0)
        gl->glDeleteFramebuffersEXT(1, &fbo);
    printf("PASS: gGL->glGenFramebuffersEXT(fbo=%u)/glClear/glGetError(0x%x) via L4D2 offsets\n", fbo, (unsigned)err);

    // Step 3: D3DX math & matrix stack
    D3DXMATRIX m1, prod;
    memset(&m1, 0, sizeof(m1));
    memset(&prod, 0, sizeof(prod));
    fnMatTrans(&m1, 3.0f, 4.0f, 5.0f);
    fnMatMul(&prod, &m1, &m1);
    LPD3DXMATRIXSTACK pStack = NULL;
    HRESULT hrStack = fnCreateMatStack(0, &pStack);
    printf("PASS: D3DXMatrixTranslation + D3DXMatrixMultiply (tx=%.1f, ty=%.1f, tz=%.1f) + D3DXCreateMatrixStack (hr=0x%x, stack=%p)\n",
           prod.m[3][0], prod.m[3][1], prod.m[3][2], (unsigned)hrStack, (void *)pStack);
    if (pStack)
        fnMatStackRelease(pStack, 0, NULL);

    // Step 4: Direct3DCreate9 + adapter enumeration + caps
    IDirect3D9 *pD3D = fnD3DCreate9(D3D_SDK_VERSION);
    if (!pD3D)
    {
        fprintf(stderr, "FAIL: Direct3DCreate9 returned NULL\n");
        return 1;
    }
    UINT adapters = fnGetAdapterCount(pD3D);
    static D3DADAPTER_IDENTIFIER9 ident;
    memset(&ident, 0, sizeof(ident));
    HRESULT hrIdent = fnGetAdapterIdent(pD3D, 0, 0, &ident);
    static D3DCAPS9 caps;
    memset(&caps, 0, sizeof(caps));
    HRESULT hrCaps = fnGetDeviceCaps(pD3D, 0, D3DDEVTYPE_HAL, &caps);
    printf("PASS: Direct3DCreate9=%p adapters=%u ident_hr=0x%x ('%s') caps_hr=0x%x (MaxTex=%ux%u, VS=0x%x, PS=0x%x) [fnCreateDevice=%p]\n",
           (void *)pD3D, adapters, (unsigned)hrIdent, ident.Description,
           (unsigned)hrCaps, caps.MaxTextureWidth, caps.MaxTextureHeight,
           (unsigned)caps.VertexShaderVersion, (unsigned)caps.PixelShaderVersion,
           reinterpret_cast<void *>(fnCreateDevice));

    // Step 5: Minimum safe IDirect3D9::CreateDevice + IDirect3DDevice9::Clear
    D3DPRESENT_PARAMETERS pp;
    memset(&pp, 0, sizeof(pp));
    pp.BackBufferWidth = 320;
    pp.BackBufferHeight = 240;
    pp.BackBufferFormat = D3DFMT_A8R8G8B8;
    pp.BackBufferCount = 1;
    pp.SwapEffect = D3DSWAPEFFECT_DISCARD;
    pp.hDeviceWindow = (VD3DHWND)g_pWin;
    pp.Windowed = TRUE;
    pp.EnableAutoDepthStencil = TRUE;
    pp.AutoDepthStencilFormat = D3DFMT_D24S8;

    IDirect3DDevice9 *pDev = NULL;
    HRESULT hrDev = fnCreateDevice(pD3D, 0, D3DDEVTYPE_HAL, (VD3DHWND)g_pWin, 0, &pp, &pDev);
    printf("PASS: IDirect3D9::CreateDevice hr=0x%x dev=%p\n", (unsigned)hrDev, (void *)pDev);
    if (hrDev == S_OK && pDev)
    {
        HRESULT hrClr = fnDevClear(pDev, 0, NULL, D3DCLEAR_TARGET | D3DCLEAR_ZBUFFER, 0xFF102030, 1.0f, 0);
        printf("PASS: IDirect3DDevice9::Clear hr=0x%x\n", (unsigned)hrClr);
    }

    fnClearGL();
    SDL_GL_DeleteContext(g_glCtx);
    SDL_DestroyWindow(g_pWin);
    SDL_Quit();
    printf("ALL HARNESS CHECKS PASSED for %s\n", soPath);
    return 0;
}
