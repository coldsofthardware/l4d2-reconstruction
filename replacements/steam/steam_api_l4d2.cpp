// Offline Steamworks replacement DLL for Left 4 Dead 2 (Windows, MSVC 2010).
// Directly implements L4D2's exact 2013 public/steam/isteam*.h interfaces so
// vtable layouts are 100% compiler-verified with zero manual slot offsets.

#define _CRT_SECURE_NO_WARNINGS
#define WIN32_LEAN_AND_MEAN
#define STEAM_API_EXPORTS
#define VERSION_SAFE_STEAM_API_INTERFACES

#include "steam_platform_compat.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "steam/steam_api.h"
#include "steam/steam_gameserver.h"
#include "steam/isteamgamecoordinator.h"
#include "steam/isteamunifiedmessages.h"
#include "steam/isteamcontentserver.h"

static const AppId_t k_L4D2AppID = 550;
static uint32 g_IPCCallCount = 0;
static DWORD g_StartTick = GetTickCount();
static bool g_GameServerLoggedOn = true;
static uint32 g_AuthTicketSeq = 0;
static uint32 g_BotSeq = 0;

// Lightweight env-gated runtime Steam surface tracer (set L4D2_STEAM_TRACE=<path>).
struct SteamTraceEntry
{
	char key[160];
	unsigned long count;
};

static CRITICAL_SECTION g_TraceLock;
static LONG g_TraceInit = 0;
static FILE *g_TraceFile = NULL;
static SteamTraceEntry g_TraceEntries[2048];
static int g_TraceCount = 0;

static void SteamTraceEnsureInit()
{
	if ( g_TraceInit == 2 )
		return;
	if ( InterlockedCompareExchange( &g_TraceInit, 1, 0 ) == 0 )
	{
		InitializeCriticalSection( &g_TraceLock );
		const char *path = getenv( "L4D2_STEAM_TRACE" );
		if ( path && path[0] )
			g_TraceFile = fopen( path, "a" );
		InterlockedExchange( &g_TraceInit, 2 );
	}
	else
	{
		while ( g_TraceInit != 2 )
			Sleep( 0 );
	}
}

static void SteamTraceKey( const char *kind, const char *name, const char *detail )
{
	SteamTraceEnsureInit();
	if ( !g_TraceFile )
		return;
	char buf[160];
	if ( detail && detail[0] )
		_snprintf( buf, sizeof( buf ) - 1, "%s|%s|%s", kind, name, detail );
	else
		_snprintf( buf, sizeof( buf ) - 1, "%s|%s", kind, name );
	buf[sizeof( buf ) - 1] = 0;

	EnterCriticalSection( &g_TraceLock );
	for ( int i = 0; i < g_TraceCount; ++i )
	{
		if ( strcmp( g_TraceEntries[i].key, buf ) == 0 )
		{
			g_TraceEntries[i].count++;
			LeaveCriticalSection( &g_TraceLock );
			return;
		}
	}
	if ( g_TraceCount < 2048 )
	{
		strcpy( g_TraceEntries[g_TraceCount].key, buf );
		g_TraceEntries[g_TraceCount].count = 1;
		g_TraceCount++;
		fprintf( g_TraceFile, "FIRST %s\n", buf );
		fflush( g_TraceFile );
	}
	LeaveCriticalSection( &g_TraceLock );
}

static void SteamTraceMethod( const char *iface, const char *method )
{
	char full[128];
	_snprintf( full, sizeof( full ) - 1, "%s::%s", iface, method );
	full[sizeof( full ) - 1] = 0;
	SteamTraceKey( "METHOD", full, NULL );
}

static void SteamTraceInterface( const char *caller, const char *ver )
{
	SteamTraceKey( "IFACE", caller, ver ? ver : "<null>" );
}

static void SteamTraceExport( const char *name, const char *detail )
{
	SteamTraceKey( "EXPORT", name, detail );
}

static void SteamTraceFlushSummary()
{
	if ( g_TraceInit != 2 || !g_TraceFile )
		return;
	EnterCriticalSection( &g_TraceLock );
	fprintf( g_TraceFile, "--- SUMMARY (%d unique calls) ---\n", g_TraceCount );
	for ( int i = 0; i < g_TraceCount; ++i )
		fprintf( g_TraceFile, "COUNT %lu %s\n", g_TraceEntries[i].count, g_TraceEntries[i].key );
	fflush( g_TraceFile );
	LeaveCriticalSection( &g_TraceLock );
}

#ifdef _WIN32
BOOL WINAPI DllMain( HINSTANCE, DWORD reason, LPVOID )
{
	if ( reason == DLL_PROCESS_DETACH )
		SteamTraceFlushSummary();
	return TRUE;
}
#else
__attribute__((destructor)) static void SteamTraceOnUnload()
{
	SteamTraceFlushSummary();
}
#endif

static CSteamID GetLocalSteamID()
{
	char buf[64];
	DWORD n = GetEnvironmentVariableA( "L4D2_STEAM_ID", buf, sizeof( buf ) );
	if ( n > 0 && n < sizeof( buf ) )
	{
		uint64 v = (uint64)_strtoui64( buf, NULL, 10 );
		if ( v != 0 )
			return CSteamID( (uint64)v );
	}
	return CSteamID( (uint64)0x0110000100000001ULL );
}

static const char *GetLocalPersonaName()
{
	static char nameBuf[128];
	DWORD n = GetEnvironmentVariableA( "L4D2_PLAYER_NAME", nameBuf, sizeof( nameBuf ) );
	return ( n > 0 && n < sizeof( nameBuf ) ) ? nameBuf : "Survivor";
}

// --- Offline callback dispatch queue (Client + GameServer) ---
struct RegisteredCallback
{
	CCallbackBase *cb;
	int iCallback;
};

struct QueuedCallback
{
	int iCallback;
	bool bGameServer;
	unsigned char data[256];
	int size;
};

struct RegisteredCallResult
{
	CCallbackBase *cb;
	SteamAPICall_t hAPICall;
};

struct QueuedCallResult
{
	SteamAPICall_t hAPICall;
	int iCallback;
	unsigned char data[256];
	int size;
};

static RegisteredCallback g_RegCallbacks[512];
static int g_RegCallbackCount = 0;
static QueuedCallback g_QueuedCallbacks[256];
static int g_QueuedCallbackCount = 0;
static RegisteredCallResult g_RegCallResults[256];
static int g_RegCallResultCount = 0;
static QueuedCallResult g_QueuedCallResults[256];
static int g_QueuedCallResultCount = 0;
static uint64 g_ApiCallSeq = 1000;
static CRITICAL_SECTION g_CbLock;
static LONG g_CbInit = 0;

static void CbEnsureInit()
{
	if ( g_CbInit == 2 )
		return;
	if ( InterlockedCompareExchange( &g_CbInit, 1, 0 ) == 0 )
	{
		InitializeCriticalSection( &g_CbLock );
		InterlockedExchange( &g_CbInit, 2 );
	}
	else
	{
		while ( g_CbInit != 2 )
			Sleep( 0 );
	}
}

static SteamAPICall_t AllocApiCallHandle()
{
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	SteamAPICall_t h = (SteamAPICall_t)( ++g_ApiCallSeq );
	LeaveCriticalSection( &g_CbLock );
	return h;
}

static void RegisterCallbackImpl( CCallbackBase *pCallback, int iCallback )
{
	if ( !pCallback ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	for ( int i = 0; i < g_RegCallbackCount; ++i )
	{
		if ( g_RegCallbacks[i].cb == pCallback )
		{
			g_RegCallbacks[i].iCallback = iCallback;
			LeaveCriticalSection( &g_CbLock );
			return;
		}
	}
	if ( g_RegCallbackCount < 512 )
	{
		g_RegCallbacks[g_RegCallbackCount].cb = pCallback;
		g_RegCallbacks[g_RegCallbackCount].iCallback = iCallback;
		g_RegCallbackCount++;
	}
	LeaveCriticalSection( &g_CbLock );
}

static void UnregisterCallbackImpl( CCallbackBase *pCallback )
{
	if ( !pCallback ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	for ( int i = 0; i < g_RegCallbackCount; ++i )
	{
		if ( g_RegCallbacks[i].cb == pCallback )
		{
			g_RegCallbacks[i] = g_RegCallbacks[g_RegCallbackCount - 1];
			g_RegCallbackCount--;
			break;
		}
	}
	LeaveCriticalSection( &g_CbLock );
}

static void QueueCallbackImpl( int iCallback, bool bGameServer, const void *pData, int cbData )
{
	if ( cbData < 0 || cbData > 256 ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	if ( g_QueuedCallbackCount < 256 )
	{
		QueuedCallback &q = g_QueuedCallbacks[g_QueuedCallbackCount++];
		q.iCallback = iCallback;
		q.bGameServer = bGameServer;
		q.size = cbData;
		if ( cbData > 0 && pData )
			memcpy( q.data, pData, cbData );
	}
	LeaveCriticalSection( &g_CbLock );
}

static void RegisterCallResultImpl( CCallbackBase *pCallback, SteamAPICall_t hAPICall )
{
	if ( !pCallback || hAPICall == 0 ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	for ( int i = 0; i < g_RegCallResultCount; ++i )
	{
		if ( g_RegCallResults[i].cb == pCallback && g_RegCallResults[i].hAPICall == hAPICall )
		{
			LeaveCriticalSection( &g_CbLock );
			return;
		}
	}
	if ( g_RegCallResultCount < 256 )
	{
		g_RegCallResults[g_RegCallResultCount].cb = pCallback;
		g_RegCallResults[g_RegCallResultCount].hAPICall = hAPICall;
		g_RegCallResultCount++;
	}
	LeaveCriticalSection( &g_CbLock );
}

static void UnregisterCallResultImpl( CCallbackBase *pCallback, SteamAPICall_t hAPICall )
{
	if ( !pCallback ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	for ( int i = 0; i < g_RegCallResultCount; )
	{
		if ( g_RegCallResults[i].cb == pCallback && ( hAPICall == 0 || g_RegCallResults[i].hAPICall == hAPICall ) )
		{
			g_RegCallResults[i] = g_RegCallResults[--g_RegCallResultCount];
		}
		else
		{
			++i;
		}
	}
	LeaveCriticalSection( &g_CbLock );
}

static void QueueCallResultImpl( SteamAPICall_t hAPICall, int iCallback, const void *pData, int cbData )
{
	if ( hAPICall == 0 || cbData < 0 || cbData > 256 ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	if ( g_QueuedCallResultCount < 256 )
	{
		QueuedCallResult &q = g_QueuedCallResults[g_QueuedCallResultCount++];
		q.hAPICall = hAPICall;
		q.iCallback = iCallback;
		q.size = cbData;
		if ( cbData > 0 && pData )
			memcpy( q.data, pData, cbData );
	}
	LeaveCriticalSection( &g_CbLock );
}

static void DispatchCallbacksImpl( bool bGameServer )
{
	CbEnsureInit();

	// Dispatch CallResults FIRST (so e.g. LobbyCreated_t registers LobbyEnter_t before broadcast callbacks fire)
	if ( !bGameServer )
	{
		QueuedCallResult localCR[64];
		int localCRCount = 0;
		EnterCriticalSection( &g_CbLock );
		int keepCR = 0;
		for ( int i = 0; i < g_QueuedCallResultCount; ++i )
		{
			bool hasReg = false;
			for ( int r = 0; r < g_RegCallResultCount; ++r )
			{
				if ( g_RegCallResults[r].hAPICall == g_QueuedCallResults[i].hAPICall )
				{
					hasReg = true;
					break;
				}
			}
			if ( hasReg && localCRCount < 64 )
				localCR[localCRCount++] = g_QueuedCallResults[i];
			else
				g_QueuedCallResults[keepCR++] = g_QueuedCallResults[i];
		}
		g_QueuedCallResultCount = keepCR;
		LeaveCriticalSection( &g_CbLock );

		for ( int q = 0; q < localCRCount; ++q )
		{
			CCallbackBase *targets[16];
			int targetCount = 0;
			EnterCriticalSection( &g_CbLock );
			for ( int r = 0; r < g_RegCallResultCount; )
			{
				if ( g_RegCallResults[r].hAPICall == localCR[q].hAPICall && targetCount < 16 )
				{
					targets[targetCount++] = g_RegCallResults[r].cb;
					g_RegCallResults[r] = g_RegCallResults[--g_RegCallResultCount];
				}
				else
				{
					++r;
				}
			}
			LeaveCriticalSection( &g_CbLock );

			for ( int t = 0; t < targetCount; ++t )
				targets[t]->Run( localCR[q].data, false, localCR[q].hAPICall );
		}
	}

	QueuedCallback localQueue[64];
	int localCount = 0;

	EnterCriticalSection( &g_CbLock );
	int writeIdx = 0;
	for ( int i = 0; i < g_QueuedCallbackCount; ++i )
	{
		if ( g_QueuedCallbacks[i].bGameServer == bGameServer && localCount < 64 )
		{
			localQueue[localCount++] = g_QueuedCallbacks[i];
		}
		else
		{
			g_QueuedCallbacks[writeIdx++] = g_QueuedCallbacks[i];
		}
	}
	g_QueuedCallbackCount = writeIdx;
	LeaveCriticalSection( &g_CbLock );

	for ( int q = 0; q < localCount; ++q )
	{
		CCallbackBase *targets[64];
		int targetCount = 0;
		EnterCriticalSection( &g_CbLock );
		for ( int i = 0; i < g_RegCallbackCount; ++i )
		{
			if ( g_RegCallbacks[i].iCallback == localQueue[q].iCallback && targetCount < 64 )
			{
				bool cbIsGS = ( ( *(const uint8 *)((const char *)g_RegCallbacks[i].cb + sizeof(void *)) & 0x02 ) != 0 );
				if ( cbIsGS == bGameServer )
					targets[targetCount++] = g_RegCallbacks[i].cb;
			}
		}
		LeaveCriticalSection( &g_CbLock );

		for ( int t = 0; t < targetCount; ++t )
		{
			targets[t]->Run( localQueue[q].data );
		}
	}
}

// --- Offline Auth Ticket & GameServer Auth Handshake ---
struct OfflineAuthTicket
{
	char magic[8];
	uint64 steamID;
	uint32 appID;
	uint32 handle;
	uint32 pad[2];
};

static int FillOfflineAuthTicket( void *pBuf, int cbMax )
{
	if ( !pBuf || cbMax < (int)sizeof( OfflineAuthTicket ) )
		return 0;
	OfflineAuthTicket t;
	memset( &t, 0, sizeof( t ) );
	memcpy( t.magic, "L4D2OFFL", 8 );
	t.steamID = GetLocalSteamID().ConvertToUint64();
	t.appID = k_L4D2AppID;
	t.handle = ++g_AuthTicketSeq;
	memcpy( pBuf, &t, sizeof( t ) );
	return (int)sizeof( t );
}

static HAuthTicket IssueOfflineAuthTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket, bool bGameServer )
{
	int written = FillOfflineAuthTicket( pTicket, cbMaxTicket );
	if ( written <= 0 )
	{
		if ( pcbTicket ) *pcbTicket = 0;
		return k_HAuthTicketInvalid;
	}
	if ( pcbTicket ) *pcbTicket = (uint32)written;
	HAuthTicket h = (HAuthTicket)g_AuthTicketSeq;
	GetAuthSessionTicketResponse_t resp;
	resp.m_hAuthTicket = h;
	resp.m_eResult = k_EResultOK;
	QueueCallbackImpl( GetAuthSessionTicketResponse_t::k_iCallback, bGameServer, &resp, sizeof( resp ) );
	return h;
}

static EBeginAuthSessionResult HandleBeginAuthSession( const void *pAuthTicket, int cbAuthTicket, CSteamID steamID, bool bGameServer )
{
	if ( !pAuthTicket || cbAuthTicket <= 0 )
		return k_EBeginAuthSessionResultInvalidTicket;
	ValidateAuthTicketResponse_t resp;
	resp.m_SteamID = steamID.IsValid() ? steamID : GetLocalSteamID();
	resp.m_eAuthSessionResponse = k_EAuthSessionResponseOK;
	QueueCallbackImpl( ValidateAuthTicketResponse_t::k_iCallback, bGameServer, &resp, sizeof( resp ) );
	return k_EBeginAuthSessionResultOK;
}

static bool HandleGSUserConnectAndAuth( uint32, const void *pvAuthBlob, uint32 cubAuthBlobSize, CSteamID *pSteamIDUser )
{
	CSteamID uid = GetLocalSteamID();
	if ( pvAuthBlob && cubAuthBlobSize >= sizeof( OfflineAuthTicket ) )
	{
		const OfflineAuthTicket *t = (const OfflineAuthTicket *)pvAuthBlob;
		if ( memcmp( t->magic, "L4D2OFFL", 8 ) == 0 && t->steamID != 0 )
			uid = CSteamID( t->steamID );
	}
	if ( pSteamIDUser ) *pSteamIDUser = uid;
	GSClientApprove_t approve;
	approve.m_SteamID = uid;
	QueueCallbackImpl( GSClientApprove_t::k_iCallback, true, &approve, sizeof( approve ) );
	return true;
}

static void HandleGameServerLogOn()
{
	g_GameServerLoggedOn = true;
	SteamServersConnected_t conn;
	memset( &conn, 0, sizeof( conn ) );
	QueueCallbackImpl( SteamServersConnected_t::k_iCallback, true, &conn, sizeof( conn ) );
	GSPolicyResponse_t pol;
	pol.m_bSecure = 0;
	QueueCallbackImpl( GSPolicyResponse_t::k_iCallback, true, &pol, sizeof( pol ) );
}

static void QueueUserStatsReceived()
{
	UserStatsReceived_t ev;
	ev.m_nGameID = k_L4D2AppID;
	ev.m_eResult = k_EResultOK;
	ev.m_steamIDUser = GetLocalSteamID();
	QueueCallbackImpl( UserStatsReceived_t::k_iCallback, false, &ev, sizeof( ev ) );
}

#include "steam_networking_l4d2.h"
#include "steam_matchmaking_l4d2.h"

class CSteamClientOffline;
class CSteamUserOffline;
class CSteamFriendsOffline;
class CSteamUtilsOffline;
class CSteamAppsOffline;
class CSteamMatchmakingOffline;
class CSteamMatchmakingServersOffline;
class CSteamUserStatsOffline;
class CSteamNetworkingOffline;
class CSteamRemoteStorageOffline;
class CSteamGameCoordinatorOffline;
class CSteamHTTPOffline;
class CSteamScreenshotsOffline;
class CSteamGameServerOffline;
class CSteamGameServerStatsOffline;
class CSteamUnifiedMessagesOffline;
class CSteamContentServerOffline;

extern CSteamClientOffline g_SteamClient;
extern CSteamUserOffline g_SteamUser;
extern CSteamFriendsOffline g_SteamFriends;
extern CSteamUtilsOffline g_SteamUtils;
extern CSteamAppsOffline g_SteamApps;
extern CSteamMatchmakingOffline g_SteamMatchmaking;
extern CSteamMatchmakingServersOffline g_SteamMatchmakingServers;
extern CSteamUserStatsOffline g_SteamUserStats;
extern CSteamNetworkingOffline g_SteamNetworking;
extern CSteamRemoteStorageOffline g_SteamRemoteStorage;
extern CSteamGameCoordinatorOffline g_SteamGameCoordinator;
extern CSteamHTTPOffline g_SteamHTTP;
extern CSteamScreenshotsOffline g_SteamScreenshots;
extern CSteamGameServerOffline g_SteamGameServer;
extern CSteamGameServerStatsOffline g_SteamGameServerStats;
extern CSteamUnifiedMessagesOffline g_SteamUnifiedMessages;
extern CSteamContentServerOffline g_SteamContentServer;

static void *LookupGenericInterface( const char *pchVersion );

class CSteamUserOffline : public ISteamUser
{
public:
	virtual HSteamUser GetHSteamUser(  ) { SteamTraceMethod( "ISteamUser", "GetHSteamUser" ); return 1; }
	virtual bool BLoggedOn(  ) { SteamTraceMethod( "ISteamUser", "BLoggedOn" ); return true; }
	virtual CSteamID GetSteamID(  ) { SteamTraceMethod( "ISteamUser", "GetSteamID" ); return GetLocalSteamID(); }
	virtual int InitiateGameConnection( void *pAuthBlob, int cbMaxAuthBlob, CSteamID steamIDGameServer, uint32 unIPServer, uint16 usPortServer, bool bSecure ) { SteamTraceMethod( "ISteamUser", "InitiateGameConnection" ); return FillOfflineAuthTicket( pAuthBlob, cbMaxAuthBlob ); }
	virtual void TerminateGameConnection( uint32 unIPServer, uint16 usPortServer ) { SteamTraceMethod( "ISteamUser", "TerminateGameConnection" ); return; }
	virtual void TrackAppUsageEvent( CGameID gameID, int eAppUsageEvent, const char *pchExtraInfo ) { SteamTraceMethod( "ISteamUser", "TrackAppUsageEvent" );  }
	virtual bool GetUserDataFolder( char *pchBuffer, int cubBuffer ) { SteamTraceMethod( "ISteamUser", "GetUserDataFolder" ); if ( pchBuffer && cubBuffer > 0 ) { strncpy( pchBuffer, ".", cubBuffer ); pchBuffer[cubBuffer - 1] = 0; return true; } return false; }
	virtual void StartVoiceRecording(  ) { SteamTraceMethod( "ISteamUser", "StartVoiceRecording" );  }
	virtual void StopVoiceRecording(  ) { SteamTraceMethod( "ISteamUser", "StopVoiceRecording" );  }
	virtual EVoiceResult GetAvailableVoice( uint32 *pcbCompressed, uint32 *pcbUncompressed, uint32 nUncompressedVoiceDesiredSampleRate ) { SteamTraceMethod( "ISteamUser", "GetAvailableVoice" ); return (EVoiceResult)0; }
	virtual EVoiceResult GetVoice( bool bWantCompressed, void *pDestBuffer, uint32 cbDestBufferSize, uint32 *nBytesWritten, bool bWantUncompressed, void *pUncompressedDestBuffer, uint32 cbUncompressedDestBufferSize, uint32 *nUncompressBytesWritten, uint32 nUncompressedVoiceDesiredSampleRate ) { SteamTraceMethod( "ISteamUser", "GetVoice" ); return (EVoiceResult)0; }
	virtual EVoiceResult DecompressVoice( const void *pCompressed, uint32 cbCompressed, void *pDestBuffer, uint32 cbDestBufferSize, uint32 *nBytesWritten, uint32 nDesiredSampleRate ) { SteamTraceMethod( "ISteamUser", "DecompressVoice" ); return (EVoiceResult)0; }
	virtual uint32 GetVoiceOptimalSampleRate(  ) { SteamTraceMethod( "ISteamUser", "GetVoiceOptimalSampleRate" ); return 0; }
	virtual HAuthTicket GetAuthSessionTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket ) { SteamTraceMethod( "ISteamUser", "GetAuthSessionTicket" ); return IssueOfflineAuthTicket( pTicket, cbMaxTicket, pcbTicket, false ); }
	virtual EBeginAuthSessionResult BeginAuthSession( const void *pAuthTicket, int cbAuthTicket, CSteamID steamID ) { SteamTraceMethod( "ISteamUser", "BeginAuthSession" ); return HandleBeginAuthSession( pAuthTicket, cbAuthTicket, steamID, false ); }
	virtual void EndAuthSession( CSteamID steamID ) { SteamTraceMethod( "ISteamUser", "EndAuthSession" ); return; }
	virtual void CancelAuthTicket( HAuthTicket hAuthTicket ) { SteamTraceMethod( "ISteamUser", "CancelAuthTicket" ); return; }
	virtual EUserHasLicenseForAppResult UserHasLicenseForApp( CSteamID steamID, AppId_t appID ) { SteamTraceMethod( "ISteamUser", "UserHasLicenseForApp" ); return k_EUserHasLicenseResultHasLicense; }
	virtual bool BIsBehindNAT(  ) { SteamTraceMethod( "ISteamUser", "BIsBehindNAT" ); return false; }
	virtual void AdvertiseGame( CSteamID steamIDGameServer, uint32 unIPServer, uint16 usPortServer ) { SteamTraceMethod( "ISteamUser", "AdvertiseGame" );  }
	virtual SteamAPICall_t RequestEncryptedAppTicket( void *pDataToInclude, int cbDataToInclude ) { SteamTraceMethod( "ISteamUser", "RequestEncryptedAppTicket" ); return 0; }
	virtual bool GetEncryptedAppTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket ) { SteamTraceMethod( "ISteamUser", "GetEncryptedAppTicket" ); return false; }
};
class CSteamFriendsOffline : public ISteamFriends
{
public:
	virtual const char * GetPersonaName(  ) { SteamTraceMethod( "ISteamFriends", "GetPersonaName" ); const char *n = GetLocalPersonaName(); L4D2OfflineMM::RegisterLocalPersonaName( GetLocalSteamID().ConvertToUint64(), n ); return n; }
	virtual SteamAPICall_t SetPersonaName( const char *pchPersonaName ) { SteamTraceMethod( "ISteamFriends", "SetPersonaName" ); return 0; }
	virtual EPersonaState GetPersonaState(  ) { SteamTraceMethod( "ISteamFriends", "GetPersonaState" ); return k_EPersonaStateOnline; }
	virtual int GetFriendCount( int iFriendFlags ) { SteamTraceMethod( "ISteamFriends", "GetFriendCount" ); return 0; }
	virtual CSteamID GetFriendByIndex( int iFriend, int iFriendFlags ) { SteamTraceMethod( "ISteamFriends", "GetFriendByIndex" ); return CSteamID(); }
	virtual EFriendRelationship GetFriendRelationship( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendRelationship" ); return (EFriendRelationship)0; }
	virtual EPersonaState GetFriendPersonaState( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendPersonaState" ); return k_EPersonaStateOffline; }
	virtual const char * GetFriendPersonaName( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendPersonaName" ); if ( steamIDFriend == GetLocalSteamID() ) { const char *n = GetLocalPersonaName(); L4D2OfflineMM::RegisterLocalPersonaName( steamIDFriend.ConvertToUint64(), n ); return n; } std::string found; if ( L4D2OfflineMM::LookupPersonaName( steamIDFriend.ConvertToUint64(), found ) ) return L4D2OfflineMM::g_OfflineMM.InternReturn( found ); return GetLocalPersonaName(); }
	virtual bool GetFriendGamePlayed( CSteamID steamIDFriend, FriendGameInfo_t *pFriendGameInfo ) { SteamTraceMethod( "ISteamFriends", "GetFriendGamePlayed" ); return false; }
	virtual const char * GetFriendPersonaNameHistory( CSteamID steamIDFriend, int iPersonaName ) { SteamTraceMethod( "ISteamFriends", "GetFriendPersonaNameHistory" ); return NULL; }
	virtual bool HasFriend( CSteamID steamIDFriend, int iFriendFlags ) { SteamTraceMethod( "ISteamFriends", "HasFriend" ); return false; }
	virtual int GetClanCount(  ) { SteamTraceMethod( "ISteamFriends", "GetClanCount" ); return 0; }
	virtual CSteamID GetClanByIndex( int iClan ) { SteamTraceMethod( "ISteamFriends", "GetClanByIndex" ); return CSteamID(); }
	virtual const char * GetClanName( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "GetClanName" ); return ""; }
	virtual const char * GetClanTag( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "GetClanTag" ); return ""; }
	virtual bool GetClanActivityCounts( CSteamID steamIDClan, int *pnOnline, int *pnInGame, int *pnChatting ) { SteamTraceMethod( "ISteamFriends", "GetClanActivityCounts" ); return false; }
	virtual SteamAPICall_t DownloadClanActivityCounts( CSteamID *psteamIDClans, int cClansToRequest ) { SteamTraceMethod( "ISteamFriends", "DownloadClanActivityCounts" ); return 0; }
	virtual int GetFriendCountFromSource( CSteamID steamIDSource ) { SteamTraceMethod( "ISteamFriends", "GetFriendCountFromSource" ); return 0; }
	virtual CSteamID GetFriendFromSourceByIndex( CSteamID steamIDSource, int iFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendFromSourceByIndex" ); return CSteamID(); }
	virtual bool IsUserInSource( CSteamID steamIDUser, CSteamID steamIDSource ) { SteamTraceMethod( "ISteamFriends", "IsUserInSource" ); return false; }
	virtual void SetInGameVoiceSpeaking( CSteamID steamIDUser, bool bSpeaking ) { SteamTraceMethod( "ISteamFriends", "SetInGameVoiceSpeaking" );  }
	virtual void ActivateGameOverlay( const char *pchDialog ) { SteamTraceMethod( "ISteamFriends", "ActivateGameOverlay" );  }
	virtual void ActivateGameOverlayToUser( const char *pchDialog, CSteamID steamID ) { SteamTraceMethod( "ISteamFriends", "ActivateGameOverlayToUser" );  }
	virtual void ActivateGameOverlayToWebPage( const char *pchURL ) { SteamTraceMethod( "ISteamFriends", "ActivateGameOverlayToWebPage" );  }
	virtual void ActivateGameOverlayToStore( AppId_t nAppID, EOverlayToStoreFlag eFlag ) { SteamTraceMethod( "ISteamFriends", "ActivateGameOverlayToStore" );  }
	virtual void SetPlayedWith( CSteamID steamIDUserPlayedWith ) { SteamTraceMethod( "ISteamFriends", "SetPlayedWith" );  }
	virtual void ActivateGameOverlayInviteDialog( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamFriends", "ActivateGameOverlayInviteDialog" );  }
	virtual int GetSmallFriendAvatar( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetSmallFriendAvatar" ); return 0; }
	virtual int GetMediumFriendAvatar( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetMediumFriendAvatar" ); return 0; }
	virtual int GetLargeFriendAvatar( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetLargeFriendAvatar" ); return 0; }
	virtual bool RequestUserInformation( CSteamID steamIDUser, bool bRequireNameOnly ) { SteamTraceMethod( "ISteamFriends", "RequestUserInformation" ); return false; }
	virtual SteamAPICall_t RequestClanOfficerList( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "RequestClanOfficerList" ); return 0; }
	virtual CSteamID GetClanOwner( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "GetClanOwner" ); return CSteamID(); }
	virtual int GetClanOfficerCount( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "GetClanOfficerCount" ); return 0; }
	virtual CSteamID GetClanOfficerByIndex( CSteamID steamIDClan, int iOfficer ) { SteamTraceMethod( "ISteamFriends", "GetClanOfficerByIndex" ); return CSteamID(); }
	virtual uint32 GetUserRestrictions(  ) { SteamTraceMethod( "ISteamFriends", "GetUserRestrictions" ); return 0; }
	virtual bool SetRichPresence( const char *pchKey, const char *pchValue ) { SteamTraceMethod( "ISteamFriends", "SetRichPresence" ); return false; }
	virtual void ClearRichPresence(  ) { SteamTraceMethod( "ISteamFriends", "ClearRichPresence" );  }
	virtual const char * GetFriendRichPresence( CSteamID steamIDFriend, const char *pchKey ) { SteamTraceMethod( "ISteamFriends", "GetFriendRichPresence" ); return ""; }
	virtual int GetFriendRichPresenceKeyCount( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendRichPresenceKeyCount" ); return 0; }
	virtual const char * GetFriendRichPresenceKeyByIndex( CSteamID steamIDFriend, int iKey ) { SteamTraceMethod( "ISteamFriends", "GetFriendRichPresenceKeyByIndex" ); return ""; }
	virtual void RequestFriendRichPresence( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "RequestFriendRichPresence" );  }
	virtual bool InviteUserToGame( CSteamID steamIDFriend, const char *pchConnectString ) { SteamTraceMethod( "ISteamFriends", "InviteUserToGame" ); return false; }
	virtual int GetCoplayFriendCount(  ) { SteamTraceMethod( "ISteamFriends", "GetCoplayFriendCount" ); return 0; }
	virtual CSteamID GetCoplayFriend( int iCoplayFriend ) { SteamTraceMethod( "ISteamFriends", "GetCoplayFriend" ); return CSteamID(); }
	virtual int GetFriendCoplayTime( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendCoplayTime" ); return 0; }
	virtual AppId_t GetFriendCoplayGame( CSteamID steamIDFriend ) { SteamTraceMethod( "ISteamFriends", "GetFriendCoplayGame" ); return 0; }
	virtual SteamAPICall_t JoinClanChatRoom( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "JoinClanChatRoom" ); return 0; }
	virtual bool LeaveClanChatRoom( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "LeaveClanChatRoom" ); return false; }
	virtual int GetClanChatMemberCount( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamFriends", "GetClanChatMemberCount" ); return 0; }
	virtual CSteamID GetChatMemberByIndex( CSteamID steamIDClan, int iUser ) { SteamTraceMethod( "ISteamFriends", "GetChatMemberByIndex" ); return CSteamID(); }
	virtual bool SendClanChatMessage( CSteamID steamIDClanChat, const char *pchText ) { SteamTraceMethod( "ISteamFriends", "SendClanChatMessage" ); return false; }
	virtual int GetClanChatMessage( CSteamID steamIDClanChat, int iMessage, void *prgchText, int cchTextMax, EChatEntryType *, CSteamID * ) { SteamTraceMethod( "ISteamFriends", "GetClanChatMessage" ); return 0; }
	virtual bool IsClanChatAdmin( CSteamID steamIDClanChat, CSteamID steamIDUser ) { SteamTraceMethod( "ISteamFriends", "IsClanChatAdmin" ); return false; }
	virtual bool IsClanChatWindowOpenInSteam( CSteamID steamIDClanChat ) { SteamTraceMethod( "ISteamFriends", "IsClanChatWindowOpenInSteam" ); return false; }
	virtual bool OpenClanChatWindowInSteam( CSteamID steamIDClanChat ) { SteamTraceMethod( "ISteamFriends", "OpenClanChatWindowInSteam" ); return false; }
	virtual bool CloseClanChatWindowInSteam( CSteamID steamIDClanChat ) { SteamTraceMethod( "ISteamFriends", "CloseClanChatWindowInSteam" ); return false; }
	virtual bool SetListenForFriendsMessages( bool bInterceptEnabled ) { SteamTraceMethod( "ISteamFriends", "SetListenForFriendsMessages" ); return false; }
	virtual bool ReplyToFriendMessage( CSteamID steamIDFriend, const char *pchMsgToSend ) { SteamTraceMethod( "ISteamFriends", "ReplyToFriendMessage" ); return false; }
	virtual int GetFriendMessage( CSteamID steamIDFriend, int iMessageID, void *pvData, int cubData, EChatEntryType *peChatEntryType ) { SteamTraceMethod( "ISteamFriends", "GetFriendMessage" ); return 0; }
	virtual SteamAPICall_t GetFollowerCount( CSteamID steamID ) { SteamTraceMethod( "ISteamFriends", "GetFollowerCount" ); return 0; }
	virtual SteamAPICall_t IsFollowing( CSteamID steamID ) { SteamTraceMethod( "ISteamFriends", "IsFollowing" ); return 0; }
	virtual SteamAPICall_t EnumerateFollowingList( uint32 unStartIndex ) { SteamTraceMethod( "ISteamFriends", "EnumerateFollowingList" ); return 0; }
};
class CSteamUtilsOffline : public ISteamUtils
{
public:
	virtual uint32 GetSecondsSinceAppActive(  ) { SteamTraceMethod( "ISteamUtils", "GetSecondsSinceAppActive" ); return ( GetTickCount() - g_StartTick ) / 1000; }
	virtual uint32 GetSecondsSinceComputerActive(  ) { SteamTraceMethod( "ISteamUtils", "GetSecondsSinceComputerActive" ); return 0; }
	virtual EUniverse GetConnectedUniverse(  ) { SteamTraceMethod( "ISteamUtils", "GetConnectedUniverse" ); return k_EUniversePublic; }
	virtual uint32 GetServerRealTime(  ) { SteamTraceMethod( "ISteamUtils", "GetServerRealTime" ); return (uint32)time( NULL ); }
	virtual const char * GetIPCountry(  ) { SteamTraceMethod( "ISteamUtils", "GetIPCountry" ); return "US"; }
	virtual bool GetImageSize( int iImage, uint32 *pnWidth, uint32 *pnHeight ) { SteamTraceMethod( "ISteamUtils", "GetImageSize" ); return false; }
	virtual bool GetImageRGBA( int iImage, uint8 *pubDest, int nDestBufferSize ) { SteamTraceMethod( "ISteamUtils", "GetImageRGBA" ); return false; }
	virtual bool GetCSERIPPort( uint32 *unIP, uint16 *usPort ) { SteamTraceMethod( "ISteamUtils", "GetCSERIPPort" ); return false; }
	virtual uint8 GetCurrentBatteryPower(  ) { SteamTraceMethod( "ISteamUtils", "GetCurrentBatteryPower" ); return 255; }
	virtual uint32 GetAppID(  ) { SteamTraceMethod( "ISteamUtils", "GetAppID" ); return k_L4D2AppID; }
	virtual void SetOverlayNotificationPosition( ENotificationPosition eNotificationPosition ) { SteamTraceMethod( "ISteamUtils", "SetOverlayNotificationPosition" );  }
	virtual bool IsAPICallCompleted( SteamAPICall_t hSteamAPICall, bool *pbFailed ) { SteamTraceMethod( "ISteamUtils", "IsAPICallCompleted" ); return false; }
	virtual ESteamAPICallFailure GetAPICallFailureReason( SteamAPICall_t hSteamAPICall ) { SteamTraceMethod( "ISteamUtils", "GetAPICallFailureReason" ); return (ESteamAPICallFailure)0; }
	virtual bool GetAPICallResult( SteamAPICall_t hSteamAPICall, void *pCallback, int cubCallback, int iCallbackExpected, bool *pbFailed ) { SteamTraceMethod( "ISteamUtils", "GetAPICallResult" ); return false; }
	virtual void RunFrame(  ) { SteamTraceMethod( "ISteamUtils", "RunFrame" );  }
	virtual uint32 GetIPCCallCount(  ) { SteamTraceMethod( "ISteamUtils", "GetIPCCallCount" ); return ++g_IPCCallCount; }
	virtual void SetWarningMessageHook( SteamAPIWarningMessageHook_t pFunction ) { SteamTraceMethod( "ISteamUtils", "SetWarningMessageHook" );  }
	virtual bool IsOverlayEnabled(  ) { SteamTraceMethod( "ISteamUtils", "IsOverlayEnabled" ); return false; }
	virtual bool BOverlayNeedsPresent(  ) { SteamTraceMethod( "ISteamUtils", "BOverlayNeedsPresent" ); return false; }
	virtual SteamAPICall_t CheckFileSignature( const char *szFileName ) { SteamTraceMethod( "ISteamUtils", "CheckFileSignature" ); return 0; }
	virtual bool ShowGamepadTextInput( EGamepadTextInputMode eInputMode, EGamepadTextInputLineMode eLineInputMode, const char *pchDescription, uint32 unCharMax ) { SteamTraceMethod( "ISteamUtils", "ShowGamepadTextInput" ); return false; }
	virtual uint32 GetEnteredGamepadTextLength(  ) { SteamTraceMethod( "ISteamUtils", "GetEnteredGamepadTextLength" ); return 0; }
	virtual bool GetEnteredGamepadTextInput( char *pchText, uint32 cchText ) { SteamTraceMethod( "ISteamUtils", "GetEnteredGamepadTextInput" ); return false; }
};
class CSteamAppsOffline : public ISteamApps
{
public:
	virtual bool BIsSubscribed(  ) { SteamTraceMethod( "ISteamApps", "BIsSubscribed" ); return true; }
	virtual bool BIsLowViolence(  ) { SteamTraceMethod( "ISteamApps", "BIsLowViolence" ); return false; }
	virtual bool BIsCybercafe(  ) { SteamTraceMethod( "ISteamApps", "BIsCybercafe" ); return false; }
	virtual bool BIsVACBanned(  ) { SteamTraceMethod( "ISteamApps", "BIsVACBanned" ); return false; }
	virtual const char * GetCurrentGameLanguage(  ) { SteamTraceMethod( "ISteamApps", "GetCurrentGameLanguage" ); return "english"; }
	virtual const char * GetAvailableGameLanguages(  ) { SteamTraceMethod( "ISteamApps", "GetAvailableGameLanguages" ); return "english"; }
	virtual bool BIsSubscribedApp( AppId_t appID ) { SteamTraceMethod( "ISteamApps", "BIsSubscribedApp" ); return true; }
	virtual bool BIsDlcInstalled( AppId_t appID ) { SteamTraceMethod( "ISteamApps", "BIsDlcInstalled" ); return true; }
	virtual uint32 GetEarliestPurchaseUnixTime( AppId_t nAppID ) { SteamTraceMethod( "ISteamApps", "GetEarliestPurchaseUnixTime" ); return 0; }
	virtual bool BIsSubscribedFromFreeWeekend(  ) { SteamTraceMethod( "ISteamApps", "BIsSubscribedFromFreeWeekend" ); return false; }
	virtual int GetDLCCount(  ) { SteamTraceMethod( "ISteamApps", "GetDLCCount" ); return 0; }
	virtual bool BGetDLCDataByIndex( int iDLC, AppId_t *pAppID, bool *pbAvailable, char *pchName, int cchNameBufferSize ) { SteamTraceMethod( "ISteamApps", "BGetDLCDataByIndex" ); return false; }
	virtual void InstallDLC( AppId_t nAppID ) { SteamTraceMethod( "ISteamApps", "InstallDLC" );  }
	virtual void UninstallDLC( AppId_t nAppID ) { SteamTraceMethod( "ISteamApps", "UninstallDLC" );  }
	virtual void RequestAppProofOfPurchaseKey( AppId_t nAppID ) { SteamTraceMethod( "ISteamApps", "RequestAppProofOfPurchaseKey" );  }
	virtual bool GetCurrentBetaName( char *pchName, int cchNameBufferSize ) { SteamTraceMethod( "ISteamApps", "GetCurrentBetaName" ); return false; }
	virtual bool MarkContentCorrupt( bool bMissingFilesOnly ) { SteamTraceMethod( "ISteamApps", "MarkContentCorrupt" ); return false; }
	virtual uint32 GetInstalledDepots( DepotId_t *pvecDepots, uint32 cMaxDepots ) { SteamTraceMethod( "ISteamApps", "GetInstalledDepots" ); return 0; }
	virtual uint32 GetAppInstallDir( AppId_t appID, char *pchFolder, uint32 cchFolderBufferSize ) { SteamTraceMethod( "ISteamApps", "GetAppInstallDir" ); return 0; }
};
class CSteamMatchmakingOffline : public ISteamMatchmaking
{
public:
	virtual int GetFavoriteGameCount(  ) { SteamTraceMethod( "ISteamMatchmaking", "GetFavoriteGameCount" ); return 0; }
	virtual bool GetFavoriteGame( int iGame, AppId_t *pnAppID, uint32 *pnIP, uint16 *pnConnPort, uint16 *pnQueryPort, uint32 *punFlags, uint32 *pRTime32LastPlayedOnServer ) { SteamTraceMethod( "ISteamMatchmaking", "GetFavoriteGame" ); return false; }
	virtual int AddFavoriteGame( AppId_t nAppID, uint32 nIP, uint16 nConnPort, uint16 nQueryPort, uint32 unFlags, uint32 rTime32LastPlayedOnServer ) { SteamTraceMethod( "ISteamMatchmaking", "AddFavoriteGame" ); return 0; }
	virtual bool RemoveFavoriteGame( AppId_t nAppID, uint32 nIP, uint16 nConnPort, uint16 nQueryPort, uint32 unFlags ) { SteamTraceMethod( "ISteamMatchmaking", "RemoveFavoriteGame" ); return false; }
	virtual SteamAPICall_t RequestLobbyList(  ) { SteamTraceMethod( "ISteamMatchmaking", "RequestLobbyList" ); return L4D2OfflineMM::g_OfflineMM.RequestLobbyList( AllocApiCallHandle() ); }
	virtual void AddRequestLobbyListStringFilter( const char *pchKeyToMatch, const char *pchValueToMatch, ELobbyComparison eComparisonType ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListStringFilter" ); if ( pchKeyToMatch ) { L4D2OfflineMM::StringFilter f; f.key = pchKeyToMatch; f.val = pchValueToMatch ? pchValueToMatch : ""; f.cmp = eComparisonType; L4D2OfflineMM::g_OfflineMM.m_strFilters.push_back( f ); } }
	virtual void AddRequestLobbyListNumericalFilter( const char *pchKeyToMatch, int nValueToMatch, ELobbyComparison eComparisonType ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListNumericalFilter" ); if ( pchKeyToMatch ) { L4D2OfflineMM::NumFilter f; f.key = pchKeyToMatch; f.val = nValueToMatch; f.cmp = eComparisonType; L4D2OfflineMM::g_OfflineMM.m_numFilters.push_back( f ); } }
	virtual void AddRequestLobbyListNearValueFilter( const char *pchKeyToMatch, int nValueToBeCloseTo ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListNearValueFilter" ); }
	virtual void AddRequestLobbyListFilterSlotsAvailable( int nSlotsAvailable ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListFilterSlotsAvailable" ); L4D2OfflineMM::g_OfflineMM.m_minSlotsFilter = nSlotsAvailable; }
	virtual void AddRequestLobbyListDistanceFilter( ELobbyDistanceFilter eLobbyDistanceFilter ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListDistanceFilter" ); }
	virtual void AddRequestLobbyListResultCountFilter( int cMaxResults ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListResultCountFilter" ); if ( cMaxResults > 0 ) L4D2OfflineMM::g_OfflineMM.m_maxResultsFilter = cMaxResults; }
	virtual void AddRequestLobbyListCompatibleMembersFilter( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "AddRequestLobbyListCompatibleMembersFilter" ); }
	virtual CSteamID GetLobbyByIndex( int iLobby ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyByIndex" ); if ( iLobby < 0 || iLobby >= (int)L4D2OfflineMM::g_OfflineMM.m_lastSearchResults.size() ) return CSteamID(); return CSteamID( L4D2OfflineMM::g_OfflineMM.m_lastSearchResults[iLobby] ); }
	virtual SteamAPICall_t CreateLobby( ELobbyType eLobbyType, int cMaxMembers ) { SteamTraceMethod( "ISteamMatchmaking", "CreateLobby" ); return L4D2OfflineMM::g_OfflineMM.CreateLobby( eLobbyType, cMaxMembers, GetLocalSteamID().ConvertToUint64(), AllocApiCallHandle() ); }
	virtual SteamAPICall_t JoinLobby( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "JoinLobby" ); return L4D2OfflineMM::g_OfflineMM.JoinLobby( steamIDLobby.ConvertToUint64(), GetLocalSteamID().ConvertToUint64(), AllocApiCallHandle() ); }
	virtual void LeaveLobby( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "LeaveLobby" ); L4D2OfflineMM::g_OfflineMM.LeaveLobby( steamIDLobby.ConvertToUint64(), GetLocalSteamID().ConvertToUint64() ); }
	virtual bool InviteUserToLobby( CSteamID steamIDLobby, CSteamID steamIDInvitee ) { SteamTraceMethod( "ISteamMatchmaking", "InviteUserToLobby" ); return false; }
	virtual int GetNumLobbyMembers( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "GetNumLobbyMembers" ); L4D2OfflineMM::LobbyState st; return L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ? (int)st.members.size() : 0; }
	virtual CSteamID GetLobbyMemberByIndex( CSteamID steamIDLobby, int iMember ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyMemberByIndex" ); L4D2OfflineMM::LobbyState st; if ( L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) && iMember >= 0 && iMember < (int)st.members.size() ) return CSteamID( st.members[iMember] ); return CSteamID(); }
	virtual const char * GetLobbyData( CSteamID steamIDLobby, const char *pchKey ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyData" ); L4D2OfflineMM::LobbyState st; if ( pchKey && L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) { const char *v = L4D2OfflineMM::FindLobbyDataVal( st, pchKey ); if ( v ) return L4D2OfflineMM::g_OfflineMM.InternReturn( v ); } return ""; }
	virtual bool SetLobbyData( CSteamID steamIDLobby, const char *pchKey, const char *pchValue ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyData" ); return L4D2OfflineMM::g_OfflineMM.SetLobbyData( steamIDLobby.ConvertToUint64(), pchKey, pchValue ); }
	virtual int GetLobbyDataCount( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyDataCount" ); L4D2OfflineMM::LobbyState st; return L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ? (int)st.data.size() : 0; }
	virtual bool GetLobbyDataByIndex( CSteamID steamIDLobby, int iLobbyData, char *pchKey, int cchKeyBufferSize, char *pchValue, int cchValueBufferSize ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyDataByIndex" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) || iLobbyData < 0 || iLobbyData >= (int)st.data.size() ) return false; if ( pchKey && cchKeyBufferSize > 0 ) { strncpy( pchKey, st.data[iLobbyData].key.c_str(), cchKeyBufferSize - 1 ); pchKey[cchKeyBufferSize - 1] = 0; } if ( pchValue && cchValueBufferSize > 0 ) { strncpy( pchValue, st.data[iLobbyData].val.c_str(), cchValueBufferSize - 1 ); pchValue[cchValueBufferSize - 1] = 0; } return true; }
	virtual bool DeleteLobbyData( CSteamID steamIDLobby, const char *pchKey ) { SteamTraceMethod( "ISteamMatchmaking", "DeleteLobbyData" ); return L4D2OfflineMM::g_OfflineMM.DeleteLobbyData( steamIDLobby.ConvertToUint64(), pchKey ); }
	virtual const char * GetLobbyMemberData( CSteamID steamIDLobby, CSteamID steamIDUser, const char *pchKey ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyMemberData" ); L4D2OfflineMM::LobbyState st; if ( pchKey && L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) { uint64 u = steamIDUser.ConvertToUint64(); for ( size_t i = 0; i < st.memberData.size(); ++i ) if ( st.memberData[i].steamID == u && st.memberData[i].key == pchKey ) return L4D2OfflineMM::g_OfflineMM.InternReturn( st.memberData[i].val ); } return ""; }
	virtual void SetLobbyMemberData( CSteamID steamIDLobby, const char *pchKey, const char *pchValue ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyMemberData" ); L4D2OfflineMM::g_OfflineMM.SetLobbyMemberData( steamIDLobby.ConvertToUint64(), GetLocalSteamID().ConvertToUint64(), pchKey, pchValue ); }
	virtual bool SendLobbyChatMsg( CSteamID steamIDLobby, const void *pvMsgBody, int cubMsgBody ) { SteamTraceMethod( "ISteamMatchmaking", "SendLobbyChatMsg" ); return L4D2OfflineMM::g_OfflineMM.SendLobbyChatMsg( steamIDLobby.ConvertToUint64(), GetLocalSteamID().ConvertToUint64(), pvMsgBody, cubMsgBody ); }
	virtual int GetLobbyChatEntry( CSteamID steamIDLobby, int iChatID, CSteamID *pSteamIDUser, void *pvData, int cubData, EChatEntryType *peChatEntryType ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyChatEntry" ); return L4D2OfflineMM::g_OfflineMM.GetLobbyChatEntry( steamIDLobby.ConvertToUint64(), iChatID, pSteamIDUser, pvData, cubData, peChatEntryType ); }
	virtual bool RequestLobbyData( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "RequestLobbyData" ); return L4D2OfflineMM::g_OfflineMM.RequestLobbyData( steamIDLobby.ConvertToUint64() ); }
	virtual void SetLobbyGameServer( CSteamID steamIDLobby, uint32 unGameServerIP, uint16 unGameServerPort, CSteamID steamIDGameServer ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyGameServer" ); L4D2OfflineMM::g_OfflineMM.SetLobbyGameServer( steamIDLobby.ConvertToUint64(), unGameServerIP, unGameServerPort, steamIDGameServer.ConvertToUint64() ); }
	virtual bool GetLobbyGameServer( CSteamID steamIDLobby, uint32 *punGameServerIP, uint16 *punGameServerPort, CSteamID *psteamIDGameServer ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyGameServer" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) || ( st.gsIP == 0 && st.gsPort == 0 ) ) return false; if ( punGameServerIP ) *punGameServerIP = st.gsIP; if ( punGameServerPort ) *punGameServerPort = st.gsPort; if ( psteamIDGameServer ) *psteamIDGameServer = CSteamID( st.gsID ); return true; }
	virtual bool SetLobbyMemberLimit( CSteamID steamIDLobby, int cMaxMembers ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyMemberLimit" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) return false; st.maxMembers = cMaxMembers; st.rev++; return L4D2OfflineMM::g_OfflineMM.CommitHostLobbyMeta( st ); }
	virtual int GetLobbyMemberLimit( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyMemberLimit" ); L4D2OfflineMM::LobbyState st; return L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ? st.maxMembers : 0; }
	virtual bool SetLobbyType( CSteamID steamIDLobby, ELobbyType eLobbyType ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyType" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) return false; st.lobbyType = (int)eLobbyType; st.rev++; return L4D2OfflineMM::g_OfflineMM.CommitHostLobbyMeta( st ); }
	virtual bool SetLobbyJoinable( CSteamID steamIDLobby, bool bLobbyJoinable ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyJoinable" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) return false; st.joinable = bLobbyJoinable ? 1 : 0; st.rev++; return L4D2OfflineMM::g_OfflineMM.CommitHostLobbyMeta( st ); }
	virtual CSteamID GetLobbyOwner( CSteamID steamIDLobby ) { SteamTraceMethod( "ISteamMatchmaking", "GetLobbyOwner" ); L4D2OfflineMM::LobbyState st; if ( L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) && st.ownerID != 0 ) return CSteamID( st.ownerID ); return GetLocalSteamID(); }
	virtual bool SetLobbyOwner( CSteamID steamIDLobby, CSteamID steamIDNewOwner ) { SteamTraceMethod( "ISteamMatchmaking", "SetLobbyOwner" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) return false; st.ownerID = steamIDNewOwner.ConvertToUint64(); st.rev++; return L4D2OfflineMM::g_OfflineMM.CommitHostLobbyMeta( st ); }
	virtual bool SetLinkedLobby( CSteamID steamIDLobby, CSteamID steamIDLobbyDependent ) { SteamTraceMethod( "ISteamMatchmaking", "SetLinkedLobby" ); L4D2OfflineMM::LobbyState st; if ( !L4D2OfflineMM::g_OfflineMM.LoadLobby( steamIDLobby.ConvertToUint64(), st ) ) return false; st.linkedLobbyID = steamIDLobbyDependent.ConvertToUint64(); st.rev++; return L4D2OfflineMM::g_OfflineMM.CommitHostLobbyMeta( st ); }
};
class CSteamMatchmakingServersOffline : public ISteamMatchmakingServers
{
public:
	virtual HServerListRequest RequestInternetServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "RequestInternetServerList" ); return 0; }
	virtual HServerListRequest RequestLANServerList( AppId_t iApp, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "RequestLANServerList" ); return 0; }
	virtual HServerListRequest RequestFriendsServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "RequestFriendsServerList" ); return 0; }
	virtual HServerListRequest RequestFavoritesServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "RequestFavoritesServerList" ); return 0; }
	virtual HServerListRequest RequestHistoryServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "RequestHistoryServerList" ); return 0; }
	virtual HServerListRequest RequestSpectatorServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "RequestSpectatorServerList" ); return 0; }
	virtual void ReleaseRequest( HServerListRequest hServerListRequest ) { SteamTraceMethod( "ISteamMatchmakingServers", "ReleaseRequest" );  }
	virtual gameserveritem_t * GetServerDetails( HServerListRequest hRequest, int iServer ) { SteamTraceMethod( "ISteamMatchmakingServers", "GetServerDetails" ); return NULL; }
	virtual void CancelQuery( HServerListRequest hRequest ) { SteamTraceMethod( "ISteamMatchmakingServers", "CancelQuery" );  }
	virtual void RefreshQuery( HServerListRequest hRequest ) { SteamTraceMethod( "ISteamMatchmakingServers", "RefreshQuery" );  }
	virtual bool IsRefreshing( HServerListRequest hRequest ) { SteamTraceMethod( "ISteamMatchmakingServers", "IsRefreshing" ); return false; }
	virtual int GetServerCount( HServerListRequest hRequest ) { SteamTraceMethod( "ISteamMatchmakingServers", "GetServerCount" ); return 0; }
	virtual void RefreshServer( HServerListRequest hRequest, int iServer ) { SteamTraceMethod( "ISteamMatchmakingServers", "RefreshServer" );  }
	virtual HServerQuery PingServer( uint32 unIP, uint16 usPort, ISteamMatchmakingPingResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "PingServer" ); return 0; }
	virtual HServerQuery PlayerDetails( uint32 unIP, uint16 usPort, ISteamMatchmakingPlayersResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "PlayerDetails" ); return 0; }
	virtual HServerQuery ServerRules( uint32 unIP, uint16 usPort, ISteamMatchmakingRulesResponse *pRequestServersResponse ) { SteamTraceMethod( "ISteamMatchmakingServers", "ServerRules" ); return 0; }
	virtual void CancelServerQuery( HServerQuery hServerQuery ) { SteamTraceMethod( "ISteamMatchmakingServers", "CancelServerQuery" );  }
};
class CSteamUserStatsOffline : public ISteamUserStats
{
public:
	virtual bool RequestCurrentStats(  ) { SteamTraceMethod( "ISteamUserStats", "RequestCurrentStats" ); QueueUserStatsReceived(); return true; }
	virtual bool GetStat( const char *pchName, int32 *pData ) { SteamTraceMethod( "ISteamUserStats", "GetStat" ); return false; }
	virtual bool GetStat( const char *pchName, float *pData ) { SteamTraceMethod( "ISteamUserStats", "GetStat" ); return false; }
	virtual bool SetStat( const char *pchName, int32 nData ) { SteamTraceMethod( "ISteamUserStats", "SetStat" ); return false; }
	virtual bool SetStat( const char *pchName, float fData ) { SteamTraceMethod( "ISteamUserStats", "SetStat" ); return false; }
	virtual bool UpdateAvgRateStat( const char *pchName, float flCountThisSession, double dSessionLength ) { SteamTraceMethod( "ISteamUserStats", "UpdateAvgRateStat" ); return false; }
	virtual bool GetAchievement( const char *pchName, bool *pbAchieved ) { SteamTraceMethod( "ISteamUserStats", "GetAchievement" ); return false; }
	virtual bool SetAchievement( const char *pchName ) { SteamTraceMethod( "ISteamUserStats", "SetAchievement" ); return false; }
	virtual bool ClearAchievement( const char *pchName ) { SteamTraceMethod( "ISteamUserStats", "ClearAchievement" ); return false; }
	virtual bool GetAchievementAndUnlockTime( const char *pchName, bool *pbAchieved, uint32 *punUnlockTime ) { SteamTraceMethod( "ISteamUserStats", "GetAchievementAndUnlockTime" ); return false; }
	virtual bool StoreStats(  ) { SteamTraceMethod( "ISteamUserStats", "StoreStats" ); return true; }
	virtual int GetAchievementIcon( const char *pchName ) { SteamTraceMethod( "ISteamUserStats", "GetAchievementIcon" ); return 0; }
	virtual const char * GetAchievementDisplayAttribute( const char *pchName, const char *pchKey ) { SteamTraceMethod( "ISteamUserStats", "GetAchievementDisplayAttribute" ); return ""; }
	virtual bool IndicateAchievementProgress( const char *pchName, uint32 nCurProgress, uint32 nMaxProgress ) { SteamTraceMethod( "ISteamUserStats", "IndicateAchievementProgress" ); return false; }
	virtual uint32 GetNumAchievements(  ) { SteamTraceMethod( "ISteamUserStats", "GetNumAchievements" ); return 0; }
	virtual const char * GetAchievementName( uint32 iAchievement ) { SteamTraceMethod( "ISteamUserStats", "GetAchievementName" ); return ""; }
	virtual SteamAPICall_t RequestUserStats( CSteamID steamIDUser ) { SteamTraceMethod( "ISteamUserStats", "RequestUserStats" ); return 0; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, int32 *pData ) { SteamTraceMethod( "ISteamUserStats", "GetUserStat" ); return false; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, float *pData ) { SteamTraceMethod( "ISteamUserStats", "GetUserStat" ); return false; }
	virtual bool GetUserAchievement( CSteamID steamIDUser, const char *pchName, bool *pbAchieved ) { SteamTraceMethod( "ISteamUserStats", "GetUserAchievement" ); return false; }
	virtual bool GetUserAchievementAndUnlockTime( CSteamID steamIDUser, const char *pchName, bool *pbAchieved, uint32 *punUnlockTime ) { SteamTraceMethod( "ISteamUserStats", "GetUserAchievementAndUnlockTime" ); return false; }
	virtual bool ResetAllStats( bool bAchievementsToo ) { SteamTraceMethod( "ISteamUserStats", "ResetAllStats" ); return false; }
	virtual SteamAPICall_t FindOrCreateLeaderboard( const char *pchLeaderboardName, ELeaderboardSortMethod eLeaderboardSortMethod, ELeaderboardDisplayType eLeaderboardDisplayType ) { SteamTraceMethod( "ISteamUserStats", "FindOrCreateLeaderboard" ); return 0; }
	virtual SteamAPICall_t FindLeaderboard( const char *pchLeaderboardName ) { SteamTraceMethod( "ISteamUserStats", "FindLeaderboard" ); return 0; }
	virtual const char * GetLeaderboardName( SteamLeaderboard_t hSteamLeaderboard ) { SteamTraceMethod( "ISteamUserStats", "GetLeaderboardName" ); return ""; }
	virtual int GetLeaderboardEntryCount( SteamLeaderboard_t hSteamLeaderboard ) { SteamTraceMethod( "ISteamUserStats", "GetLeaderboardEntryCount" ); return 0; }
	virtual ELeaderboardSortMethod GetLeaderboardSortMethod( SteamLeaderboard_t hSteamLeaderboard ) { SteamTraceMethod( "ISteamUserStats", "GetLeaderboardSortMethod" ); return (ELeaderboardSortMethod)0; }
	virtual ELeaderboardDisplayType GetLeaderboardDisplayType( SteamLeaderboard_t hSteamLeaderboard ) { SteamTraceMethod( "ISteamUserStats", "GetLeaderboardDisplayType" ); return (ELeaderboardDisplayType)0; }
	virtual SteamAPICall_t DownloadLeaderboardEntries( SteamLeaderboard_t hSteamLeaderboard, ELeaderboardDataRequest eLeaderboardDataRequest, int nRangeStart, int nRangeEnd ) { SteamTraceMethod( "ISteamUserStats", "DownloadLeaderboardEntries" ); return 0; }
	virtual SteamAPICall_t DownloadLeaderboardEntriesForUsers( SteamLeaderboard_t hSteamLeaderboard, CSteamID *prgUsers, int cUsers ) { SteamTraceMethod( "ISteamUserStats", "DownloadLeaderboardEntriesForUsers" ); return 0; }
	virtual bool GetDownloadedLeaderboardEntry( SteamLeaderboardEntries_t hSteamLeaderboardEntries, int index, LeaderboardEntry_t *pLeaderboardEntry, int32 *pDetails, int cDetailsMax ) { SteamTraceMethod( "ISteamUserStats", "GetDownloadedLeaderboardEntry" ); return false; }
	virtual SteamAPICall_t UploadLeaderboardScore( SteamLeaderboard_t hSteamLeaderboard, ELeaderboardUploadScoreMethod eLeaderboardUploadScoreMethod, int32 nScore, const int32 *pScoreDetails, int cScoreDetailsCount ) { SteamTraceMethod( "ISteamUserStats", "UploadLeaderboardScore" ); return 0; }
	virtual SteamAPICall_t AttachLeaderboardUGC( SteamLeaderboard_t hSteamLeaderboard, UGCHandle_t hUGC ) { SteamTraceMethod( "ISteamUserStats", "AttachLeaderboardUGC" ); return 0; }
	virtual SteamAPICall_t GetNumberOfCurrentPlayers(  ) { SteamTraceMethod( "ISteamUserStats", "GetNumberOfCurrentPlayers" ); return 0; }
	virtual SteamAPICall_t RequestGlobalAchievementPercentages(  ) { SteamTraceMethod( "ISteamUserStats", "RequestGlobalAchievementPercentages" ); return 0; }
	virtual int GetMostAchievedAchievementInfo( char *pchName, uint32 unNameBufLen, float *pflPercent, bool *pbAchieved ) { SteamTraceMethod( "ISteamUserStats", "GetMostAchievedAchievementInfo" ); return 0; }
	virtual int GetNextMostAchievedAchievementInfo( int iIteratorPrevious, char *pchName, uint32 unNameBufLen, float *pflPercent, bool *pbAchieved ) { SteamTraceMethod( "ISteamUserStats", "GetNextMostAchievedAchievementInfo" ); return 0; }
	virtual bool GetAchievementAchievedPercent( const char *pchName, float *pflPercent ) { SteamTraceMethod( "ISteamUserStats", "GetAchievementAchievedPercent" ); return false; }
	virtual SteamAPICall_t RequestGlobalStats( int nHistoryDays ) { SteamTraceMethod( "ISteamUserStats", "RequestGlobalStats" ); return 0; }
	virtual bool GetGlobalStat( const char *pchStatName, int64 *pData ) { SteamTraceMethod( "ISteamUserStats", "GetGlobalStat" ); return false; }
	virtual bool GetGlobalStat( const char *pchStatName, double *pData ) { SteamTraceMethod( "ISteamUserStats", "GetGlobalStat" ); return false; }
	virtual int32 GetGlobalStatHistory( const char *pchStatName, int64 *pData, uint32 cubData ) { SteamTraceMethod( "ISteamUserStats", "GetGlobalStatHistory" ); return 0; }
	virtual int32 GetGlobalStatHistory( const char *pchStatName, double *pData, uint32 cubData ) { SteamTraceMethod( "ISteamUserStats", "GetGlobalStatHistory" ); return 0; }
};
class CSteamNetworkingOffline : public ISteamNetworking
{
public:
	virtual bool SendP2PPacket( CSteamID steamIDRemote, const void *pubData, uint32 cubData, EP2PSend eP2PSendType, int nChannel ) { SteamTraceMethod( "ISteamNetworking", "SendP2PPacket" ); return L4D2Net::Transport::Get().SendP2P( steamIDRemote, pubData, cubData, nChannel ); }
	virtual bool IsP2PPacketAvailable( uint32 *pcubMsgSize, int nChannel ) { SteamTraceMethod( "ISteamNetworking", "IsP2PPacketAvailable" ); return L4D2Net::Transport::Get().IsP2PAvailable( pcubMsgSize, nChannel ); }
	virtual bool ReadP2PPacket( void *pubDest, uint32 cubDest, uint32 *pcubMsgSize, CSteamID *psteamIDRemote, int nChannel ) { SteamTraceMethod( "ISteamNetworking", "ReadP2PPacket" ); return L4D2Net::Transport::Get().ReadP2P( pubDest, cubDest, pcubMsgSize, psteamIDRemote, nChannel ); }
	virtual bool AcceptP2PSessionWithUser( CSteamID steamIDRemote ) { SteamTraceMethod( "ISteamNetworking", "AcceptP2PSessionWithUser" ); return true; }
	virtual bool CloseP2PSessionWithUser( CSteamID steamIDRemote ) { SteamTraceMethod( "ISteamNetworking", "CloseP2PSessionWithUser" ); return true; }
	virtual bool CloseP2PChannelWithUser( CSteamID steamIDRemote, int nChannel ) { SteamTraceMethod( "ISteamNetworking", "CloseP2PChannelWithUser" ); return true; }
	virtual bool GetP2PSessionState( CSteamID steamIDRemote, P2PSessionState_t *pConnectionState ) { SteamTraceMethod( "ISteamNetworking", "GetP2PSessionState" ); return L4D2Net::Transport::Get().GetP2PSessionState( steamIDRemote, pConnectionState ); }
	virtual bool AllowP2PPacketRelay( bool bAllow ) { SteamTraceMethod( "ISteamNetworking", "AllowP2PPacketRelay" ); return false; }
	virtual SNetListenSocket_t CreateListenSocket( int nVirtualP2PPort, uint32 nIP, uint16 nPort, bool bAllowUseOfPacketRelay ) { SteamTraceMethod( "ISteamNetworking", "CreateListenSocket" ); return L4D2Net::Transport::Get().CreateListen( nVirtualP2PPort, nIP, nPort, bAllowUseOfPacketRelay ); }
	virtual SNetSocket_t CreateP2PConnectionSocket( CSteamID steamIDTarget, int nVirtualPort, int nTimeoutSec, bool bAllowUseOfPacketRelay ) { SteamTraceMethod( "ISteamNetworking", "CreateP2PConnectionSocket" ); return L4D2Net::Transport::Get().CreateP2PConn( steamIDTarget, nVirtualPort, nTimeoutSec, bAllowUseOfPacketRelay ); }
	virtual SNetSocket_t CreateConnectionSocket( uint32 nIP, uint16 nPort, int nTimeoutSec ) { SteamTraceMethod( "ISteamNetworking", "CreateConnectionSocket" ); return 0; }
	virtual bool DestroySocket( SNetSocket_t hSocket, bool bNotifyRemoteEnd ) { SteamTraceMethod( "ISteamNetworking", "DestroySocket" ); return L4D2Net::Transport::Get().DestroySock( hSocket, bNotifyRemoteEnd ); }
	virtual bool DestroyListenSocket( SNetListenSocket_t hSocket, bool bNotifyRemoteEnd ) { SteamTraceMethod( "ISteamNetworking", "DestroyListenSocket" ); return L4D2Net::Transport::Get().DestroyListen( hSocket, bNotifyRemoteEnd ); }
	virtual bool SendDataOnSocket( SNetSocket_t hSocket, void *pubData, uint32 cubData, bool bReliable ) { SteamTraceMethod( "ISteamNetworking", "SendDataOnSocket" ); return L4D2Net::Transport::Get().SendData( hSocket, pubData, cubData ); }
	virtual bool IsDataAvailableOnSocket( SNetSocket_t hSocket, uint32 *pcubMsgSize ) { SteamTraceMethod( "ISteamNetworking", "IsDataAvailableOnSocket" ); return L4D2Net::Transport::Get().IsDataAvailOnSock( hSocket, pcubMsgSize ); }
	virtual bool RetrieveDataFromSocket( SNetSocket_t hSocket, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize ) { SteamTraceMethod( "ISteamNetworking", "RetrieveDataFromSocket" ); return L4D2Net::Transport::Get().RetrieveFromSock( hSocket, pubDest, cubDest, pcubMsgSize ); }
	virtual bool IsDataAvailable( SNetListenSocket_t hListenSocket, uint32 *pcubMsgSize, SNetSocket_t *phSocket ) { SteamTraceMethod( "ISteamNetworking", "IsDataAvailable" ); return L4D2Net::Transport::Get().IsDataAvailListen( hListenSocket, pcubMsgSize, phSocket ); }
	virtual bool RetrieveData( SNetListenSocket_t hListenSocket, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize, SNetSocket_t *phSocket ) { SteamTraceMethod( "ISteamNetworking", "RetrieveData" ); return L4D2Net::Transport::Get().RetrieveFromListen( hListenSocket, pubDest, cubDest, pcubMsgSize, phSocket ); }
	virtual bool GetSocketInfo( SNetSocket_t hSocket, CSteamID *pSteamIDRemote, int *peSocketStatus, uint32 *punIPRemote, uint16 *punPortRemote ) { SteamTraceMethod( "ISteamNetworking", "GetSocketInfo" ); return L4D2Net::Transport::Get().GetSockInfo( hSocket, pSteamIDRemote, peSocketStatus, punIPRemote, punPortRemote ); }
	virtual bool GetListenSocketInfo( SNetListenSocket_t hListenSocket, uint32 *pnIP, uint16 *pnPort ) { SteamTraceMethod( "ISteamNetworking", "GetListenSocketInfo" ); return L4D2Net::Transport::Get().GetListenInfo( hListenSocket, pnIP, pnPort ); }
	virtual ESNetSocketConnectionType GetSocketConnectionType( SNetSocket_t hSocket ) { SteamTraceMethod( "ISteamNetworking", "GetSocketConnectionType" ); return L4D2Net::Transport::Get().GetConnType( hSocket ); }
	virtual int GetMaxPacketSize( SNetSocket_t hSocket ) { SteamTraceMethod( "ISteamNetworking", "GetMaxPacketSize" ); return L4D2Net::k_MaxPacket; }
};
class CSteamRemoteStorageOffline : public ISteamRemoteStorage
{
public:
	virtual bool FileWrite( const char *pchFile, const void *pvData, int32 cubData ) { SteamTraceMethod( "ISteamRemoteStorage", "FileWrite" ); return false; }
	virtual int32 FileRead( const char *pchFile, void *pvData, int32 cubDataToRead ) { SteamTraceMethod( "ISteamRemoteStorage", "FileRead" ); return 0; }
	virtual bool FileForget( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FileForget" ); return false; }
	virtual bool FileDelete( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FileDelete" ); return false; }
	virtual SteamAPICall_t FileShare( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FileShare" ); return 0; }
	virtual bool SetSyncPlatforms( const char *pchFile, ERemoteStoragePlatform eRemoteStoragePlatform ) { SteamTraceMethod( "ISteamRemoteStorage", "SetSyncPlatforms" ); return false; }
	virtual UGCFileWriteStreamHandle_t FileWriteStreamOpen( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FileWriteStreamOpen" ); return 0; }
	virtual bool FileWriteStreamWriteChunk( UGCFileWriteStreamHandle_t writeHandle, const void *pvData, int32 cubData ) { SteamTraceMethod( "ISteamRemoteStorage", "FileWriteStreamWriteChunk" ); return false; }
	virtual bool FileWriteStreamClose( UGCFileWriteStreamHandle_t writeHandle ) { SteamTraceMethod( "ISteamRemoteStorage", "FileWriteStreamClose" ); return false; }
	virtual bool FileWriteStreamCancel( UGCFileWriteStreamHandle_t writeHandle ) { SteamTraceMethod( "ISteamRemoteStorage", "FileWriteStreamCancel" ); return false; }
	virtual bool FileExists( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FileExists" ); return false; }
	virtual bool FilePersisted( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FilePersisted" ); return false; }
	virtual int32 GetFileSize( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "GetFileSize" ); return 0; }
	virtual int64 GetFileTimestamp( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "GetFileTimestamp" ); return 0; }
	virtual ERemoteStoragePlatform GetSyncPlatforms( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "GetSyncPlatforms" ); return (ERemoteStoragePlatform)0; }
	virtual int32 GetFileCount(  ) { SteamTraceMethod( "ISteamRemoteStorage", "GetFileCount" ); return 0; }
	virtual const char * GetFileNameAndSize( int iFile, int32 *pnFileSizeInBytes ) { SteamTraceMethod( "ISteamRemoteStorage", "GetFileNameAndSize" ); if ( pnFileSizeInBytes ) *pnFileSizeInBytes = 0; return ""; }
	virtual bool GetQuota( int32 *pnTotalBytes, int32 *puAvailableBytes ) { SteamTraceMethod( "ISteamRemoteStorage", "GetQuota" ); if ( pnTotalBytes ) *pnTotalBytes = 100 * 1024 * 1024; if ( puAvailableBytes ) *puAvailableBytes = 100 * 1024 * 1024; return true; }
	virtual bool IsCloudEnabledForAccount(  ) { SteamTraceMethod( "ISteamRemoteStorage", "IsCloudEnabledForAccount" ); return false; }
	virtual bool IsCloudEnabledForApp(  ) { SteamTraceMethod( "ISteamRemoteStorage", "IsCloudEnabledForApp" ); return false; }
	virtual void SetCloudEnabledForApp( bool bEnabled ) { SteamTraceMethod( "ISteamRemoteStorage", "SetCloudEnabledForApp" );  }
	virtual SteamAPICall_t UGCDownload( UGCHandle_t hContent, uint32 unPriority ) { SteamTraceMethod( "ISteamRemoteStorage", "UGCDownload" ); return 0; }
	virtual bool GetUGCDownloadProgress( UGCHandle_t hContent, int32 *pnBytesDownloaded, int32 *pnBytesExpected ) { SteamTraceMethod( "ISteamRemoteStorage", "GetUGCDownloadProgress" ); return false; }
	virtual bool GetUGCDetails( UGCHandle_t hContent, AppId_t *pnAppID, char **ppchName, int32 *pnFileSizeInBytes, CSteamID *pSteamIDOwner ) { SteamTraceMethod( "ISteamRemoteStorage", "GetUGCDetails" ); return false; }
	virtual int32 UGCRead( UGCHandle_t hContent, void *pvData, int32 cubDataToRead, uint32 cOffset ) { SteamTraceMethod( "ISteamRemoteStorage", "UGCRead" ); return 0; }
	virtual int32 GetCachedUGCCount(  ) { SteamTraceMethod( "ISteamRemoteStorage", "GetCachedUGCCount" ); return 0; }
	virtual UGCHandle_t GetCachedUGCHandle( int32 iCachedContent ) { SteamTraceMethod( "ISteamRemoteStorage", "GetCachedUGCHandle" ); return 0; }
	virtual void GetFileListFromServer(  ) { SteamTraceMethod( "ISteamRemoteStorage", "GetFileListFromServer" );  }
	virtual bool FileFetch( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FileFetch" ); return false; }
	virtual bool FilePersist( const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "FilePersist" ); return false; }
	virtual bool SynchronizeToClient(  ) { SteamTraceMethod( "ISteamRemoteStorage", "SynchronizeToClient" ); return false; }
	virtual bool SynchronizeToServer(  ) { SteamTraceMethod( "ISteamRemoteStorage", "SynchronizeToServer" ); return false; }
	virtual bool ResetFileRequestState(  ) { SteamTraceMethod( "ISteamRemoteStorage", "ResetFileRequestState" ); return false; }
	virtual SteamAPICall_t PublishWorkshopFile( const char *pchFile, const char *pchPreviewFile, AppId_t nConsumerAppId, const char *pchTitle, const char *pchDescription, ERemoteStoragePublishedFileVisibility eVisibility, SteamParamStringArray_t *pTags, EWorkshopFileType eWorkshopFileType ) { SteamTraceMethod( "ISteamRemoteStorage", "PublishWorkshopFile" ); return 0; }
	virtual PublishedFileUpdateHandle_t CreatePublishedFileUpdateRequest( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "CreatePublishedFileUpdateRequest" ); return 0; }
	virtual bool UpdatePublishedFileFile( PublishedFileUpdateHandle_t updateHandle, const char *pchFile ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFileFile" ); return false; }
	virtual bool UpdatePublishedFilePreviewFile( PublishedFileUpdateHandle_t updateHandle, const char *pchPreviewFile ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFilePreviewFile" ); return false; }
	virtual bool UpdatePublishedFileTitle( PublishedFileUpdateHandle_t updateHandle, const char *pchTitle ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFileTitle" ); return false; }
	virtual bool UpdatePublishedFileDescription( PublishedFileUpdateHandle_t updateHandle, const char *pchDescription ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFileDescription" ); return false; }
	virtual bool UpdatePublishedFileVisibility( PublishedFileUpdateHandle_t updateHandle, ERemoteStoragePublishedFileVisibility eVisibility ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFileVisibility" ); return false; }
	virtual bool UpdatePublishedFileTags( PublishedFileUpdateHandle_t updateHandle, SteamParamStringArray_t *pTags ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFileTags" ); return false; }
	virtual SteamAPICall_t CommitPublishedFileUpdate( PublishedFileUpdateHandle_t updateHandle ) { SteamTraceMethod( "ISteamRemoteStorage", "CommitPublishedFileUpdate" ); return 0; }
	virtual SteamAPICall_t GetPublishedFileDetails( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "GetPublishedFileDetails" ); return 0; }
	virtual SteamAPICall_t DeletePublishedFile( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "DeletePublishedFile" ); return 0; }
	virtual SteamAPICall_t EnumerateUserPublishedFiles( uint32 unStartIndex ) { SteamTraceMethod( "ISteamRemoteStorage", "EnumerateUserPublishedFiles" ); return 0; }
	virtual SteamAPICall_t SubscribePublishedFile( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "SubscribePublishedFile" ); return 0; }
	virtual SteamAPICall_t EnumerateUserSubscribedFiles( uint32 unStartIndex ) { SteamTraceMethod( "ISteamRemoteStorage", "EnumerateUserSubscribedFiles" ); return 0; }
	virtual SteamAPICall_t UnsubscribePublishedFile( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "UnsubscribePublishedFile" ); return 0; }
	virtual bool UpdatePublishedFileSetChangeDescription( PublishedFileUpdateHandle_t updateHandle, const char *pchChangeDescription ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdatePublishedFileSetChangeDescription" ); return false; }
	virtual SteamAPICall_t GetPublishedItemVoteDetails( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "GetPublishedItemVoteDetails" ); return 0; }
	virtual SteamAPICall_t UpdateUserPublishedItemVote( PublishedFileId_t unPublishedFileId, bool bVoteUp ) { SteamTraceMethod( "ISteamRemoteStorage", "UpdateUserPublishedItemVote" ); return 0; }
	virtual SteamAPICall_t GetUserPublishedItemVoteDetails( PublishedFileId_t unPublishedFileId ) { SteamTraceMethod( "ISteamRemoteStorage", "GetUserPublishedItemVoteDetails" ); return 0; }
	virtual SteamAPICall_t EnumerateUserSharedWorkshopFiles( CSteamID steamId, uint32 unStartIndex, SteamParamStringArray_t *pRequiredTags, SteamParamStringArray_t *pExcludedTags ) { SteamTraceMethod( "ISteamRemoteStorage", "EnumerateUserSharedWorkshopFiles" ); return 0; }
	virtual SteamAPICall_t PublishVideo( EWorkshopVideoProvider eVideoProvider, const char *pchVideoAccount, const char *pchVideoIdentifier, const char *pchPreviewFile, AppId_t nConsumerAppId, const char *pchTitle, const char *pchDescription, ERemoteStoragePublishedFileVisibility eVisibility, SteamParamStringArray_t *pTags ) { SteamTraceMethod( "ISteamRemoteStorage", "PublishVideo" ); return 0; }
	virtual SteamAPICall_t SetUserPublishedFileAction( PublishedFileId_t unPublishedFileId, EWorkshopFileAction eAction ) { SteamTraceMethod( "ISteamRemoteStorage", "SetUserPublishedFileAction" ); return 0; }
	virtual SteamAPICall_t EnumeratePublishedFilesByUserAction( EWorkshopFileAction eAction, uint32 unStartIndex ) { SteamTraceMethod( "ISteamRemoteStorage", "EnumeratePublishedFilesByUserAction" ); return 0; }
	virtual SteamAPICall_t EnumeratePublishedWorkshopFiles( EWorkshopEnumerationType eEnumerationType, uint32 unStartIndex, uint32 unCount, uint32 unDays, SteamParamStringArray_t *pTags, SteamParamStringArray_t *pUserTags ) { SteamTraceMethod( "ISteamRemoteStorage", "EnumeratePublishedWorkshopFiles" ); return 0; }
	virtual SteamAPICall_t UGCDownloadToLocation( UGCHandle_t hContent, const char *pchLocation, uint32 unPriority ) { SteamTraceMethod( "ISteamRemoteStorage", "UGCDownloadToLocation" ); return 0; }
};
class CSteamGameCoordinatorOffline : public ISteamGameCoordinator
{
public:
	virtual EGCResults SendMessage( uint32 unMsgType, const void *pubData, uint32 cubData ) { SteamTraceMethod( "ISteamGameCoordinator", "SendMessage" ); return (EGCResults)0; }
	virtual bool IsMessageAvailable( uint32 *pcubMsgSize ) { SteamTraceMethod( "ISteamGameCoordinator", "IsMessageAvailable" ); return false; }
	virtual EGCResults RetrieveMessage( uint32 *punMsgType, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize ) { SteamTraceMethod( "ISteamGameCoordinator", "RetrieveMessage" ); return (EGCResults)0; }
};
class CSteamHTTPOffline : public ISteamHTTP
{
public:
	virtual HTTPRequestHandle CreateHTTPRequest( EHTTPMethod eHTTPRequestMethod, const char *pchAbsoluteURL ) { SteamTraceMethod( "ISteamHTTP", "CreateHTTPRequest" ); return 0; }
	virtual bool SetHTTPRequestContextValue( HTTPRequestHandle hRequest, uint64 ulContextValue ) { SteamTraceMethod( "ISteamHTTP", "SetHTTPRequestContextValue" ); return false; }
	virtual bool SetHTTPRequestNetworkActivityTimeout( HTTPRequestHandle hRequest, uint32 unTimeoutSeconds ) { SteamTraceMethod( "ISteamHTTP", "SetHTTPRequestNetworkActivityTimeout" ); return false; }
	virtual bool SetHTTPRequestHeaderValue( HTTPRequestHandle hRequest, const char *pchHeaderName, const char *pchHeaderValue ) { SteamTraceMethod( "ISteamHTTP", "SetHTTPRequestHeaderValue" ); return false; }
	virtual bool SetHTTPRequestGetOrPostParameter( HTTPRequestHandle hRequest, const char *pchParamName, const char *pchParamValue ) { SteamTraceMethod( "ISteamHTTP", "SetHTTPRequestGetOrPostParameter" ); return false; }
	virtual bool SendHTTPRequest( HTTPRequestHandle hRequest, SteamAPICall_t *pCallHandle ) { SteamTraceMethod( "ISteamHTTP", "SendHTTPRequest" ); return false; }
	virtual bool SendHTTPRequestAndStreamResponse( HTTPRequestHandle hRequest, SteamAPICall_t *pCallHandle ) { SteamTraceMethod( "ISteamHTTP", "SendHTTPRequestAndStreamResponse" ); return false; }
	virtual bool DeferHTTPRequest( HTTPRequestHandle hRequest ) { SteamTraceMethod( "ISteamHTTP", "DeferHTTPRequest" ); return false; }
	virtual bool PrioritizeHTTPRequest( HTTPRequestHandle hRequest ) { SteamTraceMethod( "ISteamHTTP", "PrioritizeHTTPRequest" ); return false; }
	virtual bool GetHTTPResponseHeaderSize( HTTPRequestHandle hRequest, const char *pchHeaderName, uint32 *unResponseHeaderSize ) { SteamTraceMethod( "ISteamHTTP", "GetHTTPResponseHeaderSize" ); return false; }
	virtual bool GetHTTPResponseHeaderValue( HTTPRequestHandle hRequest, const char *pchHeaderName, uint8 *pHeaderValueBuffer, uint32 unBufferSize ) { SteamTraceMethod( "ISteamHTTP", "GetHTTPResponseHeaderValue" ); return false; }
	virtual bool GetHTTPResponseBodySize( HTTPRequestHandle hRequest, uint32 *unBodySize ) { SteamTraceMethod( "ISteamHTTP", "GetHTTPResponseBodySize" ); return false; }
	virtual bool GetHTTPResponseBodyData( HTTPRequestHandle hRequest, uint8 *pBodyDataBuffer, uint32 unBufferSize ) { SteamTraceMethod( "ISteamHTTP", "GetHTTPResponseBodyData" ); return false; }
	virtual bool GetHTTPStreamingResponseBodyData( HTTPRequestHandle hRequest, uint32 cOffset, uint8 *pBodyDataBuffer, uint32 unBufferSize ) { SteamTraceMethod( "ISteamHTTP", "GetHTTPStreamingResponseBodyData" ); return false; }
	virtual bool ReleaseHTTPRequest( HTTPRequestHandle hRequest ) { SteamTraceMethod( "ISteamHTTP", "ReleaseHTTPRequest" ); return false; }
	virtual bool GetHTTPDownloadProgressPct( HTTPRequestHandle hRequest, float *pflPercentOut ) { SteamTraceMethod( "ISteamHTTP", "GetHTTPDownloadProgressPct" ); return false; }
	virtual bool SetHTTPRequestRawPostBody( HTTPRequestHandle hRequest, const char *pchContentType, uint8 *pubBody, uint32 unBodyLen ) { SteamTraceMethod( "ISteamHTTP", "SetHTTPRequestRawPostBody" ); return false; }
};
class CSteamScreenshotsOffline : public ISteamScreenshots
{
public:
	virtual ScreenshotHandle WriteScreenshot( void *pubRGB, uint32 cubRGB, int nWidth, int nHeight ) { SteamTraceMethod( "ISteamScreenshots", "WriteScreenshot" ); return 0; }
	virtual ScreenshotHandle AddScreenshotToLibrary( const char *pchFilename, const char *pchThumbnailFilename, int nWidth, int nHeight ) { SteamTraceMethod( "ISteamScreenshots", "AddScreenshotToLibrary" ); return 0; }
	virtual void TriggerScreenshot(  ) { SteamTraceMethod( "ISteamScreenshots", "TriggerScreenshot" );  }
	virtual void HookScreenshots( bool bHook ) { SteamTraceMethod( "ISteamScreenshots", "HookScreenshots" );  }
	virtual bool SetLocation( ScreenshotHandle hScreenshot, const char *pchLocation ) { SteamTraceMethod( "ISteamScreenshots", "SetLocation" ); return false; }
	virtual bool TagUser( ScreenshotHandle hScreenshot, CSteamID steamID ) { SteamTraceMethod( "ISteamScreenshots", "TagUser" ); return false; }
	virtual bool TagPublishedFile( ScreenshotHandle hScreenshot, PublishedFileId_t unPublishedFileID ) { SteamTraceMethod( "ISteamScreenshots", "TagPublishedFile" ); return false; }
};
class CSteamGameServerOffline : public ISteamGameServer
{
public:
	virtual bool InitGameServer( uint32 unIP, uint16 usGamePort, uint16 usQueryPort, uint32 unFlags, AppId_t nGameAppId, const char *pchVersionString ) { SteamTraceMethod( "ISteamGameServer", "InitGameServer" ); return true; }
	virtual void SetProduct( const char *pszProduct ) { SteamTraceMethod( "ISteamGameServer", "SetProduct" );  }
	virtual void SetGameDescription( const char *pszGameDescription ) { SteamTraceMethod( "ISteamGameServer", "SetGameDescription" );  }
	virtual void SetModDir( const char *pszModDir ) { SteamTraceMethod( "ISteamGameServer", "SetModDir" );  }
	virtual void SetDedicatedServer( bool bDedicated ) { SteamTraceMethod( "ISteamGameServer", "SetDedicatedServer" );  }
	virtual void LogOn( const char *pszAccountName, const char *pszPassword ) { SteamTraceMethod( "ISteamGameServer", "LogOn" ); HandleGameServerLogOn(); return; }
	virtual void LogOnAnonymous(  ) { SteamTraceMethod( "ISteamGameServer", "LogOnAnonymous" ); HandleGameServerLogOn(); return; }
	virtual void LogOff(  ) { SteamTraceMethod( "ISteamGameServer", "LogOff" ); g_GameServerLoggedOn = false; return; }
	virtual bool BLoggedOn(  ) { SteamTraceMethod( "ISteamGameServer", "BLoggedOn" ); return g_GameServerLoggedOn; }
	virtual bool BSecure(  ) { SteamTraceMethod( "ISteamGameServer", "BSecure" ); return false; }
	virtual CSteamID GetSteamID(  ) { SteamTraceMethod( "ISteamGameServer", "GetSteamID" ); return CSteamID( (uint64)0x0140000100000001ULL ); }
	virtual bool WasRestartRequested(  ) { SteamTraceMethod( "ISteamGameServer", "WasRestartRequested" ); return false; }
	virtual void SetMaxPlayerCount( int cPlayersMax ) { SteamTraceMethod( "ISteamGameServer", "SetMaxPlayerCount" );  }
	virtual void SetBotPlayerCount( int cBotplayers ) { SteamTraceMethod( "ISteamGameServer", "SetBotPlayerCount" );  }
	virtual void SetServerName( const char *pszServerName ) { SteamTraceMethod( "ISteamGameServer", "SetServerName" );  }
	virtual void SetMapName( const char *pszMapName ) { SteamTraceMethod( "ISteamGameServer", "SetMapName" );  }
	virtual void SetPasswordProtected( bool bPasswordProtected ) { SteamTraceMethod( "ISteamGameServer", "SetPasswordProtected" );  }
	virtual void SetSpectatorPort( uint16 unSpectatorPort ) { SteamTraceMethod( "ISteamGameServer", "SetSpectatorPort" );  }
	virtual void SetSpectatorServerName( const char *pszSpectatorServerName ) { SteamTraceMethod( "ISteamGameServer", "SetSpectatorServerName" );  }
	virtual void ClearAllKeyValues(  ) { SteamTraceMethod( "ISteamGameServer", "ClearAllKeyValues" );  }
	virtual void SetKeyValue( const char *pKey, const char *pValue ) { SteamTraceMethod( "ISteamGameServer", "SetKeyValue" );  }
	virtual void SetGameTags( const char *pchGameTags ) { SteamTraceMethod( "ISteamGameServer", "SetGameTags" );  }
	virtual void SetGameData( const char *pchGameData ) { SteamTraceMethod( "ISteamGameServer", "SetGameData" );  }
	virtual void SetRegion( const char *pszRegion ) { SteamTraceMethod( "ISteamGameServer", "SetRegion" );  }
	virtual bool SendUserConnectAndAuthenticate( uint32 unIPClient, const void *pvAuthBlob, uint32 cubAuthBlobSize, CSteamID *pSteamIDUser ) { SteamTraceMethod( "ISteamGameServer", "SendUserConnectAndAuthenticate" ); return HandleGSUserConnectAndAuth( unIPClient, pvAuthBlob, cubAuthBlobSize, pSteamIDUser ); }
	virtual CSteamID CreateUnauthenticatedUserConnection(  ) { SteamTraceMethod( "ISteamGameServer", "CreateUnauthenticatedUserConnection" ); return CSteamID( (uint64)(0x0110000100010000ULL + (++g_BotSeq)) ); }
	virtual void SendUserDisconnect( CSteamID steamIDUser ) { SteamTraceMethod( "ISteamGameServer", "SendUserDisconnect" );  }
	virtual bool BUpdateUserData( CSteamID steamIDUser, const char *pchPlayerName, uint32 uScore ) { SteamTraceMethod( "ISteamGameServer", "BUpdateUserData" ); return true; }
	virtual HAuthTicket GetAuthSessionTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket ) { SteamTraceMethod( "ISteamGameServer", "GetAuthSessionTicket" ); return IssueOfflineAuthTicket( pTicket, cbMaxTicket, pcbTicket, true ); }
	virtual EBeginAuthSessionResult BeginAuthSession( const void *pAuthTicket, int cbAuthTicket, CSteamID steamID ) { SteamTraceMethod( "ISteamGameServer", "BeginAuthSession" ); return HandleBeginAuthSession( pAuthTicket, cbAuthTicket, steamID, true ); }
	virtual void EndAuthSession( CSteamID steamID ) { SteamTraceMethod( "ISteamGameServer", "EndAuthSession" );  }
	virtual void CancelAuthTicket( HAuthTicket hAuthTicket ) { SteamTraceMethod( "ISteamGameServer", "CancelAuthTicket" );  }
	virtual EUserHasLicenseForAppResult UserHasLicenseForApp( CSteamID steamID, AppId_t appID ) { SteamTraceMethod( "ISteamGameServer", "UserHasLicenseForApp" ); return k_EUserHasLicenseResultHasLicense; }
	virtual bool RequestUserGroupStatus( CSteamID steamIDUser, CSteamID steamIDGroup ) { SteamTraceMethod( "ISteamGameServer", "RequestUserGroupStatus" ); return false; }
	virtual void GetGameplayStats(  ) { SteamTraceMethod( "ISteamGameServer", "GetGameplayStats" ); return; }
	virtual SteamAPICall_t GetServerReputation(  ) { SteamTraceMethod( "ISteamGameServer", "GetServerReputation" ); return 0; }
	virtual uint32 GetPublicIP(  ) { SteamTraceMethod( "ISteamGameServer", "GetPublicIP" ); return 0x7F000001u; }
	virtual bool HandleIncomingPacket( const void *pData, int cbData, uint32 srcIP, uint16 srcPort ) { SteamTraceMethod( "ISteamGameServer", "HandleIncomingPacket" ); return false; }
	virtual int GetNextOutgoingPacket( void *pOut, int cbMaxOut, uint32 *pNetAdr, uint16 *pPort ) { SteamTraceMethod( "ISteamGameServer", "GetNextOutgoingPacket" ); return 0; }
	virtual void EnableHeartbeats( bool bActive ) { SteamTraceMethod( "ISteamGameServer", "EnableHeartbeats" );  }
	virtual void SetHeartbeatInterval( int iHeartbeatInterval ) { SteamTraceMethod( "ISteamGameServer", "SetHeartbeatInterval" );  }
	virtual void ForceHeartbeat(  ) { SteamTraceMethod( "ISteamGameServer", "ForceHeartbeat" );  }
	virtual SteamAPICall_t AssociateWithClan( CSteamID steamIDClan ) { SteamTraceMethod( "ISteamGameServer", "AssociateWithClan" ); return 0; }
	virtual SteamAPICall_t ComputeNewPlayerCompatibility( CSteamID steamIDNewPlayer ) { SteamTraceMethod( "ISteamGameServer", "ComputeNewPlayerCompatibility" ); return 0; }
};
class CSteamGameServerStatsOffline : public ISteamGameServerStats
{
public:
	virtual SteamAPICall_t RequestUserStats( CSteamID steamIDUser ) { SteamTraceMethod( "ISteamGameServerStats", "RequestUserStats" ); return 0; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, int32 *pData ) { SteamTraceMethod( "ISteamGameServerStats", "GetUserStat" ); return false; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, float *pData ) { SteamTraceMethod( "ISteamGameServerStats", "GetUserStat" ); return false; }
	virtual bool GetUserAchievement( CSteamID steamIDUser, const char *pchName, bool *pbAchieved ) { SteamTraceMethod( "ISteamGameServerStats", "GetUserAchievement" ); return false; }
	virtual bool SetUserStat( CSteamID steamIDUser, const char *pchName, int32 nData ) { SteamTraceMethod( "ISteamGameServerStats", "SetUserStat" ); return false; }
	virtual bool SetUserStat( CSteamID steamIDUser, const char *pchName, float fData ) { SteamTraceMethod( "ISteamGameServerStats", "SetUserStat" ); return false; }
	virtual bool UpdateUserAvgRateStat( CSteamID steamIDUser, const char *pchName, float flCountThisSession, double dSessionLength ) { SteamTraceMethod( "ISteamGameServerStats", "UpdateUserAvgRateStat" ); return false; }
	virtual bool SetUserAchievement( CSteamID steamIDUser, const char *pchName ) { SteamTraceMethod( "ISteamGameServerStats", "SetUserAchievement" ); return false; }
	virtual bool ClearUserAchievement( CSteamID steamIDUser, const char *pchName ) { SteamTraceMethod( "ISteamGameServerStats", "ClearUserAchievement" ); return false; }
	virtual SteamAPICall_t StoreUserStats( CSteamID steamIDUser ) { SteamTraceMethod( "ISteamGameServerStats", "StoreUserStats" ); return 0; }
};
class CSteamUnifiedMessagesOffline : public ISteamUnifiedMessages
{
public:
	virtual ClientUnifiedMessageHandle SendMethod( const char *pchServiceMethod, const void *pRequestBuffer, uint32 unRequestBufferSize, uint64 unContext ) { SteamTraceMethod( "ISteamUnifiedMessages", "SendMethod" ); return 0; }
	virtual bool GetMethodResponseInfo( ClientUnifiedMessageHandle hHandle, uint32 *punResponseSize, EResult *peResult ) { SteamTraceMethod( "ISteamUnifiedMessages", "GetMethodResponseInfo" ); return false; }
	virtual bool GetMethodResponseData( ClientUnifiedMessageHandle hHandle, void *pResponseBuffer, uint32 unResponseBufferSize, bool bAutoRelease ) { SteamTraceMethod( "ISteamUnifiedMessages", "GetMethodResponseData" ); return false; }
	virtual bool ReleaseMethod( ClientUnifiedMessageHandle hHandle ) { SteamTraceMethod( "ISteamUnifiedMessages", "ReleaseMethod" ); return false; }
	virtual bool SendNotification( const char *pchServiceNotification, const void *pNotificationBuffer, uint32 unNotificationBufferSize ) { SteamTraceMethod( "ISteamUnifiedMessages", "SendNotification" ); return false; }
};
class CSteamContentServerOffline : public ISteamContentServer
{
public:
	virtual void LogOn( uint32 uContentServerID ) { SteamTraceMethod( "ISteamContentServer", "LogOn" );  }
	virtual void LogOff(  ) { SteamTraceMethod( "ISteamContentServer", "LogOff" );  }
	virtual bool BLoggedOn(  ) { SteamTraceMethod( "ISteamContentServer", "BLoggedOn" ); return false; }
	virtual bool SendClientContentAuthRequest( CSteamID steamID, uint32 uContentID, uint64 ulSessionToken, bool bTokenPresent ) { SteamTraceMethod( "ISteamContentServer", "SendClientContentAuthRequest" ); return false; }
	virtual bool BCheckTicket( CSteamID steamID, uint32 uContentID, const void *pvTicketData, uint32 cubTicketLength ) { SteamTraceMethod( "ISteamContentServer", "BCheckTicket" ); return false; }
};

class CSteamClientOffline : public ISteamClient
{
public:
	virtual HSteamPipe CreateSteamPipe(  ) { SteamTraceMethod( "ISteamClient", "CreateSteamPipe" ); return 1; }
	virtual bool BReleaseSteamPipe( HSteamPipe hSteamPipe ) { SteamTraceMethod( "ISteamClient", "BReleaseSteamPipe" ); return true; }
	virtual HSteamUser ConnectToGlobalUser( HSteamPipe hSteamPipe ) { SteamTraceMethod( "ISteamClient", "ConnectToGlobalUser" ); return 1; }
	virtual HSteamUser CreateLocalUser( HSteamPipe *phSteamPipe, EAccountType eAccountType ) { SteamTraceMethod( "ISteamClient", "CreateLocalUser" ); if ( phSteamPipe ) *phSteamPipe = 1; return 1; }
	virtual void ReleaseUser( HSteamPipe hSteamPipe, HSteamUser hUser ) { SteamTraceMethod( "ISteamClient", "ReleaseUser" );  }
	virtual ISteamUser * GetISteamUser( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamUser", pchVersion ); return &g_SteamUser; }
	virtual ISteamGameServer * GetISteamGameServer( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamGameServer", pchVersion ); return &g_SteamGameServer; }
	virtual void SetLocalIPBinding( uint32 unIP, uint16 usPort ) { SteamTraceMethod( "ISteamClient", "SetLocalIPBinding" );  }
	virtual ISteamFriends * GetISteamFriends( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamFriends", pchVersion ); return &g_SteamFriends; }
	virtual ISteamUtils * GetISteamUtils( HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamUtils", pchVersion ); return &g_SteamUtils; }
	virtual ISteamMatchmaking * GetISteamMatchmaking( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamMatchmaking", pchVersion ); return &g_SteamMatchmaking; }
	virtual ISteamMatchmakingServers * GetISteamMatchmakingServers( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamMatchmakingServers", pchVersion ); return &g_SteamMatchmakingServers; }
	virtual void * GetISteamGenericInterface( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamGenericInterface", pchVersion ); return LookupGenericInterface( pchVersion ); }
	virtual ISteamUserStats * GetISteamUserStats( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamUserStats", pchVersion ); return &g_SteamUserStats; }
	virtual ISteamGameServerStats * GetISteamGameServerStats( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamGameServerStats", pchVersion ); return &g_SteamGameServerStats; }
	virtual ISteamApps * GetISteamApps( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamApps", pchVersion ); return &g_SteamApps; }
	virtual ISteamNetworking * GetISteamNetworking( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamNetworking", pchVersion ); return &g_SteamNetworking; }
	virtual ISteamRemoteStorage * GetISteamRemoteStorage( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamRemoteStorage", pchVersion ); return &g_SteamRemoteStorage; }
	virtual ISteamScreenshots * GetISteamScreenshots( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamScreenshots", pchVersion ); return &g_SteamScreenshots; }
	virtual void RunFrame(  ) { SteamTraceMethod( "ISteamClient", "RunFrame" );  }
	virtual uint32 GetIPCCallCount(  ) { SteamTraceMethod( "ISteamClient", "GetIPCCallCount" ); return ++g_IPCCallCount; }
	virtual void SetWarningMessageHook( SteamAPIWarningMessageHook_t pFunction ) { SteamTraceMethod( "ISteamClient", "SetWarningMessageHook" );  }
	virtual bool BShutdownIfAllPipesClosed(  ) { SteamTraceMethod( "ISteamClient", "BShutdownIfAllPipesClosed" ); return false; }
	virtual ISteamHTTP * GetISteamHTTP( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamHTTP", pchVersion ); return &g_SteamHTTP; }
	virtual ISteamUnifiedMessages * GetISteamUnifiedMessages( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { SteamTraceInterface( "ISteamClient::GetISteamUnifiedMessages", pchVersion ); return &g_SteamUnifiedMessages; }
};

CSteamClientOffline g_SteamClient;
CSteamUserOffline g_SteamUser;
CSteamFriendsOffline g_SteamFriends;
CSteamUtilsOffline g_SteamUtils;
CSteamAppsOffline g_SteamApps;
CSteamMatchmakingOffline g_SteamMatchmaking;
CSteamMatchmakingServersOffline g_SteamMatchmakingServers;
CSteamUserStatsOffline g_SteamUserStats;
CSteamNetworkingOffline g_SteamNetworking;
CSteamRemoteStorageOffline g_SteamRemoteStorage;
CSteamGameCoordinatorOffline g_SteamGameCoordinator;
CSteamHTTPOffline g_SteamHTTP;
CSteamScreenshotsOffline g_SteamScreenshots;
CSteamGameServerOffline g_SteamGameServer;
CSteamGameServerStatsOffline g_SteamGameServerStats;
CSteamUnifiedMessagesOffline g_SteamUnifiedMessages;
CSteamContentServerOffline g_SteamContentServer;

static void *LookupGenericInterface( const char *pchVersion )
{
	if ( !pchVersion ) return NULL;
	if ( strstr( pchVersion, "SteamGameCoordinator" ) ) return &g_SteamGameCoordinator;
	if ( strstr( pchVersion, "SteamUserStats" ) || strstr( pchVersion, "STEAMUSERSTATS" ) ) return &g_SteamUserStats;
	if ( strstr( pchVersion, "SteamUser" ) ) return &g_SteamUser;
	if ( strstr( pchVersion, "SteamFriends" ) ) return &g_SteamFriends;
	if ( strstr( pchVersion, "SteamUtils" ) ) return &g_SteamUtils;
	if ( strstr( pchVersion, "SteamApps" ) || strstr( pchVersion, "STEAMAPPS" ) ) return &g_SteamApps;
	if ( strstr( pchVersion, "SteamMatchMakingServers" ) ) return &g_SteamMatchmakingServers;
	if ( strstr( pchVersion, "SteamMatchMaking" ) ) return &g_SteamMatchmaking;
	if ( strstr( pchVersion, "SteamNetworking" ) ) return &g_SteamNetworking;
	if ( strstr( pchVersion, "SteamRemoteStorage" ) || strstr( pchVersion, "STEAMREMOTESTORAGE" ) ) return &g_SteamRemoteStorage;
	if ( strstr( pchVersion, "SteamHTTP" ) || strstr( pchVersion, "STEAMHTTP" ) ) return &g_SteamHTTP;
	if ( strstr( pchVersion, "SteamScreenshots" ) || strstr( pchVersion, "STEAMSCREENSHOTS" ) ) return &g_SteamScreenshots;
	if ( strstr( pchVersion, "SteamUnifiedMessages" ) || strstr( pchVersion, "STEAMUNIFIEDMESSAGES" ) ) return &g_SteamUnifiedMessages;
	if ( strstr( pchVersion, "SteamGameServerStats" ) ) return &g_SteamGameServerStats;
	if ( strstr( pchVersion, "SteamGameServer" ) ) return &g_SteamGameServer;
	if ( strstr( pchVersion, "SteamContentServer" ) ) return &g_SteamContentServer;
	if ( strstr( pchVersion, "SteamClient" ) ) return &g_SteamClient;
	return NULL;
}

extern "C" {

ISteamClient *g_pSteamClientGameServer = &g_SteamClient;

bool SteamAPI_Init() { SteamTraceExport( "SteamAPI_Init", NULL ); return true; }
bool SteamAPI_InitSafe() { SteamTraceExport( "SteamAPI_InitSafe", NULL ); return true; }
void SteamAPI_Shutdown() { SteamTraceExport( "SteamAPI_Shutdown", NULL ); SteamTraceFlushSummary(); }
bool SteamAPI_IsSteamRunning() { SteamTraceExport( "SteamAPI_IsSteamRunning", NULL ); return true; }
bool SteamAPI_RestartAppIfNecessary( uint32 ) { SteamTraceExport( "SteamAPI_RestartAppIfNecessary", NULL ); return false; }
const char *SteamAPI_GetSteamInstallPath() { SteamTraceExport( "SteamAPI_GetSteamInstallPath", NULL ); return "."; }
void SteamAPI_RunCallbacks() { SteamTraceExport( "SteamAPI_RunCallbacks", NULL ); L4D2OfflineMM::g_OfflineMM.PollJoinedLobby(); DispatchCallbacksImpl( false ); }
void SteamAPI_RegisterCallback( CCallbackBase *pCallback, int iCallback ) { char b[32]; _snprintf( b, sizeof(b)-1, "cb=%d", iCallback ); b[31]=0; SteamTraceExport( "SteamAPI_RegisterCallback", b ); RegisterCallbackImpl( pCallback, iCallback ); }
void SteamAPI_UnregisterCallback( CCallbackBase *pCallback ) { SteamTraceExport( "SteamAPI_UnregisterCallback", NULL ); UnregisterCallbackImpl( pCallback ); }
void SteamAPI_RegisterCallResult( CCallbackBase *pCallback, SteamAPICall_t hAPICall ) { SteamTraceExport( "SteamAPI_RegisterCallResult", NULL ); RegisterCallResultImpl( pCallback, hAPICall ); }
void SteamAPI_UnregisterCallResult( CCallbackBase *pCallback, SteamAPICall_t hAPICall ) { SteamTraceExport( "SteamAPI_UnregisterCallResult", NULL ); UnregisterCallResultImpl( pCallback, hAPICall ); }
void SteamAPI_SetBreakpadAppID( uint32 ) { SteamTraceExport( "SteamAPI_SetBreakpadAppID", NULL ); }
void SteamAPI_SetMiniDumpComment( const char * ) { SteamTraceExport( "SteamAPI_SetMiniDumpComment", NULL ); }
void SteamAPI_SetTryCatchCallbacks( bool ) { SteamTraceExport( "SteamAPI_SetTryCatchCallbacks", NULL ); }
void SteamAPI_UseBreakpadCrashHandler( const char *, const char *, const char *, bool, void *, PFNPreMinidumpCallback ) { SteamTraceExport( "SteamAPI_UseBreakpadCrashHandler", NULL ); }
void SteamAPI_WriteMiniDump( uint32, void *, uint32 ) { SteamTraceExport( "SteamAPI_WriteMiniDump", NULL ); }

HSteamPipe GetHSteamPipe() { SteamTraceExport( "GetHSteamPipe", NULL ); return 1; }
HSteamUser GetHSteamUser() { SteamTraceExport( "GetHSteamUser", NULL ); return 1; }
HSteamPipe SteamAPI_GetHSteamPipe() { SteamTraceExport( "SteamAPI_GetHSteamPipe", NULL ); return 1; }
HSteamUser SteamAPI_GetHSteamUser() { SteamTraceExport( "SteamAPI_GetHSteamUser", NULL ); return 1; }
HSteamUser Steam_GetHSteamUserCurrent() { SteamTraceExport( "Steam_GetHSteamUserCurrent", NULL ); return 1; }
void Steam_RegisterInterfaceFuncs( void * ) { SteamTraceExport( "Steam_RegisterInterfaceFuncs", NULL ); }
void Steam_RunCallbacks( HSteamPipe, bool ) { SteamTraceExport( "Steam_RunCallbacks", NULL ); }

ISteamClient *SteamClient() { SteamTraceExport( "SteamClient", NULL ); return &g_SteamClient; }
ISteamUser *SteamUser() { SteamTraceExport( "SteamUser", NULL ); return &g_SteamUser; }
ISteamFriends *SteamFriends() { SteamTraceExport( "SteamFriends", NULL ); return &g_SteamFriends; }
ISteamUtils *SteamUtils() { SteamTraceExport( "SteamUtils", NULL ); return &g_SteamUtils; }
ISteamApps *SteamApps() { SteamTraceExport( "SteamApps", NULL ); return &g_SteamApps; }
ISteamMatchmaking *SteamMatchmaking() { SteamTraceExport( "SteamMatchmaking", NULL ); return &g_SteamMatchmaking; }
ISteamMatchmakingServers *SteamMatchmakingServers() { SteamTraceExport( "SteamMatchmakingServers", NULL ); return &g_SteamMatchmakingServers; }
ISteamUserStats *SteamUserStats() { SteamTraceExport( "SteamUserStats", NULL ); return &g_SteamUserStats; }
ISteamNetworking *SteamNetworking() { SteamTraceExport( "SteamNetworking", NULL ); return &g_SteamNetworking; }
ISteamRemoteStorage *SteamRemoteStorage() { SteamTraceExport( "SteamRemoteStorage", NULL ); return &g_SteamRemoteStorage; }
ISteamScreenshots *SteamScreenshots() { SteamTraceExport( "SteamScreenshots", NULL ); return &g_SteamScreenshots; }
ISteamHTTP *SteamHTTP() { SteamTraceExport( "SteamHTTP", NULL ); return &g_SteamHTTP; }
ISteamUnifiedMessages *SteamUnifiedMessages() { SteamTraceExport( "SteamUnifiedMessages", NULL ); return &g_SteamUnifiedMessages; }

ISteamGameServer *SteamGameServer() { SteamTraceExport( "SteamGameServer", NULL ); return &g_SteamGameServer; }
ISteamUtils *SteamGameServerUtils() { SteamTraceExport( "SteamGameServerUtils", NULL ); return &g_SteamUtils; }
ISteamNetworking *SteamGameServerNetworking() { SteamTraceExport( "SteamGameServerNetworking", NULL ); return &g_SteamNetworking; }
ISteamGameServerStats *SteamGameServerStats() { SteamTraceExport( "SteamGameServerStats", NULL ); return &g_SteamGameServerStats; }
ISteamHTTP *SteamGameServerHTTP() { SteamTraceExport( "SteamGameServerHTTP", NULL ); return &g_SteamHTTP; }
ISteamApps *SteamGameServerApps() { SteamTraceExport( "SteamGameServerApps", NULL ); return &g_SteamApps; }

bool SteamGameServer_Init( uint32, uint16, uint16, uint16, EServerMode, const char * ) { SteamTraceExport( "SteamGameServer_Init", NULL ); return true; }
bool SteamGameServer_InitSafe( uint32, uint16, uint16, uint16, EServerMode, const char * ) { SteamTraceExport( "SteamGameServer_InitSafe", NULL ); return true; }
void SteamGameServer_Shutdown() { SteamTraceExport( "SteamGameServer_Shutdown", NULL ); SteamTraceFlushSummary(); }
void SteamGameServer_RunCallbacks() { SteamTraceExport( "SteamGameServer_RunCallbacks", NULL ); DispatchCallbacksImpl( true ); }
bool SteamGameServer_BSecure() { SteamTraceExport( "SteamGameServer_BSecure", NULL ); return false; }
uint64 SteamGameServer_GetSteamID() { SteamTraceExport( "SteamGameServer_GetSteamID", NULL ); return 0x0140000100000001ULL; }
HSteamPipe SteamGameServer_GetHSteamPipe() { SteamTraceExport( "SteamGameServer_GetHSteamPipe", NULL ); return 1; }
HSteamUser SteamGameServer_GetHSteamUser() { SteamTraceExport( "SteamGameServer_GetHSteamUser", NULL ); return 1; }
uint32 SteamGameServer_GetIPCCallCount() { SteamTraceExport( "SteamGameServer_GetIPCCallCount", NULL ); return ++g_IPCCallCount; }

ISteamContentServer *SteamContentServer() { SteamTraceExport( "SteamContentServer", NULL ); return &g_SteamContentServer; }
ISteamUtils *SteamContentServerUtils() { SteamTraceExport( "SteamContentServerUtils", NULL ); return &g_SteamUtils; }
bool SteamContentServer_Init( uint32, uint16, uint16 ) { SteamTraceExport( "SteamContentServer_Init", NULL ); return true; }
void SteamContentServer_RunCallbacks() { SteamTraceExport( "SteamContentServer_RunCallbacks", NULL ); }
void SteamContentServer_Shutdown() { SteamTraceExport( "SteamContentServer_Shutdown", NULL ); }

void *SteamInternal_CreateInterface( const char *ver )
{
	SteamTraceExport( "SteamInternal_CreateInterface", ver ? ver : "<null>" );
	return g_SteamClient.GetISteamGenericInterface( 1, 1, ver );
}
void *SteamInternal_FindOrCreateUserInterface( HSteamUser hSteamUser, const char *pszVersion )
{
	SteamTraceExport( "SteamInternal_FindOrCreateUserInterface", pszVersion ? pszVersion : "<null>" );
	return g_SteamClient.GetISteamGenericInterface( hSteamUser, 1, pszVersion );
}
void *SteamInternal_ContextInit( void *pContextInitData )
{
	SteamTraceExport( "SteamInternal_ContextInit", NULL );
	if ( !pContextInitData )
		return NULL;
	struct ContextInitData_t { void (*pFn)( void * ); uintptr_t counter; void *ctx[1]; };
	ContextInitData_t *p = (ContextInitData_t *)pContextInitData;
	if ( p->counter == 0 )
	{
		p->counter = 1;
		if ( p->pFn )
			p->pFn( p->ctx );
	}
	return p->ctx;
}

} // extern "C"
