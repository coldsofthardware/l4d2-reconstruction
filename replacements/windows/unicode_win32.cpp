// Clean-room Win32 replacement for Valve's unicode.dll ("VENGINEUNICODE001").
// Delegates IUnicodeWindows directly to native Windows NT wide-character APIs
// (eliminating the legacy Win9x/unicows retail wrapper).

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <string.h>

#include "tier1/interface.h"
#include "unicode/unicode.h"

class CUnicodeWindowsNT : public IUnicodeWindows
{
public:
	virtual LRESULT DefWindowProcW(
		HWND hWnd,
		UINT Msg,
		WPARAM wParam,
		LPARAM lParam )
	{
		return ::DefWindowProcW( hWnd, Msg, wParam, lParam );
	}

	virtual HWND CreateWindowExW(
		DWORD dwExStyle,
		LPCWSTR lpClassName,
		LPCWSTR lpWindowName,
		DWORD dwStyle,
		int x,
		int y,
		int nWidth,
		int nHeight,
		HWND hWndParent,
		HMENU hMenu,
		HINSTANCE hInstance,
		LPVOID lpParam )
	{
		return ::CreateWindowExW(
			dwExStyle,
			lpClassName,
			lpWindowName,
			dwStyle,
			x,
			y,
			nWidth,
			nHeight,
			hWndParent,
			hMenu,
			hInstance,
			lpParam );
	}

	virtual ATOM RegisterClassW( CONST WNDCLASSW *lpWndClass )
	{
		return ::RegisterClassW( lpWndClass );
	}

	virtual BOOL UnregisterClassW( LPCWSTR lpClassName, HINSTANCE hInstance )
	{
		return ::UnregisterClassW( lpClassName, hInstance );
	}
};

static CUnicodeWindowsNT s_UnicodeWindows;

extern "C" __declspec(dllexport) void *CreateInterface( const char *pName, int *pReturnCode )
{
	if ( pName && strcmp( pName, VENGINE_UNICODEINTERFACE_VERSION ) == 0 )
	{
		if ( pReturnCode )
			*pReturnCode = IFACE_OK;
		return static_cast<IUnicodeWindows *>( &s_UnicodeWindows );
	}
	if ( pReturnCode )
		*pReturnCode = IFACE_FAILED;
	return NULL;
}
