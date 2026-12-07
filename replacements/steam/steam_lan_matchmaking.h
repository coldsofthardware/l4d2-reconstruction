// Cross-platform LAN-only ISteamMatchmaking009 transport for L4D2 reconstruction.
// Host-authoritative TCP lobby state/membership/binary-chat RPC + UDP TTL=1 subnet
// broadcast discovery (L4D2_LAN_QUERY / L4D2_LAN_OFFER).
//
// Env vars:
//   L4D2_LAN_MM_MODE         = "auto" (default) | "lan_only" | "file_only"
//   L4D2_LAN_MM_PORT         = UDP discovery port (default 27045)
//   L4D2_LAN_MM_TCP_PORT     = TCP lobby port (default 0 = OS ephemeral)
//   L4D2_LAN_BIND_IP         = Optional IPv4 interface to bind
//   L4D2_LAN_BROADCAST_IP    = Optional directed broadcast IPv4 (e.g. 10.200.1.255)
//   L4D2_LAN_QUERY_WINDOW_MS = Discovery collection window in ms (default 250)
//
// Strictly LAN-only: IP_TTL=1, private/link-local/loopback IPv4 source filter,
// strict framing caps, non-blocking sockets, no external daemon.
// C++98 compatible (GCC i386 POSIX + MSVC 2010 Win32).

#ifndef STEAM_LAN_MATCHMAKING_L4D2_H
#define STEAM_LAN_MATCHMAKING_L4D2_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>
#include <string>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
typedef SOCKET l4d2_sock_t;
#define L4D2_INVALID_SOCK INVALID_SOCKET
#define L4D2_CLOSE_SOCK(s) closesocket(s)
typedef int l4d2_socklen_t;
#else
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <errno.h>
#include <unistd.h>
#include <ifaddrs.h>
#include <net/if.h>
typedef int l4d2_sock_t;
#define L4D2_INVALID_SOCK (-1)
#define L4D2_CLOSE_SOCK(s) close(s)
typedef socklen_t l4d2_socklen_t;
#endif

namespace L4D2OfflineMM
{

static const uint32 k_LanQueryMagic   = 0x4C345155u; // "L4QU"
static const uint32 k_LanOfferMagic   = 0x4C344F46u; // "L4OF"
static const uint32 k_LanTcpMagic     = 0x4C345443u; // "L4TC"
static const uint16 k_LanProtoVer     = 1;
static const uint16 k_LanAppID        = 550;
static const uint16 k_LanDefaultPort  = 27045;
static const int    k_LanMaxOfferSize = 1380;
static const uint32 k_LanMaxTcpFrame  = 16384;
static const int    k_LanMaxKVs       = 64;
static const int    k_LanMaxMembers   = 16;
static const int    k_LanMaxMemberKVs = 128;

enum LanTcpMsgType
{
	k_LanMsgJoinReq       = 1,
	k_LanMsgJoinResp      = 2,
	k_LanMsgSnapshot      = 3,
	k_LanMsgMemberEvent   = 4,
	k_LanMsgChatSend      = 5,
	k_LanMsgChatBcast     = 6,
	k_LanMsgSetData       = 7,
	k_LanMsgSetMemberData = 8,
	k_LanMsgSetGameServer = 9,
	k_LanMsgGameCreated   = 10,
	k_LanMsgLeave         = 11,
	k_LanMsgPing          = 12,
	k_LanMsgPong          = 13
};

enum LanMMMode
{
	k_LanModeAuto     = 0,
	k_LanModeLanOnly  = 1,
	k_LanModeFileOnly = 2
};

static LanMMMode GetLanMMMode()
{
	const char *env = getenv( "L4D2_LAN_MM_MODE" );
	if ( env && env[0] )
	{
		if ( strcmp( env, "lan_only" ) == 0 || strcmp( env, "lan" ) == 0 ) return k_LanModeLanOnly;
		if ( strcmp( env, "file_only" ) == 0 || strcmp( env, "file" ) == 0 ) return k_LanModeFileOnly;
		return k_LanModeAuto;
	}
	// Preserve exact legacy file-registry semantics when caller explicitly sets L4D2_STEAM_LOBBIES_DIR
	// without opting into LAN mode.
	const char *dir = getenv( "L4D2_STEAM_LOBBIES_DIR" );
	if ( dir && dir[0] ) return k_LanModeFileOnly;
	return k_LanModeAuto;
}

static uint16 GetLanDiscoveryPort()
{
	const char *env = getenv( "L4D2_LAN_MM_PORT" );
	if ( env && env[0] )
	{
		int p = atoi( env );
		if ( p > 1024 && p < 65535 ) return (uint16)p;
	}
	return k_LanDefaultPort;
}

static uint16 GetLanTcpPort()
{
	const char *env = getenv( "L4D2_LAN_MM_TCP_PORT" );
	if ( env && env[0] )
	{
		int p = atoi( env );
		if ( p > 1024 && p < 65535 ) return (uint16)p;
	}
	return 0;
}

static uint64 GetNowMs()
{
#ifdef _WIN32
	return (uint64)GetTickCount();
#else
	struct timeval tv;
	gettimeofday( &tv, NULL );
	return (uint64)tv.tv_sec * 1000ULL + (uint64)( tv.tv_usec / 1000 );
#endif
}

static bool IsPrivateOrLocalIPv4( uint32 netOrderIP )
{
	uint32 ip = ntohl( netOrderIP );
	uint32 a = ( ip >> 24 ) & 0xFFu;
	uint32 b = ( ip >> 16 ) & 0xFFu;
	if ( a == 10u ) return true;                          // 10.0.0.0/8
	if ( a == 172u && b >= 16u && b <= 31u ) return true; // 172.16.0.0/12
	if ( a == 192u && b == 168u ) return true;            // 192.168.0.0/16
	if ( a == 169u && b == 254u ) return true;            // 169.254.0.0/16 link-local
	if ( a == 127u ) return true;                         // 127.0.0.0/8 loopback
	return false;
}

static bool SetSockNonBlocking( l4d2_sock_t s )
{
#ifdef _WIN32
	u_long nb = 1;
	return ioctlsocket( s, FIONBIO, &nb ) == 0;
#else
	int fl = fcntl( s, F_GETFL, 0 );
	if ( fl < 0 ) return false;
	return fcntl( s, F_SETFL, fl | O_NONBLOCK ) == 0;
#endif
}

static bool SockWouldBlock()
{
#ifdef _WIN32
	int e = WSAGetLastError();
	return ( e == WSAEWOULDBLOCK || e == WSAEINPROGRESS );
#else
	return ( errno == EWOULDBLOCK || errno == EAGAIN || errno == EINPROGRESS );
#endif
}

// Little-endian wire buffer helpers
struct WireWriter
{
	std::vector<unsigned char> buf;

	void PutU8( unsigned char v ) { buf.push_back( v ); }
	void PutU16( uint16 v )
	{
		buf.push_back( (unsigned char)( v & 0xFFu ) );
		buf.push_back( (unsigned char)( ( v >> 8 ) & 0xFFu ) );
	}
	void PutU32( uint32 v )
	{
		for ( int i = 0; i < 4; ++i )
			buf.push_back( (unsigned char)( ( v >> ( i * 8 ) ) & 0xFFu ) );
	}
	void PutU64( uint64 v )
	{
		for ( int i = 0; i < 8; ++i )
			buf.push_back( (unsigned char)( ( v >> ( i * 8 ) ) & 0xFFu ) );
	}
	void PutBytes( const void *p, size_t n )
	{
		if ( n == 0 ) return;
		const unsigned char *b = (const unsigned char *)p;
		buf.insert( buf.end(), b, b + n );
	}
	void PutStr16( const std::string &s )
	{
		uint16 n = ( s.size() > 1024 ) ? 1024 : (uint16)s.size();
		PutU16( n );
		PutBytes( s.data(), n );
	}
};

struct WireReader
{
	const unsigned char *data;
	size_t len;
	size_t pos;

	WireReader( const unsigned char *d, size_t l ) : data( d ), len( l ), pos( 0 ) {}
	size_t Rem() const { return ( pos <= len ) ? ( len - pos ) : 0; }

	bool GetU8( unsigned char &out )
	{
		if ( Rem() < 1 ) return false;
		out = data[pos++];
		return true;
	}
	bool GetU16( uint16 &out )
	{
		if ( Rem() < 2 ) return false;
		out = (uint16)data[pos] | ( (uint16)data[pos + 1] << 8 );
		pos += 2;
		return true;
	}
	bool GetU32( uint32 &out )
	{
		if ( Rem() < 4 ) return false;
		out = (uint32)data[pos]
			| ( (uint32)data[pos + 1] << 8 )
			| ( (uint32)data[pos + 2] << 16 )
			| ( (uint32)data[pos + 3] << 24 );
		pos += 4;
		return true;
	}
	bool GetU64( uint64 &out )
	{
		if ( Rem() < 8 ) return false;
		out = 0;
		for ( int i = 0; i < 8; ++i )
			out |= ( (uint64)data[pos + i] << ( i * 8 ) );
		pos += 8;
		return true;
	}
	bool GetStr16( std::string &out )
	{
		uint16 n = 0;
		if ( !GetU16( n ) || Rem() < n ) return false;
		out.assign( (const char *)( data + pos ), n );
		pos += n;
		return true;
	}
	bool GetBytes( std::vector<unsigned char> &out, size_t n )
	{
		if ( Rem() < n ) return false;
		out.assign( data + pos, data + pos + n );
		pos += n;
		return true;
	}
};

static void SerializeLobbyState( const LobbyState &st, WireWriter &w )
{
	w.PutU64( st.lobbyID );
	w.PutU64( st.ownerID );
	w.PutU32( (uint32)st.lobbyType );
	w.PutU32( (uint32)st.maxMembers );
	w.PutU32( (uint32)st.joinable );
	w.PutU32( st.gsIP );
	w.PutU16( st.gsPort );
	w.PutU64( st.gsID );
	w.PutU64( st.linkedLobbyID );
	w.PutU64( st.rev );

	uint16 nm = (uint16)( ( (int)st.members.size() > k_LanMaxMembers ) ? k_LanMaxMembers : st.members.size() );
	w.PutU16( nm );
	for ( uint16 i = 0; i < nm; ++i ) w.PutU64( st.members[i] );

	uint16 nd = (uint16)( ( (int)st.data.size() > k_LanMaxKVs ) ? k_LanMaxKVs : st.data.size() );
	w.PutU16( nd );
	for ( uint16 i = 0; i < nd; ++i )
	{
		w.PutStr16( st.data[i].key );
		w.PutStr16( st.data[i].val );
	}

	uint16 nmd = (uint16)( ( (int)st.memberData.size() > k_LanMaxMemberKVs ) ? k_LanMaxMemberKVs : st.memberData.size() );
	w.PutU16( nmd );
	for ( uint16 i = 0; i < nmd; ++i )
	{
		w.PutU64( st.memberData[i].steamID );
		w.PutStr16( st.memberData[i].key );
		w.PutStr16( st.memberData[i].val );
	}
}

static bool DeserializeLobbyState( WireReader &r, LobbyState &st )
{
	uint32 ltype = 0, maxm = 0, join = 0;
	if ( !r.GetU64( st.lobbyID ) || !r.GetU64( st.ownerID ) ||
		 !r.GetU32( ltype ) || !r.GetU32( maxm ) || !r.GetU32( join ) ||
		 !r.GetU32( st.gsIP ) || !r.GetU16( st.gsPort ) ||
		 !r.GetU64( st.gsID ) || !r.GetU64( st.linkedLobbyID ) || !r.GetU64( st.rev ) )
		return false;
	st.lobbyType = (int)ltype;
	st.maxMembers = (int)maxm;
	st.joinable = (int)join;

	uint16 nm = 0;
	if ( !r.GetU16( nm ) || nm > k_LanMaxMembers ) return false;
	st.members.clear();
	for ( uint16 i = 0; i < nm; ++i )
	{
		uint64 u = 0;
		if ( !r.GetU64( u ) ) return false;
		st.members.push_back( u );
	}

	uint16 nd = 0;
	if ( !r.GetU16( nd ) || nd > k_LanMaxKVs ) return false;
	st.data.clear();
	for ( uint16 i = 0; i < nd; ++i )
	{
		LobbyKV kv;
		if ( !r.GetStr16( kv.key ) || !r.GetStr16( kv.val ) ) return false;
		st.data.push_back( kv );
	}

	uint16 nmd = 0;
	if ( !r.GetU16( nmd ) || nmd > k_LanMaxMemberKVs ) return false;
	st.memberData.clear();
	for ( uint16 i = 0; i < nmd; ++i )
	{
		LobbyMemberKV mkv;
		if ( !r.GetU64( mkv.steamID ) || !r.GetStr16( mkv.key ) || !r.GetStr16( mkv.val ) ) return false;
		st.memberData.push_back( mkv );
	}
	return true;
}

struct LanDiscoveredEntry
{
	LobbyState state;
	uint32 hostNetIP;
	uint16 hostTcpPort;
	uint64 seenMs;
};

struct LanTcpConn
{
	l4d2_sock_t sock;
	uint64 memberSteamID;
	bool joined;
	uint64 lastActivityMs;
	std::vector<unsigned char> rxBuf;
	std::vector<unsigned char> txBuf;

	LanTcpConn() : sock( L4D2_INVALID_SOCK ), memberSteamID( 0 ), joined( false ), lastActivityMs( 0 ) {}
};

class LanMatchmakingBackend
{
public:
	bool m_wsaInited;
	l4d2_sock_t m_udpListenSock; // bound to discovery port when hosting
	l4d2_sock_t m_udpQuerySock;  // ephemeral UDP socket for RequestLobbyList
	l4d2_sock_t m_tcpListenSock; // host-authoritative TCP listener
	uint16 m_hostTcpPort;

	bool m_isHost;
	LobbyState m_hostState;
	std::vector<LanTcpConn> m_hostPeers;
	uint32 m_nextChatID;
	uint64 m_rateWindowMs;
	int m_rateReplyCount;

	// Client connection to remote host
	bool m_isClient;
	LanTcpConn m_clientConn;
	uint64 m_clientPendingLobbyID;
	uint64 m_clientLocalSteamID;
	SteamAPICall_t m_clientJoinCall;
	bool m_clientJoinSent;
	bool m_clientJoinCompleted;
	bool m_clientConnecting;
	LobbyState m_clientState;

	// Shared chat log for joined lobby (both host and client)
	std::vector<LobbyChatRecord> m_chatLog;

	// Discovery state
	bool m_searchActive;
	SteamAPICall_t m_searchCall;
	uint64 m_searchNonce;
	uint64 m_searchDeadlineMs;
	std::vector<LanDiscoveredEntry> m_discovered;
	std::vector<StringFilter> m_searchStrFilters;
	std::vector<NumFilter> m_searchNumFilters;
	int m_searchMinSlots;
	int m_searchMaxResults;

	LanMatchmakingBackend()
		: m_wsaInited( false ),
		  m_udpListenSock( L4D2_INVALID_SOCK ),
		  m_udpQuerySock( L4D2_INVALID_SOCK ),
		  m_tcpListenSock( L4D2_INVALID_SOCK ),
		  m_hostTcpPort( 0 ),
		  m_isHost( false ),
		  m_nextChatID( 1 ),
		  m_rateWindowMs( 0 ),
		  m_rateReplyCount( 0 ),
		  m_isClient( false ),
		  m_clientPendingLobbyID( 0 ),
		  m_clientLocalSteamID( 0 ),
		  m_clientJoinCall( 0 ),
		  m_clientJoinSent( false ),
		  m_clientJoinCompleted( false ),
		  m_clientConnecting( false ),
		  m_searchActive( false ),
		  m_searchCall( 0 ),
		  m_searchNonce( 1 ),
		  m_searchDeadlineMs( 0 ),
		  m_searchMinSlots( 0 ),
		  m_searchMaxResults( 50 )
	{
	}

	~LanMatchmakingBackend()
	{
		ShutdownHost();
		ShutdownClient();
		if ( m_udpQuerySock != L4D2_INVALID_SOCK )
		{
			L4D2_CLOSE_SOCK( m_udpQuerySock );
			m_udpQuerySock = L4D2_INVALID_SOCK;
		}
	}

	void EnsureNetInit()
	{
#ifdef _WIN32
		if ( !m_wsaInited )
		{
			WSADATA wd;
			if ( WSAStartup( MAKEWORD( 2, 2 ), &wd ) == 0 )
				m_wsaInited = true;
		}
#else
		m_wsaInited = true;
#endif
	}

	uint32 GetBindIPNetOrder() const
	{
		const char *env = getenv( "L4D2_LAN_BIND_IP" );
		if ( env && env[0] )
		{
			uint32 ip = inet_addr( env );
			if ( ip != INADDR_NONE ) return ip;
		}
		return htonl( INADDR_ANY );
	}

	void FramePush( std::vector<unsigned char> &tx, uint16 msgType, const unsigned char *payload, uint32 len )
	{
		if ( len > k_LanMaxTcpFrame ) return;
		WireWriter w;
		w.PutU32( k_LanTcpMagic );
		w.PutU16( msgType );
		w.PutU32( len );
		w.PutBytes( payload, len );
		tx.insert( tx.end(), w.buf.begin(), w.buf.end() );
	}

	void FlushTx( LanTcpConn &c )
	{
		while ( c.sock != L4D2_INVALID_SOCK && !c.txBuf.empty() )
		{
			int n = (int)send( c.sock, (const char *)&c.txBuf[0], (int)c.txBuf.size(),
#ifdef _WIN32
				0
#else
				MSG_NOSIGNAL
#endif
			);
			if ( n > 0 )
			{
				c.txBuf.erase( c.txBuf.begin(), c.txBuf.begin() + n );
				c.lastActivityMs = GetNowMs();
			}
			else
			{
				if ( SockWouldBlock() ) break;
				L4D2_CLOSE_SOCK( c.sock );
				c.sock = L4D2_INVALID_SOCK;
				break;
			}
		}
	}

	bool DrainRx( LanTcpConn &c )
	{
		if ( c.sock == L4D2_INVALID_SOCK ) return false;
		unsigned char tmp[4096];
		for ( int iter = 0; iter < 16; ++iter )
		{
			int n = (int)recv( c.sock, (char *)tmp, sizeof( tmp ), 0 );
			if ( n > 0 )
			{
				if ( c.rxBuf.size() + (size_t)n > (size_t)( k_LanMaxTcpFrame * 4 ) )
				{
					L4D2_CLOSE_SOCK( c.sock );
					c.sock = L4D2_INVALID_SOCK;
					return false;
				}
				c.rxBuf.insert( c.rxBuf.end(), tmp, tmp + n );
				c.lastActivityMs = GetNowMs();
			}
			else if ( n == 0 )
			{
				L4D2_CLOSE_SOCK( c.sock );
				c.sock = L4D2_INVALID_SOCK;
				return false;
			}
			else
			{
				if ( SockWouldBlock() ) break;
				L4D2_CLOSE_SOCK( c.sock );
				c.sock = L4D2_INVALID_SOCK;
				return false;
			}
		}
		return true;
	}

	bool PopFrame( LanTcpConn &c, uint16 &msgType, std::vector<unsigned char> &payload )
	{
		if ( c.rxBuf.size() < 10 ) return false;
		WireReader hdr( &c.rxBuf[0], 10 );
		uint32 magic = 0, plen = 0;
		hdr.GetU32( magic );
		hdr.GetU16( msgType );
		hdr.GetU32( plen );
		if ( magic != k_LanTcpMagic || plen > k_LanMaxTcpFrame )
		{
			L4D2_CLOSE_SOCK( c.sock );
			c.sock = L4D2_INVALID_SOCK;
			c.rxBuf.clear();
			return false;
		}
		if ( c.rxBuf.size() < 10 + (size_t)plen ) return false;
		payload.assign( c.rxBuf.begin() + 10, c.rxBuf.begin() + 10 + plen );
		c.rxBuf.erase( c.rxBuf.begin(), c.rxBuf.begin() + 10 + plen );
		return true;
	}

	void ShutdownHost()
	{
		for ( size_t i = 0; i < m_hostPeers.size(); ++i )
		{
			if ( m_hostPeers[i].sock != L4D2_INVALID_SOCK )
				L4D2_CLOSE_SOCK( m_hostPeers[i].sock );
		}
		m_hostPeers.clear();
		if ( m_tcpListenSock != L4D2_INVALID_SOCK )
		{
			L4D2_CLOSE_SOCK( m_tcpListenSock );
			m_tcpListenSock = L4D2_INVALID_SOCK;
		}
		if ( m_udpListenSock != L4D2_INVALID_SOCK )
		{
			L4D2_CLOSE_SOCK( m_udpListenSock );
			m_udpListenSock = L4D2_INVALID_SOCK;
		}
		m_hostTcpPort = 0;
		m_isHost = false;
		m_hostState = LobbyState();
	}

	void ShutdownClient()
	{
		if ( m_clientConn.sock != L4D2_INVALID_SOCK )
		{
			L4D2_CLOSE_SOCK( m_clientConn.sock );
			m_clientConn.sock = L4D2_INVALID_SOCK;
		}
		m_clientConn = LanTcpConn();
		m_isClient = false;
		m_clientPendingLobbyID = 0;
		m_clientJoinCall = 0;
		m_clientJoinSent = false;
		m_clientJoinCompleted = false;
		m_clientConnecting = false;
		m_clientState = LobbyState();
	}

	bool StartHostListeners()
	{
		EnsureNetInit();

		// 1. TCP listener
		m_tcpListenSock = socket( AF_INET, SOCK_STREAM, IPPROTO_TCP );
		if ( m_tcpListenSock == L4D2_INVALID_SOCK ) return false;
		int one = 1;
		setsockopt( m_tcpListenSock, SOL_SOCKET, SO_REUSEADDR, (const char *)&one, sizeof( one ) );
		SetSockNonBlocking( m_tcpListenSock );

		struct sockaddr_in taddr;
		memset( &taddr, 0, sizeof( taddr ) );
		taddr.sin_family = AF_INET;
		taddr.sin_addr.s_addr = GetBindIPNetOrder();
		taddr.sin_port = htons( GetLanTcpPort() );
		if ( bind( m_tcpListenSock, (struct sockaddr *)&taddr, sizeof( taddr ) ) != 0 )
		{
			L4D2_CLOSE_SOCK( m_tcpListenSock );
			m_tcpListenSock = L4D2_INVALID_SOCK;
			return false;
		}
		if ( listen( m_tcpListenSock, 16 ) != 0 )
		{
			L4D2_CLOSE_SOCK( m_tcpListenSock );
			m_tcpListenSock = L4D2_INVALID_SOCK;
			return false;
		}
		l4d2_socklen_t alen = sizeof( taddr );
		if ( getsockname( m_tcpListenSock, (struct sockaddr *)&taddr, &alen ) == 0 )
			m_hostTcpPort = ntohs( taddr.sin_port );

		// 2. UDP discovery listener (TTL=1)
		m_udpListenSock = socket( AF_INET, SOCK_DGRAM, IPPROTO_UDP );
		if ( m_udpListenSock != L4D2_INVALID_SOCK )
		{
			setsockopt( m_udpListenSock, SOL_SOCKET, SO_REUSEADDR, (const char *)&one, sizeof( one ) );
#ifdef SO_REUSEPORT
			setsockopt( m_udpListenSock, SOL_SOCKET, SO_REUSEPORT, (const char *)&one, sizeof( one ) );
#endif
			int ttl = 1;
			setsockopt( m_udpListenSock, IPPROTO_IP, IP_TTL, (const char *)&ttl, sizeof( ttl ) );
			SetSockNonBlocking( m_udpListenSock );

			struct sockaddr_in uaddr;
			memset( &uaddr, 0, sizeof( uaddr ) );
			uaddr.sin_family = AF_INET;
			uaddr.sin_addr.s_addr = htonl( INADDR_ANY );
			uaddr.sin_port = htons( GetLanDiscoveryPort() );
			if ( bind( m_udpListenSock, (struct sockaddr *)&uaddr, sizeof( uaddr ) ) != 0 )
			{
				L4D2_CLOSE_SOCK( m_udpListenSock );
				m_udpListenSock = L4D2_INVALID_SOCK;
			}
		}
		return true;
	}

	bool CreateHostLobby( const LobbyState &st )
	{
		ShutdownHost();
		ShutdownClient();
		m_chatLog.clear();
		m_nextChatID = 1;
		m_hostState = st;
		if ( !StartHostListeners() ) return false;
		m_isHost = true;
		return true;
	}

	void BroadcastHostSnapshot()
	{
		if ( !m_isHost ) return;
		WireWriter w;
		SerializeLobbyState( m_hostState, w );
		for ( size_t i = 0; i < m_hostPeers.size(); ++i )
		{
			if ( m_hostPeers[i].joined && m_hostPeers[i].sock != L4D2_INVALID_SOCK )
			{
				FramePush( m_hostPeers[i].txBuf, k_LanMsgSnapshot, &w.buf[0], (uint32)w.buf.size() );
				FlushTx( m_hostPeers[i] );
			}
		}
	}

	void BroadcastHostMemberEvent( uint64 changedID, uint64 makerID, uint32 stateChange )
	{
		WireWriter w;
		w.PutU64( m_hostState.lobbyID );
		w.PutU64( changedID );
		w.PutU64( makerID );
		w.PutU32( stateChange );
		for ( size_t i = 0; i < m_hostPeers.size(); ++i )
		{
			if ( m_hostPeers[i].joined && m_hostPeers[i].sock != L4D2_INVALID_SOCK )
			{
				FramePush( m_hostPeers[i].txBuf, k_LanMsgMemberEvent, &w.buf[0], (uint32)w.buf.size() );
				FlushTx( m_hostPeers[i] );
			}
		}
	}

	void BroadcastHostChat( uint64 senderID, const unsigned char *body, uint32 len )
	{
		if ( len > (uint32)k_MaxChatPayload ) len = (uint32)k_MaxChatPayload;
		LobbyChatRecord rec;
		rec.chatID = m_nextChatID++;
		rec.senderID = senderID;
		rec.payload.assign( body, body + len );
		m_chatLog.push_back( rec );

		// Local host callback
		LobbyChatMsg_t cb;
		memset( &cb, 0, sizeof( cb ) );
		cb.m_ulSteamIDLobby = m_hostState.lobbyID;
		cb.m_ulSteamIDUser = senderID;
		cb.m_eChatEntryType = (uint8)k_EChatEntryTypeChatMsg;
		cb.m_iChatID = rec.chatID;
		QueueCallbackImpl( LobbyChatMsg_t::k_iCallback, false, &cb, sizeof( cb ) );

		// Fan-out to all joined peers (including sender)
		WireWriter w;
		w.PutU32( rec.chatID );
		w.PutU64( senderID );
		w.PutU32( len );
		w.PutBytes( body, len );
		for ( size_t i = 0; i < m_hostPeers.size(); ++i )
		{
			if ( m_hostPeers[i].joined && m_hostPeers[i].sock != L4D2_INVALID_SOCK )
			{
				FramePush( m_hostPeers[i].txBuf, k_LanMsgChatBcast, &w.buf[0], (uint32)w.buf.size() );
				FlushTx( m_hostPeers[i] );
			}
		}
	}

	void BroadcastHostGameCreated( uint32 ip, uint16 port, uint64 gsID )
	{
		WireWriter w;
		w.PutU64( m_hostState.lobbyID );
		w.PutU64( gsID );
		w.PutU32( ip );
		w.PutU16( port );
		for ( size_t i = 0; i < m_hostPeers.size(); ++i )
		{
			if ( m_hostPeers[i].joined && m_hostPeers[i].sock != L4D2_INVALID_SOCK )
			{
				FramePush( m_hostPeers[i].txBuf, k_LanMsgGameCreated, &w.buf[0], (uint32)w.buf.size() );
				FlushTx( m_hostPeers[i] );
			}
		}
	}

	void SendDiscoveryBroadcasts( uint64 nonce )
	{
		EnsureNetInit();
		if ( m_udpQuerySock == L4D2_INVALID_SOCK )
		{
			m_udpQuerySock = socket( AF_INET, SOCK_DGRAM, IPPROTO_UDP );
			if ( m_udpQuerySock == L4D2_INVALID_SOCK ) return;
			int one = 1;
			int ttl = 1;
			setsockopt( m_udpQuerySock, SOL_SOCKET, SO_BROADCAST, (const char *)&one, sizeof( one ) );
			setsockopt( m_udpQuerySock, IPPROTO_IP, IP_TTL, (const char *)&ttl, sizeof( ttl ) );
			SetSockNonBlocking( m_udpQuerySock );

			struct sockaddr_in baddr;
			memset( &baddr, 0, sizeof( baddr ) );
			baddr.sin_family = AF_INET;
			baddr.sin_addr.s_addr = GetBindIPNetOrder();
			baddr.sin_port = 0; // ephemeral client port
			bind( m_udpQuerySock, (struct sockaddr *)&baddr, sizeof( baddr ) );
		}

		WireWriter w;
		w.PutU32( k_LanQueryMagic );
		w.PutU16( k_LanProtoVer );
		w.PutU16( k_LanAppID );
		w.PutU64( nonce );

		uint16 port = GetLanDiscoveryPort();
		std::vector<uint32> targets;

		const char *bcastEnv = getenv( "L4D2_LAN_BROADCAST_IP" );
		if ( bcastEnv && bcastEnv[0] )
		{
			uint32 ip = inet_addr( bcastEnv );
			if ( ip != INADDR_NONE ) targets.push_back( ip );
		}
		else
		{
			targets.push_back( htonl( INADDR_BROADCAST ) ); // 255.255.255.255
#ifdef _WIN32
			INTERFACE_INFO ifList[32];
			DWORD bytesRet = 0;
			if ( WSAIoctl( m_udpQuerySock, SIO_GET_INTERFACE_LIST, NULL, 0,
				ifList, sizeof( ifList ), &bytesRet, NULL, NULL ) == 0 )
			{
				int nIf = (int)( bytesRet / sizeof( INTERFACE_INFO ) );
				for ( int i = 0; i < nIf; ++i )
				{
					u_long fl = ifList[i].iiFlags;
					if ( !( fl & IFF_UP ) || ( fl & IFF_LOOPBACK ) ) continue;
					if ( ifList[i].iiAddress.AddressIn.sin_family != AF_INET ) continue;
					uint32 ip   = ifList[i].iiAddress.AddressIn.sin_addr.s_addr;
					uint32 mask = ifList[i].iiNetmask.AddressIn.sin_addr.s_addr;
					uint32 bip  = ( ip & mask ) | ( ~mask );
					if ( bip != 0 && bip != htonl( INADDR_BROADCAST ) )
						targets.push_back( bip );
				}
			}
#else
			struct ifaddrs *ifap = NULL;
			if ( getifaddrs( &ifap ) == 0 && ifap )
			{
				for ( struct ifaddrs *ifa = ifap; ifa != NULL; ifa = ifa->ifa_next )
				{
					if ( !ifa->ifa_addr || ifa->ifa_addr->sa_family != AF_INET ) continue;
					if ( !( ifa->ifa_flags & IFF_UP ) ) continue;
					if ( ( ifa->ifa_flags & IFF_BROADCAST ) && ifa->ifa_broadaddr )
					{
						uint32 bip = ( (struct sockaddr_in *)ifa->ifa_broadaddr )->sin_addr.s_addr;
						if ( bip != 0 ) targets.push_back( bip );
					}
				}
				freeifaddrs( ifap );
			}
#endif
		}

		for ( size_t i = 0; i < targets.size(); ++i )
		{
			struct sockaddr_in dst;
			memset( &dst, 0, sizeof( dst ) );
			dst.sin_family = AF_INET;
			dst.sin_addr.s_addr = targets[i];
			dst.sin_port = htons( port );
			sendto( m_udpQuerySock, (const char *)&w.buf[0], (int)w.buf.size(), 0,
				(struct sockaddr *)&dst, sizeof( dst ) );
		}
	}

	void StartSearch( SteamAPICall_t hCall,
		const std::vector<StringFilter> &sFilters,
		const std::vector<NumFilter> &nFilters,
		int minSlots, int maxResults )
	{
		m_searchActive = true;
		m_searchCall = hCall;
		m_searchNonce++;
		m_searchStrFilters = sFilters;
		m_searchNumFilters = nFilters;
		m_searchMinSlots = minSlots;
		m_searchMaxResults = maxResults;

		uint64 winMs = 250;
		const char *env = getenv( "L4D2_LAN_QUERY_WINDOW_MS" );
		if ( env && env[0] )
		{
			int v = atoi( env );
			if ( v >= 20 && v <= 5000 ) winMs = (uint64)v;
		}
		m_searchDeadlineMs = GetNowMs() + winMs;

		// Keep entries fresh for this query
		m_discovered.clear();
		SendDiscoveryBroadcasts( m_searchNonce );
	}

	void PollHostUdpQueries()
	{
		if ( !m_isHost || m_udpListenSock == L4D2_INVALID_SOCK ) return;
		if ( m_hostState.lobbyType < (int)k_ELobbyTypePublic || !m_hostState.joinable ) return;

		unsigned char buf[256];
		for ( int iter = 0; iter < 16; ++iter )
		{
			struct sockaddr_in src;
			l4d2_socklen_t slen = sizeof( src );
			int n = (int)recvfrom( m_udpListenSock, (char *)buf, sizeof( buf ), 0,
				(struct sockaddr *)&src, &slen );
			if ( n <= 0 ) break;
			if ( n < 16 ) continue;
			if ( !IsPrivateOrLocalIPv4( src.sin_addr.s_addr ) ) continue;

			WireReader r( buf, (size_t)n );
			uint32 magic = 0;
			uint16 ver = 0, app = 0;
			uint64 nonce = 0;
			if ( !r.GetU32( magic ) || !r.GetU16( ver ) || !r.GetU16( app ) || !r.GetU64( nonce ) )
				continue;
			if ( magic != k_LanQueryMagic || ver != k_LanProtoVer || app != k_LanAppID )
				continue;

			// Rate-limit replies to 30/sec
			uint64 now = GetNowMs();
			if ( now - m_rateWindowMs >= 1000 )
			{
				m_rateWindowMs = now;
				m_rateReplyCount = 0;
			}
			if ( m_rateReplyCount >= 30 ) continue;
			m_rateReplyCount++;

			// Build bounded L4D2_LAN_OFFER (<= k_LanMaxOfferSize)
			WireWriter w;
			w.PutU32( k_LanOfferMagic );
			w.PutU16( k_LanProtoVer );
			w.PutU16( m_hostTcpPort );
			w.PutU64( nonce );
			w.PutU64( m_hostState.lobbyID );
			w.PutU64( m_hostState.ownerID );
			w.PutU32( (uint32)m_hostState.lobbyType );
			w.PutU32( (uint32)m_hostState.maxMembers );
			w.PutU32( (uint32)m_hostState.members.size() );
			w.PutU32( (uint32)m_hostState.joinable );
			w.PutU32( m_hostState.gsIP );
			w.PutU16( m_hostState.gsPort );
			size_t kvCountPos = w.buf.size();
			w.PutU16( 0 ); // placeholder kvCount
			w.PutU64( m_hostState.gsID );
			w.PutU64( m_hostState.rev );

			uint16 included = 0;
			for ( size_t i = 0; i < m_hostState.data.size() && included < k_LanMaxKVs; ++i )
			{
				size_t need = 4 + m_hostState.data[i].key.size() + m_hostState.data[i].val.size();
				if ( (int)( w.buf.size() + need ) > k_LanMaxOfferSize ) break;
				w.PutStr16( m_hostState.data[i].key );
				w.PutStr16( m_hostState.data[i].val );
				included++;
			}
			w.buf[kvCountPos]     = (unsigned char)( included & 0xFFu );
			w.buf[kvCountPos + 1] = (unsigned char)( ( included >> 8 ) & 0xFFu );

			sendto( m_udpListenSock, (const char *)&w.buf[0], (int)w.buf.size(), 0,
				(struct sockaddr *)&src, slen );
		}
	}

	void PollDiscoveryOffers()
	{
		if ( m_udpQuerySock == L4D2_INVALID_SOCK ) return;
		unsigned char buf[1600];
		for ( int iter = 0; iter < 32; ++iter )
		{
			struct sockaddr_in src;
			l4d2_socklen_t slen = sizeof( src );
			int n = (int)recvfrom( m_udpQuerySock, (char *)buf, sizeof( buf ), 0,
				(struct sockaddr *)&src, &slen );
			if ( n <= 0 ) break;
			if ( n < 56 ) continue;
			if ( !IsPrivateOrLocalIPv4( src.sin_addr.s_addr ) ) continue;

			WireReader r( buf, (size_t)n );
			uint32 magic = 0;
			uint16 ver = 0, tcpPort = 0, kvCount = 0;
			uint64 nonce = 0;
			LobbyState st;
			uint32 ltype = 0, maxm = 0, memcnt = 0, join = 0;
			if ( !r.GetU32( magic ) || !r.GetU16( ver ) || !r.GetU16( tcpPort ) ||
				 !r.GetU64( nonce ) || !r.GetU64( st.lobbyID ) || !r.GetU64( st.ownerID ) ||
				 !r.GetU32( ltype ) || !r.GetU32( maxm ) || !r.GetU32( memcnt ) || !r.GetU32( join ) ||
				 !r.GetU32( st.gsIP ) || !r.GetU16( st.gsPort ) || !r.GetU16( kvCount ) ||
				 !r.GetU64( st.gsID ) || !r.GetU64( st.rev ) )
				continue;
			if ( magic != k_LanOfferMagic || ver != k_LanProtoVer || tcpPort == 0 || st.lobbyID == 0 )
				continue;
			if ( kvCount > k_LanMaxKVs ) continue;

			st.lobbyType = (int)ltype;
			st.maxMembers = (int)maxm;
			st.joinable = (int)join;
			st.members.clear();
			if ( memcnt > (uint32)k_LanMaxMembers ) memcnt = (uint32)k_LanMaxMembers;
			for ( uint32 m = 0; m < memcnt; ++m )
				st.members.push_back( ( m == 0 ) ? st.ownerID : ( st.ownerID + m ) );

			bool kvOk = true;
			for ( uint16 k = 0; k < kvCount; ++k )
			{
				LobbyKV kv;
				if ( !r.GetStr16( kv.key ) || !r.GetStr16( kv.val ) ) { kvOk = false; break; }
				st.data.push_back( kv );
			}
			if ( !kvOk ) continue;

			// Upsert into m_discovered
			bool found = false;
			for ( size_t i = 0; i < m_discovered.size(); ++i )
			{
				if ( m_discovered[i].state.lobbyID == st.lobbyID )
				{
					m_discovered[i].state = st;
					m_discovered[i].hostNetIP = src.sin_addr.s_addr;
					m_discovered[i].hostTcpPort = tcpPort;
					m_discovered[i].seenMs = GetNowMs();
					found = true;
					break;
				}
			}
			if ( !found )
			{
				LanDiscoveredEntry e;
				e.state = st;
				e.hostNetIP = src.sin_addr.s_addr;
				e.hostTcpPort = tcpPort;
				e.seenMs = GetNowMs();
				m_discovered.push_back( e );
			}
		}
	}

	bool FindDiscovered( uint64 lobbyID, LanDiscoveredEntry &out ) const
	{
		for ( size_t i = 0; i < m_discovered.size(); ++i )
		{
			if ( m_discovered[i].state.lobbyID == lobbyID )
			{
				out = m_discovered[i];
				return true;
			}
		}
		return false;
	}

	bool StartClientJoin( uint64 lobbyID, uint64 localSteamID, SteamAPICall_t hCall )
	{
		LanDiscoveredEntry entry;
		if ( !FindDiscovered( lobbyID, entry ) ) return false;

		ShutdownClient();
		EnsureNetInit();
		m_chatLog.clear();

		l4d2_sock_t s = socket( AF_INET, SOCK_STREAM, IPPROTO_TCP );
		if ( s == L4D2_INVALID_SOCK ) return false;
		int one = 1;
		setsockopt( s, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof( one ) );
		SetSockNonBlocking( s );

		struct sockaddr_in dst;
		memset( &dst, 0, sizeof( dst ) );
		dst.sin_family = AF_INET;
		dst.sin_addr.s_addr = entry.hostNetIP;
		dst.sin_port = htons( entry.hostTcpPort );
		int rc = connect( s, (struct sockaddr *)&dst, sizeof( dst ) );
		if ( rc != 0 && !SockWouldBlock() )
		{
			L4D2_CLOSE_SOCK( s );
			return false;
		}

		m_isClient = true;
		m_clientConn = LanTcpConn();
		m_clientConn.sock = s;
		m_clientConn.memberSteamID = localSteamID;
		m_clientConn.lastActivityMs = GetNowMs();
		m_clientPendingLobbyID = lobbyID;
		m_clientLocalSteamID = localSteamID;
		m_clientJoinCall = hCall;
		m_clientJoinSent = false;
		m_clientJoinCompleted = false;
		m_clientConnecting = ( rc != 0 );

		WireWriter w;
		w.PutU64( localSteamID );
		FramePush( m_clientConn.txBuf, k_LanMsgJoinReq, &w.buf[0], (uint32)w.buf.size() );
		if ( !m_clientConnecting ) FlushTx( m_clientConn );
		return true;
	}

	void PollHostTcp()
	{
		if ( !m_isHost || m_tcpListenSock == L4D2_INVALID_SOCK ) return;

		// Accept new TCP connections
		for ( int iter = 0; iter < 8; ++iter )
		{
			struct sockaddr_in cli;
			l4d2_socklen_t clen = sizeof( cli );
			l4d2_sock_t s = accept( m_tcpListenSock, (struct sockaddr *)&cli, &clen );
			if ( s == L4D2_INVALID_SOCK ) break;
			if ( !IsPrivateOrLocalIPv4( cli.sin_addr.s_addr ) || (int)m_hostPeers.size() >= k_LanMaxMembers * 2 )
			{
				L4D2_CLOSE_SOCK( s );
				continue;
			}
			int one = 1;
			setsockopt( s, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof( one ) );
			SetSockNonBlocking( s );
			LanTcpConn c;
			c.sock = s;
			c.lastActivityMs = GetNowMs();
			m_hostPeers.push_back( c );
		}

		// Process existing peers
		for ( size_t i = 0; i < m_hostPeers.size(); )
		{
			LanTcpConn &p = m_hostPeers[i];
			FlushTx( p );
			bool alive = DrainRx( p );

			// Always drain any complete buffered frames (e.g. MSG_LEAVE received right before FIN)
			uint16 mtype = 0;
			std::vector<unsigned char> pay;
			while ( PopFrame( p, mtype, pay ) )
			{
				HandleHostPeerMsg( p, mtype, pay );
			}
			if ( alive && p.sock != L4D2_INVALID_SOCK ) FlushTx( p );

			if ( !alive || p.sock == L4D2_INVALID_SOCK )
			{
				if ( p.joined && p.memberSteamID != 0 )
				{
					RemoveMemberFromHost( p.memberSteamID, k_EChatMemberStateChangeDisconnected );
				}
				m_hostPeers.erase( m_hostPeers.begin() + i );
			}
			else
			{
				++i;
			}
		}
	}

	void RemoveMemberFromHost( uint64 steamID, uint32 stateChange )
	{
		bool removed = false;
		for ( size_t i = 0; i < m_hostState.members.size(); ++i )
		{
			if ( m_hostState.members[i] == steamID )
			{
				m_hostState.members.erase( m_hostState.members.begin() + i );
				removed = true;
				break;
			}
		}
		if ( !removed ) return;
		m_hostState.rev++;

		// Notify local host
		LobbyChatUpdate_t cu;
		memset( &cu, 0, sizeof( cu ) );
		cu.m_ulSteamIDLobby = m_hostState.lobbyID;
		cu.m_ulSteamIDUserChanged = steamID;
		cu.m_ulSteamIDMakingChange = steamID;
		cu.m_rgfChatMemberStateChange = stateChange;
		QueueCallbackImpl( LobbyChatUpdate_t::k_iCallback, false, &cu, sizeof( cu ) );

		BroadcastHostMemberEvent( steamID, steamID, stateChange );
		BroadcastHostSnapshot();
	}

	void HandleHostPeerMsg( LanTcpConn &p, uint16 mtype, const std::vector<unsigned char> &pay )
	{
		WireReader r( pay.empty() ? NULL : &pay[0], pay.size() );
		if ( mtype == k_LanMsgJoinReq )
		{
			uint64 sid = 0;
			if ( !r.GetU64( sid ) || sid == 0 ) return;
			bool already = false;
			for ( size_t i = 0; i < m_hostState.members.size(); ++i )
				if ( m_hostState.members[i] == sid ) already = true;

			uint32 resp = k_EChatRoomEnterResponseSuccess;
			if ( !m_hostState.joinable && !already ) resp = k_EChatRoomEnterResponseNotAllowed;
			else if ( !already && (int)m_hostState.members.size() >= m_hostState.maxMembers ) resp = k_EChatRoomEnterResponseFull;
			else
			{
				if ( !already )
				{
					m_hostState.members.push_back( sid );
					m_hostState.rev++;
				}
				p.memberSteamID = sid;
				p.joined = true;
			}

			WireWriter w;
			w.PutU32( resp );
			w.PutU64( m_hostState.lobbyID );
			if ( resp == k_EChatRoomEnterResponseSuccess )
				SerializeLobbyState( m_hostState, w );
			FramePush( p.txBuf, k_LanMsgJoinResp, &w.buf[0], (uint32)w.buf.size() );
			FlushTx( p );

			if ( resp == k_EChatRoomEnterResponseSuccess && !already )
			{
				LobbyChatUpdate_t cu;
				memset( &cu, 0, sizeof( cu ) );
				cu.m_ulSteamIDLobby = m_hostState.lobbyID;
				cu.m_ulSteamIDUserChanged = sid;
				cu.m_ulSteamIDMakingChange = sid;
				cu.m_rgfChatMemberStateChange = k_EChatMemberStateChangeEntered;
				QueueCallbackImpl( LobbyChatUpdate_t::k_iCallback, false, &cu, sizeof( cu ) );

				BroadcastHostMemberEvent( sid, sid, k_EChatMemberStateChangeEntered );
				BroadcastHostSnapshot();
			}
		}
		else if ( mtype == k_LanMsgChatSend && p.joined )
		{
			uint64 sender = 0;
			uint32 blen = 0;
			if ( !r.GetU64( sender ) || !r.GetU32( blen ) || blen > (uint32)k_MaxChatPayload ) return;
			std::vector<unsigned char> body;
			if ( !r.GetBytes( body, blen ) ) return;
			BroadcastHostChat( p.memberSteamID, body.empty() ? NULL : &body[0], blen );
		}
		else if ( mtype == k_LanMsgSetData && p.joined )
		{
			unsigned char isDel = 0;
			std::string k, v;
			if ( !r.GetU8( isDel ) || !r.GetStr16( k ) || !r.GetStr16( v ) ) return;
			if ( isDel )
			{
				for ( size_t i = 0; i < m_hostState.data.size(); ++i )
					if ( m_hostState.data[i].key == k ) { m_hostState.data.erase( m_hostState.data.begin() + i ); break; }
			}
			else
			{
				bool upd = false;
				for ( size_t i = 0; i < m_hostState.data.size(); ++i )
					if ( m_hostState.data[i].key == k ) { m_hostState.data[i].val = v; upd = true; break; }
				if ( !upd && (int)m_hostState.data.size() < k_LanMaxKVs )
				{
					LobbyKV kv; kv.key = k; kv.val = v;
					m_hostState.data.push_back( kv );
				}
			}
			m_hostState.rev++;
			LobbyDataUpdate_t du;
			memset( &du, 0, sizeof( du ) );
			du.m_ulSteamIDLobby = m_hostState.lobbyID;
			du.m_ulSteamIDMember = m_hostState.lobbyID;
			du.m_bSuccess = 1;
			QueueCallbackImpl( LobbyDataUpdate_t::k_iCallback, false, &du, sizeof( du ) );
			BroadcastHostSnapshot();
		}
		else if ( mtype == k_LanMsgSetMemberData && p.joined )
		{
			uint64 mid = 0;
			std::string k, v;
			if ( !r.GetU64( mid ) || !r.GetStr16( k ) || !r.GetStr16( v ) ) return;
			bool upd = false;
			for ( size_t i = 0; i < m_hostState.memberData.size(); ++i )
			{
				if ( m_hostState.memberData[i].steamID == p.memberSteamID && m_hostState.memberData[i].key == k )
				{
					m_hostState.memberData[i].val = v;
					upd = true;
					break;
				}
			}
			if ( !upd && (int)m_hostState.memberData.size() < k_LanMaxMemberKVs )
			{
				LobbyMemberKV mkv; mkv.steamID = p.memberSteamID; mkv.key = k; mkv.val = v;
				m_hostState.memberData.push_back( mkv );
			}
			m_hostState.rev++;
			LobbyDataUpdate_t du;
			memset( &du, 0, sizeof( du ) );
			du.m_ulSteamIDLobby = m_hostState.lobbyID;
			du.m_ulSteamIDMember = p.memberSteamID;
			du.m_bSuccess = 1;
			QueueCallbackImpl( LobbyDataUpdate_t::k_iCallback, false, &du, sizeof( du ) );
			BroadcastHostSnapshot();
		}
		else if ( mtype == k_LanMsgLeave && p.joined )
		{
			uint64 sid = p.memberSteamID;
			p.joined = false;
			L4D2_CLOSE_SOCK( p.sock );
			p.sock = L4D2_INVALID_SOCK;
			RemoveMemberFromHost( sid, k_EChatMemberStateChangeLeft );
		}
	}

	void PollClientTcp()
	{
		if ( !m_isClient || m_clientConn.sock == L4D2_INVALID_SOCK ) return;
		if ( m_clientConnecting )
		{
			fd_set wfds, efds;
			FD_ZERO( &wfds );
			FD_ZERO( &efds );
			FD_SET( m_clientConn.sock, &wfds );
			FD_SET( m_clientConn.sock, &efds );
			struct timeval tv;
			tv.tv_sec = 0;
			tv.tv_usec = 0;
			int sel = select( (int)m_clientConn.sock + 1, NULL, &wfds, &efds, &tv );
			if ( sel == 0 ) return; // Still completing non-blocking TCP handshake
			int soErr = 0;
			l4d2_socklen_t soLen = sizeof( soErr );
			if ( sel < 0 || FD_ISSET( m_clientConn.sock, &efds ) ||
				 getsockopt( m_clientConn.sock, SOL_SOCKET, SO_ERROR, (char *)&soErr, &soLen ) != 0 || soErr != 0 )
			{
				L4D2_CLOSE_SOCK( m_clientConn.sock );
				m_clientConn.sock = L4D2_INVALID_SOCK;
				m_clientConnecting = false;
			}
			else
			{
				m_clientConnecting = false;
			}
		}
		bool alive = ( m_clientConn.sock != L4D2_INVALID_SOCK );
		if ( alive )
		{
			FlushTx( m_clientConn );
			alive = DrainRx( m_clientConn );
		}

		uint16 mtype = 0;
		std::vector<unsigned char> pay;
		while ( alive && PopFrame( m_clientConn, mtype, pay ) )
		{
			HandleClientMsg( mtype, pay );
			if ( m_clientConn.sock == L4D2_INVALID_SOCK ) alive = false;
		}
		if ( alive ) FlushTx( m_clientConn );

		if ( !alive || m_clientConn.sock == L4D2_INVALID_SOCK )
		{
			if ( !m_clientJoinCompleted && m_clientJoinCall != 0 )
			{
				LobbyEnter_t entered;
				memset( &entered, 0, sizeof( entered ) );
				entered.m_ulSteamIDLobby = m_clientPendingLobbyID;
				entered.m_EChatRoomEnterResponse = k_EChatRoomEnterResponseError;
				QueueCallResultImpl( m_clientJoinCall, LobbyEnter_t::k_iCallback, &entered, sizeof( entered ) );
				QueueCallbackImpl( LobbyEnter_t::k_iCallback, false, &entered, sizeof( entered ) );
				m_clientJoinCompleted = true;
			}
			ShutdownClient();
		}
	}

	void HandleClientMsg( uint16 mtype, const std::vector<unsigned char> &pay )
	{
		WireReader r( pay.empty() ? NULL : &pay[0], pay.size() );
		if ( mtype == k_LanMsgJoinResp )
		{
			uint32 resp = k_EChatRoomEnterResponseError;
			uint64 lid = 0;
			if ( !r.GetU32( resp ) || !r.GetU64( lid ) ) return;
			if ( resp == k_EChatRoomEnterResponseSuccess )
			{
				LobbyState st;
				if ( DeserializeLobbyState( r, st ) )
				{
					m_clientState = st;
					m_clientConn.joined = true;
				}
			}
			LobbyEnter_t entered;
			memset( &entered, 0, sizeof( entered ) );
			entered.m_ulSteamIDLobby = lid;
			entered.m_EChatRoomEnterResponse = resp;
			if ( m_clientJoinCall != 0 )
				QueueCallResultImpl( m_clientJoinCall, LobbyEnter_t::k_iCallback, &entered, sizeof( entered ) );
			QueueCallbackImpl( LobbyEnter_t::k_iCallback, false, &entered, sizeof( entered ) );
			m_clientJoinCompleted = true;
		}
		else if ( mtype == k_LanMsgSnapshot )
		{
			LobbyState st;
			if ( !DeserializeLobbyState( r, st ) ) return;
			m_clientState = st;
			LobbyDataUpdate_t du;
			memset( &du, 0, sizeof( du ) );
			du.m_ulSteamIDLobby = st.lobbyID;
			du.m_ulSteamIDMember = st.lobbyID;
			du.m_bSuccess = 1;
			QueueCallbackImpl( LobbyDataUpdate_t::k_iCallback, false, &du, sizeof( du ) );
		}
		else if ( mtype == k_LanMsgMemberEvent )
		{
			uint64 lid = 0, chg = 0, mak = 0;
			uint32 sc = 0;
			if ( !r.GetU64( lid ) || !r.GetU64( chg ) || !r.GetU64( mak ) || !r.GetU32( sc ) ) return;
			LobbyChatUpdate_t cu;
			memset( &cu, 0, sizeof( cu ) );
			cu.m_ulSteamIDLobby = lid;
			cu.m_ulSteamIDUserChanged = chg;
			cu.m_ulSteamIDMakingChange = mak;
			cu.m_rgfChatMemberStateChange = sc;
			QueueCallbackImpl( LobbyChatUpdate_t::k_iCallback, false, &cu, sizeof( cu ) );
		}
		else if ( mtype == k_LanMsgChatBcast )
		{
			uint32 cid = 0, blen = 0;
			uint64 sender = 0;
			if ( !r.GetU32( cid ) || !r.GetU64( sender ) || !r.GetU32( blen ) || blen > (uint32)k_MaxChatPayload ) return;
			std::vector<unsigned char> body;
			if ( !r.GetBytes( body, blen ) ) return;
			LobbyChatRecord rec;
			rec.chatID = cid;
			rec.senderID = sender;
			rec.payload = body;
			m_chatLog.push_back( rec );

			LobbyChatMsg_t cb;
			memset( &cb, 0, sizeof( cb ) );
			cb.m_ulSteamIDLobby = m_clientState.lobbyID;
			cb.m_ulSteamIDUser = sender;
			cb.m_eChatEntryType = (uint8)k_EChatEntryTypeChatMsg;
			cb.m_iChatID = cid;
			QueueCallbackImpl( LobbyChatMsg_t::k_iCallback, false, &cb, sizeof( cb ) );
		}
		else if ( mtype == k_LanMsgGameCreated )
		{
			uint64 lid = 0, gsID = 0;
			uint32 ip = 0;
			uint16 port = 0;
			if ( !r.GetU64( lid ) || !r.GetU64( gsID ) || !r.GetU32( ip ) || !r.GetU16( port ) ) return;
			m_clientState.gsIP = ip;
			m_clientState.gsPort = port;
			m_clientState.gsID = gsID;
			LobbyGameCreated_t gc;
			memset( &gc, 0, sizeof( gc ) );
			gc.m_ulSteamIDLobby = lid;
			gc.m_ulSteamIDGameServer = gsID;
			gc.m_unIP = ip;
			gc.m_usPort = port;
			QueueCallbackImpl( LobbyGameCreated_t::k_iCallback, false, &gc, sizeof( gc ) );
		}
	}

	void SendClientChat( uint64 senderID, const void *body, int cubBody )
	{
		if ( !m_isClient || m_clientConn.sock == L4D2_INVALID_SOCK ) return;
		uint32 len = ( cubBody > k_MaxChatPayload ) ? (uint32)k_MaxChatPayload : (uint32)( cubBody < 0 ? 0 : cubBody );
		WireWriter w;
		w.PutU64( senderID );
		w.PutU32( len );
		w.PutBytes( body, len );
		FramePush( m_clientConn.txBuf, k_LanMsgChatSend, &w.buf[0], (uint32)w.buf.size() );
		FlushTx( m_clientConn );
	}

	void SendClientSetData( bool isDelete, const char *key, const char *val )
	{
		if ( !m_isClient || m_clientConn.sock == L4D2_INVALID_SOCK || !key ) return;
		WireWriter w;
		w.PutU8( isDelete ? 1 : 0 );
		w.PutStr16( key );
		w.PutStr16( val ? val : "" );
		FramePush( m_clientConn.txBuf, k_LanMsgSetData, &w.buf[0], (uint32)w.buf.size() );
		FlushTx( m_clientConn );
	}

	void SendClientSetMemberData( uint64 localSteamID, const char *key, const char *val )
	{
		if ( !m_isClient || m_clientConn.sock == L4D2_INVALID_SOCK || !key ) return;
		WireWriter w;
		w.PutU64( localSteamID );
		w.PutStr16( key );
		w.PutStr16( val ? val : "" );
		FramePush( m_clientConn.txBuf, k_LanMsgSetMemberData, &w.buf[0], (uint32)w.buf.size() );
		FlushTx( m_clientConn );
	}

	void SendClientLeave( uint64 localSteamID )
	{
		if ( !m_isClient ) return;
		if ( m_clientConn.sock != L4D2_INVALID_SOCK )
		{
			WireWriter w;
			w.PutU64( localSteamID );
			FramePush( m_clientConn.txBuf, k_LanMsgLeave, &w.buf[0], (uint32)w.buf.size() );
			FlushTx( m_clientConn );
		}
		ShutdownClient();
	}

	int GetChatEntry( int iChatID, CSteamID *pSteamIDUser, void *pvData, int cubData, EChatEntryType *peType )
	{
		for ( size_t i = 0; i < m_chatLog.size(); ++i )
		{
			if ( (int)m_chatLog[i].chatID == iChatID )
			{
				if ( pSteamIDUser ) *pSteamIDUser = CSteamID( m_chatLog[i].senderID );
				if ( peType ) *peType = k_EChatEntryTypeChatMsg;
				int sz = (int)m_chatLog[i].payload.size();
				if ( pvData && cubData > 0 && sz > 0 )
				{
					int copyLen = ( sz < cubData ) ? sz : cubData;
					memcpy( pvData, &m_chatLog[i].payload[0], copyLen );
					return copyLen;
				}
				return sz;
			}
		}
		return 0;
	}
};

} // namespace L4D2OfflineMM

#endif // STEAM_LAN_MATCHMAKING_L4D2_H
