// Cross-platform offline ISteamMatchmaking009 lobby backend for L4D2 reconstruction.
// Shares local lobby state (metadata, members, binary chat messages, game server binding)
// across processes via files in L4D2_STEAM_LOBBIES_DIR (no external daemon required).
// Internet/WAN server browser and non-local matchmaking remain fail-closed.
// MSVC 2010 Win32 + GCC i386 POSIX compatible (C++98).

#ifndef STEAM_MATCHMAKING_L4D2_H
#define STEAM_MATCHMAKING_L4D2_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>
#include <string>

#ifdef _WIN32
#include <direct.h>
#include <io.h>
#define L4D2_MM_SNPRINTF _snprintf
#else
#include <dirent.h>
#include <sys/stat.h>
#include <unistd.h>
#define L4D2_MM_SNPRINTF snprintf
#endif

// Forward hooks provided by steam_api_l4d2.cpp:
//   CSteamID GetLocalSteamID();
//   SteamAPICall_t AllocApiCallHandle();
//   void QueueCallbackImpl( int iCallback, bool bGameServer, const void *pData, int cbData );
//   void QueueCallResultImpl( SteamAPICall_t hCall, int iCallback, const void *pData, int cbData );

namespace L4D2OfflineMM
{

static const uint32 k_ChatMagic = 0x4C344348u; // "L4CH"
static const int k_MaxChatPayload = 4096;

struct LobbyKV
{
	std::string key;
	std::string val;
};

struct LobbyMemberKV
{
	uint64 steamID;
	std::string key;
	std::string val;
};

struct LobbyChatRecord
{
	uint32 chatID;
	uint64 senderID;
	std::vector<unsigned char> payload;
};

struct LobbyState
{
	uint64 lobbyID;
	uint64 ownerID;
	int lobbyType;
	int maxMembers;
	int joinable;
	uint32 gsIP;
	uint16 gsPort;
	uint64 gsID;
	uint64 linkedLobbyID;
	uint64 rev;
	std::vector<uint64> members;
	std::vector<LobbyKV> data;
	std::vector<LobbyMemberKV> memberData;

	LobbyState()
		: lobbyID( 0 ), ownerID( 0 ), lobbyType( 2 ), maxMembers( 4 ),
		  joinable( 1 ), gsIP( 0 ), gsPort( 0 ), gsID( 0 ), linkedLobbyID( 0 ), rev( 1 )
	{
	}
};

struct StringFilter
{
	std::string key;
	std::string val;
	ELobbyComparison cmp;
};

struct NumFilter
{
	std::string key;
	int val;
	ELobbyComparison cmp;
};

} // namespace L4D2OfflineMM

#include "steam_lan_matchmaking.h"

namespace L4D2OfflineMM
{

static std::string GetLobbiesDir()
{
	const char *env = getenv( "L4D2_STEAM_LOBBIES_DIR" );
	if ( env && env[0] )
		return std::string( env );
#ifdef _WIN32
	const char *localApp = getenv( "LOCALAPPDATA" );
	if ( localApp && localApp[0] )
		return std::string( localApp ) + "\\l4d2_steam_lobbies";
	const char *tmp = getenv( "TEMP" );
	if ( tmp && tmp[0] )
		return std::string( tmp ) + "\\l4d2_steam_lobbies";
	return "C:\\Windows\\Temp\\l4d2_steam_lobbies";
#else
	return "/tmp/l4d2_steam_lobbies";
#endif
}

static void EnsureDirExists( const std::string &dir )
{
#ifdef _WIN32
	_mkdir( dir.c_str() );
#else
	mkdir( dir.c_str(), 0777 );
#endif
}

static std::string LobbyFilePath( uint64 lobbyID )
{
	char buf[64];
	L4D2_MM_SNPRINTF( buf, sizeof( buf ) - 1, "lobby_%016llx.ini", (unsigned long long)lobbyID );
	buf[sizeof( buf ) - 1] = 0;
#ifdef _WIN32
	return GetLobbiesDir() + "\\" + buf;
#else
	return GetLobbiesDir() + "/" + buf;
#endif
}

static std::string PersonaFilePath( uint64 steamID )
{
	char buf[64];
	L4D2_MM_SNPRINTF( buf, sizeof( buf ) - 1, "persona_%016llx.txt", (unsigned long long)steamID );
	buf[sizeof( buf ) - 1] = 0;
#ifdef _WIN32
	return GetLobbiesDir() + "\\" + buf;
#else
	return GetLobbiesDir() + "/" + buf;
#endif
}

static void RegisterLocalPersonaName( uint64 steamID, const char *name )
{
	if ( steamID == 0 || !name || !name[0] )
		return;
	EnsureDirExists( GetLobbiesDir() );
	std::string path = PersonaFilePath( steamID );
	FILE *f = fopen( path.c_str(), "wb" );
	if ( f )
	{
		fwrite( name, 1, strlen( name ), f );
		fclose( f );
	}
}

static bool LookupPersonaName( uint64 steamID, std::string &out )
{
	if ( steamID == 0 )
		return false;
	std::string path = PersonaFilePath( steamID );
	FILE *f = fopen( path.c_str(), "rb" );
	if ( !f )
		return false;
	char buf[128];
	size_t n = fread( buf, 1, sizeof( buf ) - 1, f );
	fclose( f );
	if ( n == 0 )
		return false;
	buf[n] = 0;
	while ( n > 0 && ( buf[n - 1] == '\r' || buf[n - 1] == '\n' ) )
		buf[--n] = 0;
	out.assign( buf, n );
	return !out.empty();
}

static std::string LobbyChatPath( uint64 lobbyID )
{
	char buf[64];
	L4D2_MM_SNPRINTF( buf, sizeof( buf ) - 1, "lobby_%016llx.chat", (unsigned long long)lobbyID );
	buf[sizeof( buf ) - 1] = 0;
#ifdef _WIN32
	return GetLobbiesDir() + "\\" + buf;
#else
	return GetLobbiesDir() + "/" + buf;
#endif
}

static uint64 ParseU64( const char *s )
{
	if ( !s ) return 0;
	unsigned long long v = 0;
#ifdef _WIN32
	v = _strtoui64( s, NULL, 10 );
#else
	v = strtoull( s, NULL, 10 );
#endif
	return (uint64)v;
}

static std::string EscapeVal( const std::string &in )
{
	std::string out;
	out.reserve( in.size() );
	for ( size_t i = 0; i < in.size(); ++i )
	{
		char c = in[i];
		if ( c == '\n' ) out += "\\n";
		else if ( c == '\r' ) out += "\\r";
		else if ( c == '\t' ) out += "\\t";
		else if ( c == '\\' ) out += "\\\\";
		else out += c;
	}
	return out;
}

static std::string UnescapeVal( const std::string &in )
{
	std::string out;
	out.reserve( in.size() );
	for ( size_t i = 0; i < in.size(); ++i )
	{
		if ( in[i] == '\\' && i + 1 < in.size() )
		{
			char n = in[++i];
			if ( n == 'n' ) out += '\n';
			else if ( n == 'r' ) out += '\r';
			else if ( n == 't' ) out += '\t';
			else out += n;
		}
		else
		{
			out += in[i];
		}
	}
	return out;
}

static bool ReadLobbyFile( const std::string &path, LobbyState &st )
{
	FILE *f = fopen( path.c_str(), "rb" );
	if ( !f )
		return false;

	st = LobbyState();
	char line[4096];
	while ( fgets( line, sizeof( line ), f ) )
	{
		size_t len = strlen( line );
		while ( len > 0 && ( line[len - 1] == '\n' || line[len - 1] == '\r' ) )
			line[--len] = 0;
		if ( len == 0 )
			continue;

		char *eq = strchr( line, '=' );
		if ( !eq )
			continue;
		*eq = 0;
		const char *k = line;
		const char *v = eq + 1;

		if ( strcmp( k, "id" ) == 0 ) st.lobbyID = ParseU64( v );
		else if ( strcmp( k, "owner" ) == 0 ) st.ownerID = ParseU64( v );
		else if ( strcmp( k, "type" ) == 0 ) st.lobbyType = atoi( v );
		else if ( strcmp( k, "max_members" ) == 0 ) st.maxMembers = atoi( v );
		else if ( strcmp( k, "joinable" ) == 0 ) st.joinable = atoi( v );
		else if ( strcmp( k, "gs_ip" ) == 0 ) st.gsIP = (uint32)ParseU64( v );
		else if ( strcmp( k, "gs_port" ) == 0 ) st.gsPort = (uint16)atoi( v );
		else if ( strcmp( k, "gs_id" ) == 0 ) st.gsID = ParseU64( v );
		else if ( strcmp( k, "linked" ) == 0 ) st.linkedLobbyID = ParseU64( v );
		else if ( strcmp( k, "rev" ) == 0 ) st.rev = ParseU64( v );
		else if ( strcmp( k, "member" ) == 0 )
		{
			uint64 mid = ParseU64( v );
			if ( mid )
				st.members.push_back( mid );
		}
		else if ( strcmp( k, "data" ) == 0 )
		{
			const char *tab = strchr( v, '\t' );
			if ( tab )
			{
				LobbyKV kv;
				kv.key = UnescapeVal( std::string( v, tab - v ) );
				kv.val = UnescapeVal( std::string( tab + 1 ) );
				st.data.push_back( kv );
			}
		}
		else if ( strcmp( k, "mdata" ) == 0 )
		{
			const char *t1 = strchr( v, '\t' );
			if ( t1 )
			{
				const char *t2 = strchr( t1 + 1, '\t' );
				if ( t2 )
				{
					LobbyMemberKV mkv;
					mkv.steamID = ParseU64( std::string( v, t1 - v ).c_str() );
					mkv.key = UnescapeVal( std::string( t1 + 1, t2 - ( t1 + 1 ) ) );
					mkv.val = UnescapeVal( std::string( t2 + 1 ) );
					st.memberData.push_back( mkv );
				}
			}
		}
	}
	fclose( f );
	return st.lobbyID != 0;
}

static bool WriteLobbyFile( const LobbyState &st )
{
	std::string dir = GetLobbiesDir();
	EnsureDirExists( dir );
	std::string path = LobbyFilePath( st.lobbyID );
	char tmpSuffix[32];
	L4D2_MM_SNPRINTF( tmpSuffix, sizeof( tmpSuffix ) - 1, ".tmp.%u",
#ifdef _WIN32
		(unsigned int)GetCurrentProcessId()
#else
		(unsigned int)getpid()
#endif
	);
	tmpSuffix[sizeof( tmpSuffix ) - 1] = 0;
	std::string tmpPath = path + tmpSuffix;

	FILE *f = fopen( tmpPath.c_str(), "wb" );
	if ( !f )
		return false;

	fprintf( f, "id=%llu\n", (unsigned long long)st.lobbyID );
	fprintf( f, "owner=%llu\n", (unsigned long long)st.ownerID );
	fprintf( f, "type=%d\n", st.lobbyType );
	fprintf( f, "max_members=%d\n", st.maxMembers );
	fprintf( f, "joinable=%d\n", st.joinable );
	fprintf( f, "gs_ip=%u\n", (unsigned int)st.gsIP );
	fprintf( f, "gs_port=%u\n", (unsigned int)st.gsPort );
	fprintf( f, "gs_id=%llu\n", (unsigned long long)st.gsID );
	fprintf( f, "linked=%llu\n", (unsigned long long)st.linkedLobbyID );
	fprintf( f, "rev=%llu\n", (unsigned long long)st.rev );
	for ( size_t i = 0; i < st.members.size(); ++i )
		fprintf( f, "member=%llu\n", (unsigned long long)st.members[i] );
	for ( size_t i = 0; i < st.data.size(); ++i )
		fprintf( f, "data=%s\t%s\n", EscapeVal( st.data[i].key ).c_str(), EscapeVal( st.data[i].val ).c_str() );
	for ( size_t i = 0; i < st.memberData.size(); ++i )
		fprintf( f, "mdata=%llu\t%s\t%s\n",
			(unsigned long long)st.memberData[i].steamID,
			EscapeVal( st.memberData[i].key ).c_str(),
			EscapeVal( st.memberData[i].val ).c_str() );
	fclose( f );

#ifdef _WIN32
	if ( !MoveFileExA( tmpPath.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING ) )
	{
		remove( path.c_str() );
		rename( tmpPath.c_str(), path.c_str() );
	}
#else
	rename( tmpPath.c_str(), path.c_str() );
#endif
	return true;
}

static void DeleteLobbyFiles( uint64 lobbyID )
{
	remove( LobbyFilePath( lobbyID ).c_str() );
	remove( LobbyChatPath( lobbyID ).c_str() );
}

static bool AppendLobbyChat( uint64 lobbyID, uint64 senderID, const void *pvBody, int cubBody, uint32 *pOutChatID )
{
	if ( !pvBody || cubBody <= 0 || cubBody > k_MaxChatPayload )
		return false;
	std::string dir = GetLobbiesDir();
	EnsureDirExists( dir );
	std::string path = LobbyChatPath( lobbyID );

	// Count existing records to assign monotonic 1-based chatID
	uint32 nextID = 1;
	FILE *rf = fopen( path.c_str(), "rb" );
	if ( rf )
	{
		while ( true )
		{
			uint32 magic = 0, cid = 0, clen = 0;
			uint64 sid = 0;
			if ( fread( &magic, 4, 1, rf ) != 1 ) break;
			if ( magic != k_ChatMagic ) break;
			if ( fread( &cid, 4, 1, rf ) != 1 ) break;
			if ( fread( &sid, 8, 1, rf ) != 1 ) break;
			if ( fread( &clen, 4, 1, rf ) != 1 ) break;
			if ( clen > (uint32)k_MaxChatPayload ) break;
			if ( fseek( rf, (long)clen, SEEK_CUR ) != 0 ) break;
			if ( cid >= nextID ) nextID = cid + 1;
		}
		fclose( rf );
	}

	FILE *wf = fopen( path.c_str(), "ab" );
	if ( !wf )
		return false;
	uint32 magic = k_ChatMagic;
	uint32 clen = (uint32)cubBody;
	fwrite( &magic, 4, 1, wf );
	fwrite( &nextID, 4, 1, wf );
	fwrite( &senderID, 8, 1, wf );
	fwrite( &clen, 4, 1, wf );
	fwrite( pvBody, 1, clen, wf );
	fclose( wf );
	if ( pOutChatID ) *pOutChatID = nextID;
	return true;
}

static void ReadLobbyChatSince( uint64 lobbyID, uint32 afterChatID, std::vector<LobbyChatRecord> &out )
{
	FILE *rf = fopen( LobbyChatPath( lobbyID ).c_str(), "rb" );
	if ( !rf )
		return;
	while ( true )
	{
		uint32 magic = 0, cid = 0, clen = 0;
		uint64 sid = 0;
		if ( fread( &magic, 4, 1, rf ) != 1 ) break;
		if ( magic != k_ChatMagic ) break;
		if ( fread( &cid, 4, 1, rf ) != 1 ) break;
		if ( fread( &sid, 8, 1, rf ) != 1 ) break;
		if ( fread( &clen, 4, 1, rf ) != 1 ) break;
		if ( clen > (uint32)k_MaxChatPayload ) break;
		if ( cid <= afterChatID )
		{
			if ( fseek( rf, (long)clen, SEEK_CUR ) != 0 ) break;
			continue;
		}
		LobbyChatRecord rec;
		rec.chatID = cid;
		rec.senderID = sid;
		rec.payload.resize( clen );
		if ( clen > 0 && fread( &rec.payload[0], 1, clen, rf ) != clen )
			break;
		out.push_back( rec );
	}
	fclose( rf );
}

static void ListAllLobbyFiles( std::vector<std::string> &paths )
{
	std::string dir = GetLobbiesDir();
#ifdef _WIN32
	std::string pattern = dir + "\\lobby_*.ini";
	WIN32_FIND_DATAA fd;
	HANDLE h = FindFirstFileA( pattern.c_str(), &fd );
	if ( h == INVALID_HANDLE_VALUE )
		return;
	do
	{
		if ( !( fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY ) )
			paths.push_back( dir + "\\" + fd.cFileName );
	} while ( FindNextFileA( h, &fd ) );
	FindClose( h );
#else
	DIR *d = opendir( dir.c_str() );
	if ( !d )
		return;
	struct dirent *ent;
	while ( ( ent = readdir( d ) ) != NULL )
	{
		const char *n = ent->d_name;
		size_t nl = strlen( n );
		if ( nl > 10 && strncmp( n, "lobby_", 6 ) == 0 && strcmp( n + nl - 4, ".ini" ) == 0 )
			paths.push_back( dir + "/" + n );
	}
	closedir( d );
#endif
}

static int StrCaseCmp( const char *a, const char *b )
{
	if ( !a && !b ) return 0;
	if ( !a ) return -1;
	if ( !b ) return 1;
#ifdef _WIN32
	return _stricmp( a, b );
#else
	return strcasecmp( a, b );
#endif
}

static const char *FindLobbyDataVal( const LobbyState &st, const char *key )
{
	if ( !key ) return NULL;
	for ( size_t i = 0; i < st.data.size(); ++i )
	{
		if ( StrCaseCmp( st.data[i].key.c_str(), key ) == 0 )
			return st.data[i].val.c_str();
	}
	return NULL;
}

static bool EvalCmp( int cmpRes, ELobbyComparison cmp )
{
	switch ( cmp )
	{
	case k_ELobbyComparisonEqualToOrLessThan: return cmpRes <= 0;
	case k_ELobbyComparisonLessThan: return cmpRes < 0;
	case k_ELobbyComparisonEqual: return cmpRes == 0;
	case k_ELobbyComparisonGreaterThan: return cmpRes > 0;
	case k_ELobbyComparisonEqualToOrGreaterThan: return cmpRes >= 0;
	case k_ELobbyComparisonNotEqual: return cmpRes != 0;
	default: return true;
	}
}

class COfflineLobbyManager
{
public:
	uint64 m_joinedLobbyID;
	LobbyState m_joinedCache;
	uint32 m_lastSeenChatID;
	bool m_gsNotified;
	std::vector<LobbyChatRecord> m_chatCache;
	LanMatchmakingBackend m_lan;

	bool UseLanOnly() const { return GetLanMMMode() == k_LanModeLanOnly; }
	bool UseLan() const { return GetLanMMMode() != k_LanModeFileOnly; }
	bool UseFile() const { return GetLanMMMode() != k_LanModeLanOnly; }

	bool MatchesFilters( const LobbyState &st,
		const std::vector<StringFilter> &sFilters,
		const std::vector<NumFilter> &nFilters,
		int minSlots ) const
	{
		if ( !st.joinable || st.members.empty() ) return false;
		if ( st.lobbyType == k_ELobbyTypePrivate ) return false;
		int freeSlots = st.maxMembers - (int)st.members.size();
		if ( minSlots > 0 && freeSlots < minSlots ) return false;
		for ( size_t f = 0; f < sFilters.size(); ++f )
		{
			const char *v = FindLobbyDataVal( st, sFilters[f].key.c_str() );
			int cmpRes = v ? StrCaseCmp( v, sFilters[f].val.c_str() ) : -1;
			if ( !v && sFilters[f].cmp != k_ELobbyComparisonNotEqual ) return false;
			if ( !EvalCmp( cmpRes, sFilters[f].cmp ) ) return false;
		}
		for ( size_t f = 0; f < nFilters.size(); ++f )
		{
			const char *v = FindLobbyDataVal( st, nFilters[f].key.c_str() );
			if ( !v )
			{
				if ( nFilters[f].cmp != k_ELobbyComparisonNotEqual ) return false;
				continue;
			}
			int iv = atoi( v );
			int cmpRes = ( iv < nFilters[f].val ) ? -1 : ( ( iv > nFilters[f].val ) ? 1 : 0 );
			if ( !EvalCmp( cmpRes, nFilters[f].cmp ) ) return false;
		}
		return true;
	}
	std::vector<uint64> m_lastSearchResults;

	// Pending RequestLobbyList filters (cleared after RequestLobbyList)
	std::vector<StringFilter> m_strFilters;
	std::vector<NumFilter> m_numFilters;
	int m_minSlotsFilter;
	int m_maxResultsFilter;

	// Scratch buffer for GetLobbyData / GetLobbyMemberData const char* returns
	std::string m_retRing[32];
	int m_retRingIdx;

	COfflineLobbyManager()
		: m_joinedLobbyID( 0 ), m_lastSeenChatID( 0 ), m_gsNotified( false ),
		  m_minSlotsFilter( 0 ), m_maxResultsFilter( 50 ), m_retRingIdx( 0 )
	{
	}

	const char *InternReturn( const std::string &s )
	{
		int idx = ( m_retRingIdx++ ) & 31;
		m_retRing[idx] = s;
		return m_retRing[idx].c_str();
	}

	void ClearFilters()
	{
		m_strFilters.clear();
		m_numFilters.clear();
		m_minSlotsFilter = 0;
		m_maxResultsFilter = 50;
	}

	uint64 GenerateLobbyID()
	{
		static uint32 s_seq = 1;
		uint32 pid =
#ifdef _WIN32
			(uint32)GetCurrentProcessId();
#else
			(uint32)getpid();
#endif
		uint32 acct = ( ( pid & 0xFFFFu ) << 12 ) ^ ( s_seq++ * 2654435761u );
		if ( acct == 0 ) acct = 1;
		CSteamID id;
		id.InstancedSet( acct, k_EChatInstanceFlagLobby, k_EUniversePublic, k_EAccountTypeChat );
		return id.ConvertToUint64();
	}

	bool LoadLobby( uint64 lobbyID, LobbyState &out )
	{
		if ( lobbyID == 0 ) return false;
		if ( m_lan.m_isHost && m_lan.m_hostState.lobbyID == lobbyID )
		{
			out = m_lan.m_hostState;
			return true;
		}
		if ( m_lan.m_isClient && m_lan.m_clientState.lobbyID == lobbyID )
		{
			out = m_lan.m_clientState;
			return true;
		}
		LanDiscoveredEntry disc;
		if ( UseLan() && m_lan.FindDiscovered( lobbyID, disc ) )
		{
			out = disc.state;
			return true;
		}
		if ( !UseFile() ) return false;
		return ReadLobbyFile( LobbyFilePath( lobbyID ), out );
	}

	bool CommitHostLobbyMeta( const LobbyState &st )
	{
		if ( m_lan.m_isHost && m_lan.m_hostState.lobbyID == st.lobbyID )
		{
			m_lan.m_hostState = st;
			m_lan.BroadcastHostSnapshot();
		}
		if ( UseFile() ) WriteLobbyFile( st );
		if ( m_joinedLobbyID == st.lobbyID ) m_joinedCache = st;
		return true;
	}

	SteamAPICall_t CreateLobby( ELobbyType eLobbyType, int cMaxMembers, uint64 localSteamID,
		SteamAPICall_t hCall )
	{
		if ( m_joinedLobbyID != 0 )
			LeaveLobby( m_joinedLobbyID, localSteamID );

		LobbyState st;
		st.lobbyID = GenerateLobbyID();
		st.ownerID = localSteamID;
		st.lobbyType = (int)eLobbyType;
		st.maxMembers = ( cMaxMembers > 0 ) ? cMaxMembers : 4;
		st.joinable = 1;
		st.rev = 1;
		st.members.push_back( localSteamID );
		if ( UseLan() )
			m_lan.CreateHostLobby( st );
		if ( UseFile() )
			WriteLobbyFile( st );

		m_joinedLobbyID = st.lobbyID;
		m_joinedCache = st;
		m_lastSeenChatID = 0;
		m_gsNotified = false;
		m_chatCache.clear();

		// 1. Queue LobbyCreated_t as CallResult (dispatched first)
		LobbyCreated_t created;
		memset( &created, 0, sizeof( created ) );
		created.m_eResult = k_EResultOK;
		created.m_ulSteamIDLobby = st.lobbyID;
		QueueCallResultImpl( hCall, LobbyCreated_t::k_iCallback, &created, sizeof( created ) );

		// 2. Queue LobbyEnter_t as broadcast callback (dispatched right after CallResults)
		LobbyEnter_t entered;
		memset( &entered, 0, sizeof( entered ) );
		entered.m_ulSteamIDLobby = st.lobbyID;
		entered.m_rgfChatPermissions = 0;
		entered.m_bLocked = false;
		entered.m_EChatRoomEnterResponse = k_EChatRoomEnterResponseSuccess;
		QueueCallbackImpl( LobbyEnter_t::k_iCallback, false, &entered, sizeof( entered ) );

		return hCall;
	}

	SteamAPICall_t JoinLobby( uint64 lobbyID, uint64 localSteamID, SteamAPICall_t hCall )
	{
		// In LAN mode, if this lobby was discovered over LAN UDP (and is not hosted locally), join via TCP!
		LanDiscoveredEntry disc;
		if ( UseLan() && !( m_lan.m_isHost && m_lan.m_hostState.lobbyID == lobbyID ) &&
			 m_lan.FindDiscovered( lobbyID, disc ) )
		{
			if ( m_lan.StartClientJoin( lobbyID, localSteamID, hCall ) )
			{
				m_joinedLobbyID = lobbyID;
				m_joinedCache = disc.state;
				m_lastSeenChatID = 0;
				m_gsNotified = false;
				m_chatCache.clear();
				return hCall;
			}
		}

		if ( UseLanOnly() )
		{
			LobbyEnter_t entered;
			memset( &entered, 0, sizeof( entered ) );
			entered.m_ulSteamIDLobby = lobbyID;
			entered.m_EChatRoomEnterResponse = k_EChatRoomEnterResponseDoesntExist;
			QueueCallResultImpl( hCall, LobbyEnter_t::k_iCallback, &entered, sizeof( entered ) );
			QueueCallbackImpl( LobbyEnter_t::k_iCallback, false, &entered, sizeof( entered ) );
			return hCall;
		}

		LobbyState st;
		uint32 enterResp = k_EChatRoomEnterResponseDoesntExist;
		if ( LoadLobby( lobbyID, st ) )
		{
			bool alreadyIn = false;
			for ( size_t i = 0; i < st.members.size(); ++i )
				if ( st.members[i] == localSteamID )
					alreadyIn = true;

			if ( !st.joinable && !alreadyIn )
			{
				enterResp = k_EChatRoomEnterResponseNotAllowed;
			}
			else if ( !alreadyIn && (int)st.members.size() >= st.maxMembers )
			{
				enterResp = k_EChatRoomEnterResponseFull;
			}
			else
			{
				if ( !alreadyIn )
				{
					st.members.push_back( localSteamID );
					st.rev++;
					WriteLobbyFile( st );
				}
				m_joinedLobbyID = st.lobbyID;
				m_joinedCache = st;
				m_lastSeenChatID = 0;
				m_gsNotified = ( st.gsIP != 0 && st.gsPort != 0 );
				m_chatCache.clear();
				enterResp = k_EChatRoomEnterResponseSuccess;
			}
		}

		LobbyEnter_t entered;
		memset( &entered, 0, sizeof( entered ) );
		entered.m_ulSteamIDLobby = lobbyID;
		entered.m_rgfChatPermissions = 0;
		entered.m_bLocked = false;
		entered.m_EChatRoomEnterResponse = enterResp;
		QueueCallResultImpl( hCall, LobbyEnter_t::k_iCallback, &entered, sizeof( entered ) );
		QueueCallbackImpl( LobbyEnter_t::k_iCallback, false, &entered, sizeof( entered ) );
		return hCall;
	}

	void LeaveLobby( uint64 lobbyID, uint64 localSteamID )
	{
		if ( m_lan.m_isHost && m_lan.m_hostState.lobbyID == lobbyID )
		{
			m_lan.ShutdownHost();
		}
		else if ( m_lan.m_isClient && ( m_lan.m_clientState.lobbyID == lobbyID || m_lan.m_clientPendingLobbyID == lobbyID ) )
		{
			m_lan.SendClientLeave( localSteamID );
		}

		if ( UseFile() )
		{
			LobbyState st;
			if ( ReadLobbyFile( LobbyFilePath( lobbyID ), st ) )
			{
				for ( size_t i = 0; i < st.members.size(); )
				{
					if ( st.members[i] == localSteamID )
						st.members.erase( st.members.begin() + i );
					else
						++i;
				}
				if ( st.members.empty() )
				{
					DeleteLobbyFiles( lobbyID );
				}
				else
				{
					if ( st.ownerID == localSteamID )
						st.ownerID = st.members[0];
					st.rev++;
					WriteLobbyFile( st );
				}
			}
		}
		if ( m_joinedLobbyID == lobbyID )
		{
			m_joinedLobbyID = 0;
			m_lastSeenChatID = 0;
			m_gsNotified = false;
			m_chatCache.clear();
		}
	}

	SteamAPICall_t RequestLobbyList( SteamAPICall_t hCall )
	{
		if ( UseLan() )
		{
			m_lastSearchResults.clear();
			m_lan.StartSearch( hCall, m_strFilters, m_numFilters, m_minSlotsFilter, m_maxResultsFilter );
			ClearFilters();
			return hCall;
		}

		m_lastSearchResults.clear();
		std::vector<std::string> files;
		ListAllLobbyFiles( files );

		for ( size_t i = 0; i < files.size(); ++i )
		{
			if ( (int)m_lastSearchResults.size() >= m_maxResultsFilter )
				break;
			LobbyState st;
			if ( !ReadLobbyFile( files[i], st ) )
				continue;
			if ( MatchesFilters( st, m_strFilters, m_numFilters, m_minSlotsFilter ) )
				m_lastSearchResults.push_back( st.lobbyID );
		}

		ClearFilters();

		LobbyMatchList_t ml;
		memset( &ml, 0, sizeof( ml ) );
		ml.m_nLobbiesMatching = (uint32)m_lastSearchResults.size();
		QueueCallResultImpl( hCall, LobbyMatchList_t::k_iCallback, &ml, sizeof( ml ) );
		return hCall;
	}

	bool SetLobbyData( uint64 lobbyID, const char *key, const char *val )
	{
		if ( !key || !key[0] ) return false;
		if ( m_lan.m_isClient && m_lan.m_clientState.lobbyID == lobbyID )
		{
			m_lan.SendClientSetData( false, key, val );
			return true;
		}
		LobbyState st;
		if ( !LoadLobby( lobbyID, st ) ) return false;
		bool updated = false;
		for ( size_t i = 0; i < st.data.size(); ++i )
		{
			if ( st.data[i].key == key )
			{
				st.data[i].val = val ? val : "";
				updated = true;
				break;
			}
		}
		if ( !updated )
		{
			LobbyKV kv;
			kv.key = key;
			kv.val = val ? val : "";
			st.data.push_back( kv );
		}
		st.rev++;
		return CommitHostLobbyMeta( st );
	}

	bool DeleteLobbyData( uint64 lobbyID, const char *key )
	{
		if ( !key ) return false;
		if ( m_lan.m_isClient && m_lan.m_clientState.lobbyID == lobbyID )
		{
			m_lan.SendClientSetData( true, key, "" );
			return true;
		}
		LobbyState st;
		if ( !LoadLobby( lobbyID, st ) ) return false;
		for ( size_t i = 0; i < st.data.size(); ++i )
		{
			if ( st.data[i].key == key )
			{
				st.data.erase( st.data.begin() + i );
				st.rev++;
				return CommitHostLobbyMeta( st );
			}
		}
		return false;
	}

	void SetLobbyMemberData( uint64 lobbyID, uint64 localSteamID, const char *key, const char *val )
	{
		if ( !key || !key[0] ) return;
		if ( m_lan.m_isClient && m_lan.m_clientState.lobbyID == lobbyID )
		{
			m_lan.SendClientSetMemberData( localSteamID, key, val );
			return;
		}
		LobbyState st;
		if ( !LoadLobby( lobbyID, st ) ) return;
		bool updated = false;
		for ( size_t i = 0; i < st.memberData.size(); ++i )
		{
			if ( st.memberData[i].steamID == localSteamID && st.memberData[i].key == key )
			{
				st.memberData[i].val = val ? val : "";
				updated = true;
				break;
			}
		}
		if ( !updated )
		{
			LobbyMemberKV mkv;
			mkv.steamID = localSteamID;
			mkv.key = key;
			mkv.val = val ? val : "";
			st.memberData.push_back( mkv );
		}
		st.rev++;
		CommitHostLobbyMeta( st );
	}

	bool SendLobbyChatMsg( uint64 lobbyID, uint64 localSteamID, const void *pvBody, int cubBody )
	{
		if ( m_lan.m_isHost && m_lan.m_hostState.lobbyID == lobbyID )
		{
			m_lan.BroadcastHostChat( localSteamID, (const unsigned char *)pvBody, (uint32)( cubBody < 0 ? 0 : cubBody ) );
			if ( UseFile() )
			{
				uint32 cid = 0;
				AppendLobbyChat( lobbyID, localSteamID, pvBody, cubBody, &cid );
			}
			return true;
		}
		if ( m_lan.m_isClient && m_lan.m_clientState.lobbyID == lobbyID )
		{
			m_lan.SendClientChat( localSteamID, pvBody, cubBody );
			return true;
		}
		if ( !UseFile() ) return false;
		LobbyState st;
		if ( !LoadLobby( lobbyID, st ) ) return false;
		uint32 cid = 0;
		return AppendLobbyChat( lobbyID, localSteamID, pvBody, cubBody, &cid );
	}

	int GetLobbyChatEntry( uint64 lobbyID, int iChatID, CSteamID *pSteamIDUser,
		void *pvData, int cubData, EChatEntryType *peChatEntryType )
	{
		if ( ( m_lan.m_isHost && m_lan.m_hostState.lobbyID == lobbyID ) ||
			 ( m_lan.m_isClient && m_lan.m_clientState.lobbyID == lobbyID ) )
		{
			int n = m_lan.GetChatEntry( iChatID, pSteamIDUser, pvData, cubData, peChatEntryType );
			if ( n > 0 ) return n;
		}
		for ( size_t i = 0; i < m_chatCache.size(); ++i )
		{
			if ( (int)m_chatCache[i].chatID == iChatID )
			{
				if ( pSteamIDUser ) *pSteamIDUser = CSteamID( m_chatCache[i].senderID );
				if ( peChatEntryType ) *peChatEntryType = k_EChatEntryTypeChatMsg;
				int n = (int)m_chatCache[i].payload.size();
				if ( pvData && cubData > 0 && n > 0 )
				{
					int toCopy = ( n < cubData ) ? n : cubData;
					memcpy( pvData, &m_chatCache[i].payload[0], toCopy );
					return toCopy;
				}
				return n;
			}
		}
		return 0;
	}

	void SetLobbyGameServer( uint64 lobbyID, uint32 ip, uint16 port, uint64 gsID )
	{
		LobbyState st;
		if ( !LoadLobby( lobbyID, st ) ) return;
		st.gsIP = ip;
		st.gsPort = port;
		st.gsID = gsID;
		st.rev++;
		if ( m_lan.m_isHost && m_lan.m_hostState.lobbyID == lobbyID )
		{
			m_lan.m_hostState = st;
			m_gsNotified = true;
			LobbyGameCreated_t gc;
			memset( &gc, 0, sizeof( gc ) );
			gc.m_ulSteamIDLobby = lobbyID;
			gc.m_ulSteamIDGameServer = gsID;
			gc.m_unIP = ip;
			gc.m_usPort = port;
			QueueCallbackImpl( LobbyGameCreated_t::k_iCallback, false, &gc, sizeof( gc ) );
			m_lan.BroadcastHostGameCreated( ip, port, gsID );
			m_lan.BroadcastHostSnapshot();
		}
		if ( UseFile() ) WriteLobbyFile( st );
		if ( m_joinedLobbyID == lobbyID ) m_joinedCache = st;
	}

	bool RequestLobbyData( uint64 lobbyID )
	{
		LobbyState st;
		bool ok = LoadLobby( lobbyID, st );
		LobbyDataUpdate_t upd;
		memset( &upd, 0, sizeof( upd ) );
		upd.m_ulSteamIDLobby = lobbyID;
		upd.m_ulSteamIDMember = lobbyID;
		upd.m_bSuccess = ok ? 1 : 0;
		QueueCallbackImpl( LobbyDataUpdate_t::k_iCallback, false, &upd, sizeof( upd ) );
		return ok;
	}

	void PollJoinedLobby()
	{
		if ( UseLan() )
		{
			m_lan.PollHostUdpQueries();
			m_lan.PollHostTcp();
			m_lan.PollDiscoveryOffers();
			m_lan.PollClientTcp();

			// Complete pending LAN search once collection window expires
			if ( m_lan.m_searchActive && GetNowMs() >= m_lan.m_searchDeadlineMs )
			{
				m_lan.m_searchActive = false;
				m_lastSearchResults.clear();
				for ( size_t i = 0; i < m_lan.m_discovered.size(); ++i )
				{
					if ( (int)m_lastSearchResults.size() >= m_lan.m_searchMaxResults ) break;
					if ( MatchesFilters( m_lan.m_discovered[i].state,
						m_lan.m_searchStrFilters, m_lan.m_searchNumFilters, m_lan.m_searchMinSlots ) )
					{
						m_lastSearchResults.push_back( m_lan.m_discovered[i].state.lobbyID );
					}
				}
				// In auto mode, merge any local file-based lobbies not already discovered over LAN
				if ( UseFile() )
				{
					std::vector<std::string> files;
					ListAllLobbyFiles( files );
					for ( size_t i = 0; i < files.size(); ++i )
					{
						if ( (int)m_lastSearchResults.size() >= m_lan.m_searchMaxResults ) break;
						LobbyState st;
						if ( !ReadLobbyFile( files[i], st ) ) continue;
						bool dup = false;
						for ( size_t j = 0; j < m_lastSearchResults.size(); ++j )
							if ( m_lastSearchResults[j] == st.lobbyID ) { dup = true; break; }
						if ( !dup && MatchesFilters( st,
							m_lan.m_searchStrFilters, m_lan.m_searchNumFilters, m_lan.m_searchMinSlots ) )
						{
							m_lastSearchResults.push_back( st.lobbyID );
						}
					}
				}
				LobbyMatchList_t ml;
				memset( &ml, 0, sizeof( ml ) );
				ml.m_nLobbiesMatching = (uint32)m_lastSearchResults.size();
				QueueCallResultImpl( m_lan.m_searchCall, LobbyMatchList_t::k_iCallback, &ml, sizeof( ml ) );
			}
		}

		// If LAN-only or currently handled by LAN TCP host/client, skip filesystem polling to avoid duplicate callbacks
		if ( !UseFile() || m_lan.m_isClient || m_lan.m_isHost )
			return;
		if ( m_joinedLobbyID == 0 )
			return;
		LobbyState fresh;
		if ( !ReadLobbyFile( LobbyFilePath( m_joinedLobbyID ), fresh ) )
			return;

		// 1. Detect joined members
		for ( size_t i = 0; i < fresh.members.size(); ++i )
		{
			uint64 m = fresh.members[i];
			bool wasIn = false;
			for ( size_t j = 0; j < m_joinedCache.members.size(); ++j )
				if ( m_joinedCache.members[j] == m ) { wasIn = true; break; }
			if ( !wasIn )
			{
				LobbyChatUpdate_t cu;
				memset( &cu, 0, sizeof( cu ) );
				cu.m_ulSteamIDLobby = m_joinedLobbyID;
				cu.m_ulSteamIDUserChanged = m;
				cu.m_ulSteamIDMakingChange = m;
				cu.m_rgfChatMemberStateChange = k_EChatMemberStateChangeEntered;
				QueueCallbackImpl( LobbyChatUpdate_t::k_iCallback, false, &cu, sizeof( cu ) );
			}
		}
		// 2. Detect left members
		for ( size_t i = 0; i < m_joinedCache.members.size(); ++i )
		{
			uint64 m = m_joinedCache.members[i];
			bool stillIn = false;
			for ( size_t j = 0; j < fresh.members.size(); ++j )
				if ( fresh.members[j] == m ) { stillIn = true; break; }
			if ( !stillIn )
			{
				LobbyChatUpdate_t cu;
				memset( &cu, 0, sizeof( cu ) );
				cu.m_ulSteamIDLobby = m_joinedLobbyID;
				cu.m_ulSteamIDUserChanged = m;
				cu.m_ulSteamIDMakingChange = m;
				cu.m_rgfChatMemberStateChange = k_EChatMemberStateChangeLeft;
				QueueCallbackImpl( LobbyChatUpdate_t::k_iCallback, false, &cu, sizeof( cu ) );
			}
		}
		// 3. Detect metadata updates
		if ( fresh.rev != m_joinedCache.rev )
		{
			LobbyDataUpdate_t upd;
			memset( &upd, 0, sizeof( upd ) );
			upd.m_ulSteamIDLobby = m_joinedLobbyID;
			upd.m_ulSteamIDMember = m_joinedLobbyID;
			upd.m_bSuccess = 1;
			QueueCallbackImpl( LobbyDataUpdate_t::k_iCallback, false, &upd, sizeof( upd ) );
		}
		// 4. Detect game server assignment
		if ( !m_gsNotified && fresh.gsIP != 0 && fresh.gsPort != 0 )
		{
			m_gsNotified = true;
			LobbyGameCreated_t gc;
			memset( &gc, 0, sizeof( gc ) );
			gc.m_ulSteamIDLobby = m_joinedLobbyID;
			gc.m_ulSteamIDGameServer = fresh.gsID;
			gc.m_unIP = fresh.gsIP;
			gc.m_usPort = fresh.gsPort;
			QueueCallbackImpl( LobbyGameCreated_t::k_iCallback, false, &gc, sizeof( gc ) );
		}
		m_joinedCache = fresh;

		// 5. Detect new binary lobby chat messages
		std::vector<LobbyChatRecord> newMsgs;
		ReadLobbyChatSince( m_joinedLobbyID, m_lastSeenChatID, newMsgs );
		for ( size_t i = 0; i < newMsgs.size(); ++i )
		{
			m_lastSeenChatID = newMsgs[i].chatID;
			m_chatCache.push_back( newMsgs[i] );
			if ( m_chatCache.size() > 256 )
				m_chatCache.erase( m_chatCache.begin() );

			LobbyChatMsg_t cm;
			memset( &cm, 0, sizeof( cm ) );
			cm.m_ulSteamIDLobby = m_joinedLobbyID;
			cm.m_ulSteamIDUser = newMsgs[i].senderID;
			cm.m_eChatEntryType = (uint8)k_EChatEntryTypeChatMsg;
			cm.m_iChatID = newMsgs[i].chatID;
			QueueCallbackImpl( LobbyChatMsg_t::k_iCallback, false, &cm, sizeof( cm ) );
		}
	}
};

static COfflineLobbyManager g_OfflineMM;

} // namespace L4D2OfflineMM

#endif // STEAM_MATCHMAKING_L4D2_H
