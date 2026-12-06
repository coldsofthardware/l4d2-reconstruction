//===== Copyright (c) 1996-2005, Valve Corporation, All rights reserved. ======//
//
// Purpose: Methods associated with the cursor
//
// $Revision: $
// $NoKeywords: $
//===========================================================================//

#if !defined( _X360 )
	#define OEMRESOURCE //for OCR_* cursor junk
	#include "winlite.h"
#endif
#ifdef OSX
	#include <Carbon/Carbon.h>
#endif
#include <appframework/ilaunchermgr.h>

#if defined( USE_SDL )
#include "SDL.h"
#endif

#include "tier0/dbg.h"
#include "tier0/vcrmode.h"
#include "tier1/utldict.h"
#include "cursor.h"
#include "materialsystem/imaterialsystem.h"
#include "vguimatsurface.h"
#include "filesystem.h"

#if defined( _X360 )
#include "xbox/xbox_win32stubs.h"
#endif

#if defined( DX_TO_GL_ABSTRACTION ) 
#include "materialsystem/imaterialsystem.h"
#endif

#include "inputsystem/iinputsystem.h"

// memdbgon must be the last include file in a .cpp file!!!
#include "tier0/memdbgon.h"

using namespace vgui;
#if defined( USE_SDL )
static SDL_Cursor *s_pDefaultCursor[ dc_last ];
static SDL_Cursor *s_hCurrentCursor = NULL;
static SDL_Cursor *s_hCurrentlySetCursor = NULL;
#elif defined( WIN32 )
static HICON s_pDefaultCursor[ dc_last ];
static HICON s_hCurrentCursor = NULL;
#endif
static bool s_bCursorLocked = false; 
static bool s_bCursorVisible = true;
static int s_nForceCursorVisibleCount = 0;


//-----------------------------------------------------------------------------
// Initializes cursors
//-----------------------------------------------------------------------------
void InitCursors()
{
	// load up all default cursors
#if defined( USE_SDL )

	s_pDefaultCursor[ dc_none ]     = NULL;
	s_pDefaultCursor[ dc_arrow ]    = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_ARROW );
	s_pDefaultCursor[ dc_ibeam ]    = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_IBEAM );
	s_pDefaultCursor[ dc_hourglass ]= SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_WAIT );
	s_pDefaultCursor[ dc_crosshair ]= SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_CROSSHAIR );
	s_pDefaultCursor[ dc_waitarrow ]= SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_WAITARROW );
	s_pDefaultCursor[ dc_sizenwse ] = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_SIZENWSE );
	s_pDefaultCursor[ dc_sizenesw ] = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_SIZENESW );
	s_pDefaultCursor[ dc_sizewe ]   = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_SIZEWE );
	s_pDefaultCursor[ dc_sizens ]   = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_SIZENS );
	s_pDefaultCursor[ dc_sizeall ]  = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_SIZEALL );
	s_pDefaultCursor[ dc_no ]       = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_NO );
	s_pDefaultCursor[ dc_hand ]     = SDL_CreateSystemCursor( SDL_SYSTEM_CURSOR_HAND );

	s_hCurrentCursor = s_pDefaultCursor[ dc_arrow ];

#elif defined( WIN32 )

	s_pDefaultCursor[ dc_none ]      = NULL;
	s_pDefaultCursor[ dc_arrow ]     =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_NORMAL);
	s_pDefaultCursor[ dc_ibeam ]     =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_IBEAM);
	s_pDefaultCursor[ dc_hourglass ] =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_WAIT);
	s_pDefaultCursor[ dc_crosshair ] =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_CROSS);
	s_pDefaultCursor[ dc_waitarrow ] =(HICON)LoadCursor(NULL, (LPCTSTR)32650);
	s_pDefaultCursor[ dc_up ]        =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_UP);
	s_pDefaultCursor[ dc_sizenwse ]  =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_SIZENWSE);
	s_pDefaultCursor[ dc_sizenesw ]  =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_SIZENESW);
	s_pDefaultCursor[ dc_sizewe ]    =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_SIZEWE);
	s_pDefaultCursor[ dc_sizens ]    =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_SIZENS);
	s_pDefaultCursor[ dc_sizeall ]   =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_SIZEALL);
	s_pDefaultCursor[ dc_no ]        =(HICON)LoadCursor(NULL, (LPCTSTR)OCR_NO);
	s_pDefaultCursor[ dc_hand ]      =(HICON)LoadCursor(NULL, (LPCTSTR)32649);

	s_hCurrentCursor = s_pDefaultCursor[dc_arrow];

#endif

	s_bCursorLocked = false;
	s_bCursorVisible = true;
	s_nForceCursorVisibleCount = 0;
}


#define USER_CURSOR_MASK 0x80000000

#ifdef WIN32
//-----------------------------------------------------------------------------
// Purpose: Simple manager for user loaded windows cursors in vgui
//-----------------------------------------------------------------------------
class CUserCursorManager
{
public:
	void Shutdown();
	vgui::HCursor CreateCursorFromFile( char const *curOrAniFile, char const *pPathID );
	bool LookupCursor( vgui::HCursor cursor, HCURSOR& handle );
private:
	CUtlDict< HCURSOR, int >	m_UserCursors;
};

void CUserCursorManager::Shutdown()
{
	for ( int i = m_UserCursors.First() ; i != m_UserCursors.InvalidIndex(); i = m_UserCursors.Next( i ) )
	{
		::DestroyCursor( m_UserCursors[ i ] );
	}
	m_UserCursors.RemoveAll();
}

vgui::HCursor CUserCursorManager::CreateCursorFromFile( char const *curOrAniFile, char const *pPathID )
{
	char fn[ 512 ];
	Q_strncpy( fn, curOrAniFile, sizeof( fn ) );
	Q_strlower( fn );
	Q_FixSlashes( fn );
	
	int cursorIndex = m_UserCursors.Find( fn );
	if ( cursorIndex != m_UserCursors.InvalidIndex() )
	{
		return cursorIndex | USER_CURSOR_MASK;
	}

	g_pFullFileSystem->GetLocalCopy( fn );

	char fullpath[ 512 ];
	g_pFullFileSystem->RelativePathToFullPath( fn, pPathID, fullpath, sizeof( fullpath ) );
	
	HCURSOR newCursor = (HCURSOR)LoadCursorFromFile( fullpath );
	cursorIndex = m_UserCursors.Insert( fn, newCursor );
	return cursorIndex | USER_CURSOR_MASK;
}

bool CUserCursorManager::LookupCursor( vgui::HCursor cursor, HCURSOR& handle )
{
	if ( !( (int)cursor & USER_CURSOR_MASK ) )
	{
		handle = 0;
		return false;
	}

	int cursorIndex = (int)cursor & ~USER_CURSOR_MASK;
	if ( !m_UserCursors.IsValidIndex( cursorIndex ) )
	{
		handle = 0;
		return false;
	}

	handle = m_UserCursors[ cursorIndex ];
	return true;
}

static CUserCursorManager g_UserCursors;
#endif

vgui::HCursor Cursor_CreateCursorFromFile( char const *curOrAniFile, char const *pPathID )
{
#ifdef WIN32 
	return g_UserCursors.CreateCursorFromFile( curOrAniFile, pPathID );
#else
	return dc_user;
#endif
}


void Cursor_ClearUserCursors()
{
#ifdef WIN32
	g_UserCursors.Shutdown();
#endif
}

//-----------------------------------------------------------------------------
// Selects a cursor
//-----------------------------------------------------------------------------
void CursorSelect(HCursor hCursor)
{
	if ( ( hCursor == dc_alwaysvisible_push ) || ( hCursor == dc_alwaysvisible_pop ) )
	{
		// CConPanel in engine/console.cpp does a SetCursor(null). So when the TF2 chat window pops up
		//	and there are console commands showing and fading out in the top left, our chat window
		//	will have a cursor show/hide fight with them. So the cursor flickers or doesn't show up
		//	at all. Unfortunately on Linux, it's even worse since we recenter the mouse when it's
		//	not shown - so we added this API call which causes cursor.cpp to always show the cursor.
		s_nForceCursorVisibleCount += ( hCursor == dc_alwaysvisible_push ? 1 : -1 );
		Assert( s_nForceCursorVisibleCount >= 0 );

		if( ( s_nForceCursorVisibleCount && !s_bCursorVisible ) ||
			( !s_nForceCursorVisibleCount && s_bCursorVisible ) )
		{
			ActivateCurrentCursor();
		}
		return;
	}

	if (s_bCursorLocked)
		return;

#if defined( WIN32 ) && !defined( USE_SDL )
	s_bCursorVisible = true;
	switch (hCursor)
	{
	case dc_user:
	case dc_none:
	case dc_blank:
		s_bCursorVisible = false;
		break;

	case dc_arrow:
	case dc_waitarrow:
	case dc_ibeam:
	case dc_hourglass:
	case dc_crosshair:
	case dc_up:
	case dc_sizenwse:
	case dc_sizenesw:
	case dc_sizewe:
	case dc_sizens:
	case dc_sizeall:
	case dc_no:
	case dc_hand:
		s_hCurrentCursor = s_pDefaultCursor[hCursor];
		break;

	default:
		{
			HCURSOR custom = 0;
			if ( g_UserCursors.LookupCursor( hCursor, custom ) && custom != 0 )
			{
				s_hCurrentCursor = custom;
			}
			else
			{
				s_bCursorVisible = false;
				Assert(0);
			}
		}
		break;
	}

	ActivateCurrentCursor();

#elif defined( OSX )

	if ( hCursor == dc_none || hCursor == dc_user || hCursor == dc_blank )
	{
		if (!CommandLine()->FindParm("-keepmousehooked"))
		{
			CGAssociateMouseAndMouseCursorPosition( false );
			if ( CGCursorIsVisible() )
			{
				CGDisplayHideCursor(kCGDirectMainDisplay);

				CMatRenderContextPtr pRenderContext( g_pMaterialSystem );
				int rx, ry, width, height;
				pRenderContext->GetViewport( rx, ry, width, height );
				CursorSetPos( NULL, width/2, height/2 ); // we are hiding the cursor so move it to the middle of our window
				
			}
		}
		s_bCursorVisible = false;
	}
	else
	{
		if (!CommandLine()->FindParm("-keepmousehooked"))
		{
			CGAssociateMouseAndMouseCursorPosition( true );
			if ( !CGCursorIsVisible() )
			{
			  CGDisplayShowCursor(kCGDirectMainDisplay);
			}
		}
		s_bCursorVisible = true;
	}
	
	switch (hCursor)
	{
		case dc_none:  
		case dc_user:
		case dc_blank: 

			break;
		case dc_arrow:

			SetThemeCursor( kThemeArrowCursor );
			break;
		case dc_ibeam:

			SetThemeCursor( kThemeIBeamCursor );
			break;
		case dc_hourglass:

			SetThemeCursor( kThemeSpinningCursor );
			break;
		case dc_waitarrow:

			SetThemeCursor( kThemeSpinningCursor );
			break;
		case dc_crosshair:

			SetThemeCursor( kThemeCrossCursor );
			break;
		case dc_up:

			SetThemeCursor( kThemeResizeUpCursor );
			break;
		case dc_sizenwse:

			SetThemeCursor( kThemeCountingUpAndDownHandCursor );
			break;
		case dc_sizenesw:

			SetThemeCursor( kThemeResizeUpDownCursor );
			break;
		case dc_sizewe:

			SetThemeCursor( kThemeResizeLeftRightCursor );
			break;
		case dc_sizens:

			SetThemeCursor( kThemeResizeUpDownCursor );
			break;
		case dc_sizeall:

			SetThemeCursor( kThemeContextualMenuArrowCursor );
			break;
		case dc_no:

			SetThemeCursor( kThemeNotAllowedCursor );
			break;
		case dc_hand:

			SetThemeCursor( kThemePointingHandCursor );
			break;
	};
	
#elif defined( USE_SDL )
	switch (hCursor)
	{
	case dc_user:
	case dc_none:
	case dc_blank:
		s_bCursorVisible = false;
		break;

	default:
		// We don't support custom cursors at the moment (but could, if necessary).
		// Fall through and use the arrow for now...
		Assert(0);
		hCursor = dc_arrow;

	case dc_arrow:
	case dc_waitarrow:
	case dc_ibeam:
	case dc_hourglass:
	case dc_crosshair:
	case dc_up:
	case dc_sizenwse:
	case dc_sizenesw:
	case dc_sizewe:
	case dc_sizens:
	case dc_sizeall:
	case dc_no:
	case dc_hand:
		s_bCursorVisible = true;
		s_hCurrentCursor = s_pDefaultCursor[hCursor];
		break;
	}

	ActivateCurrentCursor();

#else
#error
#endif
}


//-----------------------------------------------------------------------------
// Activates the current cursor
//-----------------------------------------------------------------------------
void ActivateCurrentCursor()
{
	if ( s_bCursorVisible || ( s_nForceCursorVisibleCount > 0 ) )
	{
#if defined( WIN32 ) && !defined( USE_SDL )
		::SetCursor(s_hCurrentCursor);
#elif defined( OSX )
		if ( !CGCursorIsVisible() && !CommandLine()->FindParm("-keepmousehooked") )
		{
		  CGDisplayShowCursor(kCGDirectMainDisplay);
		}
#elif defined( USE_SDL )
		if (s_hCurrentlySetCursor != s_hCurrentCursor)
		{
			s_hCurrentlySetCursor = s_hCurrentCursor;
			g_pLauncherMgr->SetMouseCursor( s_hCurrentlySetCursor );
			g_pLauncherMgr->SetMouseVisible(true);
		}

#else
#error
#endif
	}
	else
	{
#if defined( WIN32 ) && !defined( USE_SDL )
		::SetCursor(NULL);
#elif defined( OSX )
		if ( CGCursorIsVisible() && !CommandLine()->FindParm("-keepmousehooked") )
		{
			CGDisplayHideCursor(kCGDirectMainDisplay);
		}
#elif defined( USE_SDL )
		if (s_hCurrentlySetCursor != s_pDefaultCursor[dc_none])
		{
			s_hCurrentlySetCursor = s_pDefaultCursor[dc_none];
			g_pLauncherMgr->SetMouseCursor( s_hCurrentlySetCursor );
			g_pLauncherMgr->SetMouseVisible(false);
		}
#else
#error
#endif
	}
}


//-----------------------------------------------------------------------------
// Purpose: prevents vgui from changing the cursor
//-----------------------------------------------------------------------------
void LockCursor( bool bEnable )
{
	s_bCursorLocked = bEnable;
	ActivateCurrentCursor();
}


//-----------------------------------------------------------------------------
// Purpose: unlocks the cursor state
//-----------------------------------------------------------------------------
bool IsCursorLocked()
{
	return s_bCursorLocked;
}


//-----------------------------------------------------------------------------
// handles mouse movement
//-----------------------------------------------------------------------------
void CursorSetPos( void *hwnd, int x, int y )
{
#if defined( DX_TO_GL_ABSTRACTION )
	if ( s_bCursorVisible )
#endif
		g_pInputSystem->SetCursorPosition( x, y );
}

void CursorGetPos(void *hwnd, int &x, int &y)
{
#if defined( WIN32 ) && !defined( USE_SDL )
	POINT pt;
	
	// Default implementation
	VCRHook_GetCursorPos( &pt );
	VCRHook_ScreenToClient((HWND)hwnd, &pt);
	x = pt.x; y = pt.y;
#elif defined( OSX )
	
	if ( s_bCursorVisible )
	{
		HIPoint point;
		HIGetMousePosition( kHICoordSpaceWindow, (WindowRef)hwnd, &point);
		x = point.x;
		y = point.y;
		
		Rect r;
		GetWindowBounds( (WindowRef)hwnd, kWindowGlobalPortRgn, &r );
		
		CMatRenderContextPtr pRenderContext( g_pMaterialSystem );
		int rx, ry, width, height;
		pRenderContext->GetViewport( rx, ry, width, height );
		
		int windowHeight = r.bottom - r.top;
		int windowWidth = r.right - r.left;
		if ( width != windowWidth || abs( height - windowHeight ) > 22 )
		{
			// scale the x/y back into the co-ords of the back buffer, not the scaled up window 
			//DevMsg( "Mouse x:%d y:%d %d %d %d %d\n", x, y, width, windowWidth, height, abs( height - windowHeight ) );
			x = x * (float)width/windowWidth;
			y = y * (float)height/windowHeight;
		}
		//printf( "Mouse x:%d y:%d %d %d %d %d\n", x, y, width, windowWidth, height, abs( height - windowHeight ) );
	}
	else 
	{
		// cursor is invisible, just say we have it pinned to the middle of the screen
		CMatRenderContextPtr pRenderContext( g_pMaterialSystem );
		int rx, ry, width, height;
		pRenderContext->GetViewport( rx, ry, width, height );
		x = rx + width/2;
		y = ry + height/2;
		//printf( "Mouse(inv) x:%d y:%d %d %d\n", x, y, width, height );
	}

#elif defined ( USE_SDL ) 
	if ( s_bCursorVisible )
	{
		SDL_GetMouseState( &x, &y );

		int windowHeight = 0;
		int windowWidth = 0;
		//unsigned int ignored;
		SDL_GetWindowSize( ( SDL_Window * )g_pLauncherMgr->GetWindowRef(), &windowWidth, &windowHeight );

		CMatRenderContextPtr pRenderContext( g_pMaterialSystem );
		int rx, ry, width, height;
		pRenderContext->GetViewport( rx, ry, width, height );
	
		if ( width != windowWidth || height != windowHeight  )
		{
			// scale the x/y back into the co-ords of the back buffer, not the scaled up window 
			//DevMsg( "Mouse x:%d y:%d %d %d %d %d\n", x, y, width, windowWidth, height, abs( height - windowHeight ) );
			x = x * (float)width/windowWidth;
			y = y * (float)height/windowHeight;
		}
	}
	else 
	{
		// cursor is invisible, just say we have it pinned to the middle of the screen
		CMatRenderContextPtr pRenderContext( g_pMaterialSystem );
		int rx, ry, width, height;
		pRenderContext->GetViewport( rx, ry, width, height );
		x = rx + width/2;
		y = ry + height/2;
		//printf( "Mouse(inv) x:%d y:%d %d %d\n", x, y, width, height );
	}
#else
#error
#endif
}






