// Offline UDP transport for ISteamNetworking005 (slots 0-7 P2P + slots 8-21 legacy sockets).
// Ported from coldsofthardware/portal2-reconstruction commit 90d8634 (channel-7 framing)
// for MSVC 2010 (C++03 / Win32).
//
// Wire format: [sender steamid u64 LE][channel u8][payload]
//   - Channels 0..6: P2P packets (SendP2PPacket / ReadP2PPacket)
//   - Channel 7:     Legacy socket frames ('S','N','1', type, dest, source, virtual_port, payload)
//                    type 1=CONNECT, 2=ACK, 3=DATA, 4=CLOSE
//
// Same-host peer discovery: writes "127.0.0.1 <port>" to <peers_dir>/<steamid>.
// Cross-host override: L4D2_STEAM_PEERS or STEAM_FAKE_PEERS="id=ip:port,id=ip:port".
// Caveats: reliability is flattened to UDP datagrams; channel 7 is reserved for socket
// control/data; direct IP/Port CreateConnectionSocket fails closed (returns 0).

#pragma once

#include "steam_platform_compat.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <deque>
#include <vector>

#ifdef _WIN32
#pragma comment(lib, "ws2_32.lib")
#endif

namespace L4D2Net
{

static const unsigned short k_BasePort = 43800;
static const int k_MaxChannels = 8;
static const int k_MaxPacket = 1200;

struct P2PPacket
{
	uint64 from;
	std::vector<unsigned char> data;
};

struct ListenSocket
{
	SNetListenSocket_t handle;
	int virtualPort;
	uint32 ip;
	uint16 port;
	bool allowRelay;
};

struct LogicalSocket
{
	SNetSocket_t handle;
	uint64 peer;
	int virtualPort;
	SNetSocket_t peerSocket;
	SNetListenSocket_t listenHandle;
	int state; // 1=Connected, 10=Initiated, 22=Broken/Timeout, 24=RemoteDisconnected
	bool outgoing;
	int timeoutSec;
	DWORD createdTick;
	DWORD lastConnectTick;
	std::deque< std::vector<unsigned char> > inbox;
};

struct RetryItem
{
	uint64 peer;
	SNetSocket_t handle;
	int vport;
};

struct CloseInfo
{
	uint64 peer;
	SNetSocket_t dest;
	SNetSocket_t src;
	int vport;
};

struct Transport
{
	SOCKET sock;
	uint16 port;
	volatile LONG running;
	bool wsaReady;
	CRITICAL_SECTION lock;
	bool lockInit;
#ifdef _WIN32
	HANDLE recvThread;
	HANDLE connThread;
#else
	pthread_t recvThread;
	pthread_t connThread;
#endif

	std::deque<P2PPacket> p2pQueues[k_MaxChannels];
	std::vector<ListenSocket> listens;
	std::vector<LogicalSocket> sockets;
	uint32 nextListen;
	uint32 nextSocket;

	Transport()
		: sock( INVALID_SOCKET )
		, port( 0 )
		, running( 0 )
		, wsaReady( false )
		, lockInit( false )
#ifdef _WIN32
		, recvThread( NULL )
		, connThread( NULL )
#else
		, recvThread( 0 )
		, connThread( 0 )
#endif
		, nextListen( 0x80000001u )
		, nextSocket( 1u )
	{
	}

	static Transport &Get()
	{
		static Transport inst;
		return inst;
	}

	void EnsureLock()
	{
		if ( !lockInit )
		{
			InitializeCriticalSection( &lock );
			lockInit = true;
		}
	}

	static void GetPeersDir( char *out, size_t outSize )
	{
		DWORD n = GetEnvironmentVariableA( "L4D2_STEAM_PEERS_DIR", out, (DWORD)outSize );
		if ( n == 0 || n >= outSize )
		{
#ifdef _WIN32
			_snprintf( out, outSize - 1, "steam_fake_network\\peers" );
#else
			_snprintf( out, outSize - 1, "steam_fake_network/peers" );
#endif
			out[outSize - 1] = 0;
		}
	}

	static void EnsurePeersDir()
	{
		char dir[MAX_PATH];
		GetPeersDir( dir, sizeof( dir ) );
		// Create parent + leaf directories if missing.
		for ( char *p = dir; *p; ++p )
		{
			if ( *p == '\\' || *p == '/' )
			{
				char saved = *p;
				*p = 0;
				if ( dir[0] )
					CreateDirectoryA( dir, NULL );
				*p = saved;
			}
		}
		CreateDirectoryA( dir, NULL );
	}

	void PublishEndpoint()
	{
		EnsurePeersDir();
		char dir[MAX_PATH];
		char path[MAX_PATH];
		GetPeersDir( dir, sizeof( dir ) );
		unsigned long long myId = (unsigned long long)GetLocalSteamID().ConvertToUint64();
#ifdef _WIN32
		_snprintf( path, sizeof( path ) - 1, "%s\\%llu", dir, myId );
#else
		_snprintf( path, sizeof( path ) - 1, "%s/%llu", dir, myId );
#endif
		path[sizeof( path ) - 1] = 0;
		FILE *f = fopen( path, "w" );
		if ( f )
		{
			fprintf( f, "127.0.0.1 %u\n", (unsigned)port );
			fclose( f );
		}
	}

	bool EndpointFor( uint64 peer, sockaddr_in &out )
	{
		memset( &out, 0, sizeof( out ) );
		char needle[40];
		_snprintf( needle, sizeof( needle ) - 1, "%llu=", (unsigned long long)peer );
		needle[sizeof( needle ) - 1] = 0;

		char envBuf[1024];
		DWORD en = GetEnvironmentVariableA( "L4D2_STEAM_PEERS", envBuf, sizeof( envBuf ) );
		if ( en == 0 || en >= sizeof( envBuf ) )
			en = GetEnvironmentVariableA( "STEAM_FAKE_PEERS", envBuf, sizeof( envBuf ) );
		if ( en > 0 && en < sizeof( envBuf ) )
		{
			const char *hit = strstr( envBuf, needle );
			if ( hit )
			{
				hit += strlen( needle );
				const char *colon = strchr( hit, ':' );
				if ( colon && ( colon - hit ) < 60 )
				{
					char ipBuf[64];
					memcpy( ipBuf, hit, colon - hit );
					ipBuf[colon - hit] = 0;
					out.sin_family = AF_INET;
					out.sin_addr.s_addr = inet_addr( ipBuf );
					out.sin_port = htons( (unsigned short)atoi( colon + 1 ) );
					return out.sin_port != 0;
				}
			}
		}

		char dir[MAX_PATH];
		char path[MAX_PATH];
		GetPeersDir( dir, sizeof( dir ) );
#ifdef _WIN32
		_snprintf( path, sizeof( path ) - 1, "%s\\%llu", dir, (unsigned long long)peer );
#else
		_snprintf( path, sizeof( path ) - 1, "%s/%llu", dir, (unsigned long long)peer );
#endif
		path[sizeof( path ) - 1] = 0;
		FILE *f = fopen( path, "r" );
		if ( !f )
			return false;
		char ipBuf[64] = { 0 };
		unsigned p = 0;
		bool ok = ( fscanf( f, "%63s %u", ipBuf, &p ) == 2 && p > 0 && p <= 65535 );
		fclose( f );
		if ( !ok )
			return false;
		out.sin_family = AF_INET;
		out.sin_addr.s_addr = inet_addr( ipBuf );
		out.sin_port = htons( (unsigned short)p );
		return true;
	}

	static uint32 ReadU32( const unsigned char *p )
	{
		return (uint32)p[0] | ( (uint32)p[1] << 8 ) | ( (uint32)p[2] << 16 ) | ( (uint32)p[3] << 24 );
	}

	static void WriteU32( unsigned char *p, uint32 v )
	{
		p[0] = (unsigned char)( v & 0xFF );
		p[1] = (unsigned char)( ( v >> 8 ) & 0xFF );
		p[2] = (unsigned char)( ( v >> 16 ) & 0xFF );
		p[3] = (unsigned char)( ( v >> 24 ) & 0xFF );
	}

	static void PostSocketStatus( SNetSocket_t hSocket, SNetListenSocket_t hListen, uint64 peer, int state )
	{
		SocketStatusCallback_t ev;
		memset( &ev, 0, sizeof( ev ) );
		ev.m_hSocket = hSocket;
		ev.m_hListenSocket = hListen;
		ev.m_steamIDRemote = CSteamID( peer );
		ev.m_eSNetSocketState = state;
		QueueCallbackImpl( SocketStatusCallback_t::k_iCallback, false, &ev, sizeof( ev ) );
		QueueCallbackImpl( SocketStatusCallback_t::k_iCallback, true, &ev, sizeof( ev ) );
	}

	bool EnsureStarted()
	{
		EnsureLock();
		EnterCriticalSection( &lock );
		if ( sock != INVALID_SOCKET )
		{
			LeaveCriticalSection( &lock );
			return true;
		}
#ifdef _WIN32
		if ( !wsaReady )
		{
			WSADATA wsa;
			if ( WSAStartup( MAKEWORD( 2, 2 ), &wsa ) != 0 )
			{
				LeaveCriticalSection( &lock );
				return false;
			}
			wsaReady = true;
		}
#else
		wsaReady = true;
#endif
		SOCKET s = socket( AF_INET, SOCK_DGRAM, IPPROTO_UDP );
		if ( s == INVALID_SOCKET )
		{
			LeaveCriticalSection( &lock );
			return false;
		}
#ifdef _WIN32
		DWORD rcvTimeout = 100;
		setsockopt( s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&rcvTimeout, sizeof( rcvTimeout ) );
#else
		struct timeval rcvTimeout;
		rcvTimeout.tv_sec = 0;
		rcvTimeout.tv_usec = 100000;
		setsockopt( s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&rcvTimeout, sizeof( rcvTimeout ) );
#endif

		bool bound = false;
		for ( unsigned short cand = k_BasePort; cand < k_BasePort + 64; ++cand )
		{
			sockaddr_in addr;
			memset( &addr, 0, sizeof( addr ) );
			addr.sin_family = AF_INET;
			addr.sin_addr.s_addr = htonl( INADDR_ANY );
			addr.sin_port = htons( cand );
			if ( bind( s, (sockaddr *)&addr, sizeof( addr ) ) == 0 )
			{
				port = cand;
				bound = true;
				break;
			}
		}
		if ( !bound )
		{
			sockaddr_in addr;
			memset( &addr, 0, sizeof( addr ) );
			addr.sin_family = AF_INET;
			addr.sin_addr.s_addr = htonl( INADDR_ANY );
			addr.sin_port = 0;
			if ( bind( s, (sockaddr *)&addr, sizeof( addr ) ) == 0 )
			{
#ifdef _WIN32
				int len = sizeof( addr );
#else
				socklen_t len = sizeof( addr );
#endif
				if ( getsockname( s, (sockaddr *)&addr, &len ) == 0 )
				{
					port = ntohs( addr.sin_port );
					bound = true;
				}
			}
		}
		if ( !bound )
		{
			closesocket( s );
			LeaveCriticalSection( &lock );
			return false;
		}

		sock = s;
		InterlockedExchange( &running, 1 );
		PublishEndpoint();
#ifdef _WIN32
		recvThread = CreateThread( NULL, 0, &Transport::RecvThreadProc, this, 0, NULL );
		connThread = CreateThread( NULL, 0, &Transport::ConnThreadProc, this, 0, NULL );
#else
		pthread_create( &recvThread, NULL, &Transport::RecvThreadProcPosix, this );
		pthread_create( &connThread, NULL, &Transport::ConnThreadProcPosix, this );
#endif
		LeaveCriticalSection( &lock );
		return true;
	}

	bool SendRawChannel( uint64 peer, unsigned char channel, const void *data, uint32 size )
	{
		if ( !EnsureStarted() )
			return false;
		sockaddr_in ep;
		if ( !EndpointFor( peer, ep ) )
			return false;
		std::vector<unsigned char> frame( 9 + size );
		uint64 myId = GetLocalSteamID().ConvertToUint64();
		memcpy( &frame[0], &myId, 8 );
		frame[8] = channel;
		if ( data && size > 0 )
			memcpy( &frame[9], data, size );
		int sent = sendto( sock, (const char *)&frame[0], (int)frame.size(), 0, (sockaddr *)&ep, sizeof( ep ) );
		return sent == (int)frame.size();
	}

	bool SendSocketFrame( uint64 peer, unsigned char type, SNetSocket_t dest, SNetSocket_t source,
	                      int virtualPort, const void *data = NULL, uint32 size = 0 )
	{
		std::vector<unsigned char> buf( 16 + size );
		buf[0] = 'S';
		buf[1] = 'N';
		buf[2] = '1';
		buf[3] = type;
		WriteU32( &buf[4], (uint32)dest );
		WriteU32( &buf[8], (uint32)source );
		WriteU32( &buf[12], (uint32)virtualPort );
		if ( data && size > 0 )
			memcpy( &buf[16], data, size );
		return SendRawChannel( peer, 7, &buf[0], (uint32)buf.size() );
	}

	void ProcessSocketPacket( uint64 sender, const unsigned char *data, size_t size )
	{
		if ( size < 16 || data[0] != 'S' || data[1] != 'N' || data[2] != '1' )
			return;
		unsigned char type = data[3];
		uint32 dest = ReadU32( data + 4 );
		uint32 source = ReadU32( data + 8 );
		int vport = (int)ReadU32( data + 12 );

		bool sendAck = false;
		SNetSocket_t ackDest = 0;
		SNetSocket_t ackSource = 0;
		int ackPort = 0;

		EnterCriticalSection( &lock );
		if ( type == 1 ) // CONNECT
		{
			int existingIdx = -1;
			for ( size_t i = 0; i < sockets.size(); ++i )
			{
				if ( !sockets[i].outgoing && sockets[i].peer == sender &&
				     sockets[i].peerSocket == source && sockets[i].virtualPort == vport )
				{
					existingIdx = (int)i;
					break;
				}
			}
			if ( existingIdx >= 0 )
			{
				sendAck = true;
				ackDest = source;
				ackSource = sockets[existingIdx].handle;
				ackPort = sockets[existingIdx].virtualPort;
			}
			else
			{
				SNetListenSocket_t matchedListen = 0;
				for ( size_t i = 0; i < listens.size(); ++i )
				{
					if ( listens[i].virtualPort == vport )
					{
						matchedListen = listens[i].handle;
						break;
					}
				}
				if ( matchedListen != 0 )
				{
					LogicalSocket ls;
					ls.handle = nextSocket++;
					ls.peer = sender;
					ls.virtualPort = vport;
					ls.peerSocket = source;
					ls.listenHandle = matchedListen;
					ls.state = k_ESNetSocketStateConnected;
					ls.outgoing = false;
					ls.timeoutSec = 0;
					ls.createdTick = GetTickCount();
					ls.lastConnectTick = ls.createdTick;
					sockets.push_back( ls );
					PostSocketStatus( ls.handle, matchedListen, sender, k_ESNetSocketStateConnected );
					sendAck = true;
					ackDest = source;
					ackSource = ls.handle;
					ackPort = vport;
				}
			}
		}
		else if ( type == 2 ) // ACK
		{
			for ( size_t i = 0; i < sockets.size(); ++i )
			{
				if ( sockets[i].handle == dest && sockets[i].outgoing && sockets[i].peer == sender )
				{
					bool fresh = ( sockets[i].state != k_ESNetSocketStateConnected );
					sockets[i].peerSocket = source;
					sockets[i].state = k_ESNetSocketStateConnected;
					if ( fresh )
						PostSocketStatus( dest, 0, sender, k_ESNetSocketStateConnected );
					break;
				}
			}
		}
		else if ( type == 3 ) // DATA
		{
			for ( size_t i = 0; i < sockets.size(); ++i )
			{
				if ( sockets[i].handle == dest && sockets[i].peer == sender &&
				     sockets[i].peerSocket == source && sockets[i].state == k_ESNetSocketStateConnected )
				{
					if ( size > 16 )
					{
						std::vector<unsigned char> payload( data + 16, data + size );
						sockets[i].inbox.push_back( payload );
					}
					break;
				}
			}
		}
		else if ( type == 4 ) // CLOSE
		{
			for ( size_t i = 0; i < sockets.size(); ++i )
			{
				if ( sockets[i].handle == dest && sockets[i].peer == sender &&
				     sockets[i].state == k_ESNetSocketStateConnected )
				{
					sockets[i].state = k_ESNetSocketStateRemoteEndDisconnected;
					PostSocketStatus( dest, sockets[i].listenHandle, sender, k_ESNetSocketStateRemoteEndDisconnected );
					break;
				}
			}
		}
		LeaveCriticalSection( &lock );

		if ( sendAck )
			SendSocketFrame( sender, 2, ackDest, ackSource, ackPort );
	}

#ifndef _WIN32
	static void *RecvThreadProcPosix( void *param ) { RecvThreadProc( param ); return NULL; }
	static void *ConnThreadProcPosix( void *param ) { ConnThreadProc( param ); return NULL; }
#endif

	static DWORD WINAPI RecvThreadProc( LPVOID param )
	{
		Transport *self = (Transport *)param;
		unsigned char buf[4096];
		while ( self->running )
		{
			sockaddr_in from;
#ifdef _WIN32
			int fromLen = sizeof( from );
#else
			socklen_t fromLen = sizeof( from );
#endif
			int n = recvfrom( self->sock, (char *)buf, sizeof( buf ), 0, (sockaddr *)&from, &fromLen );
			if ( n <= 9 )
				continue;
			uint64 sender = 0;
			memcpy( &sender, buf, 8 );
			unsigned char channel = buf[8];
			if ( channel == 7 )
			{
				self->ProcessSocketPacket( sender, buf + 9, (size_t)( n - 9 ) );
			}
			else if ( channel < k_MaxChannels )
			{
				P2PPacket pkt;
				pkt.from = sender;
				pkt.data.assign( buf + 9, buf + n );
				EnterCriticalSection( &self->lock );
				self->p2pQueues[channel].push_back( pkt );
				LeaveCriticalSection( &self->lock );
			}
		}
		return 0;
	}

	static DWORD WINAPI ConnThreadProc( LPVOID param )
	{
		Transport *self = (Transport *)param;
		while ( self->running )
		{
			Sleep( 100 );
			std::vector<RetryItem> retries;
			EnterCriticalSection( &self->lock );
			DWORD now = GetTickCount();
			for ( size_t i = 0; i < self->sockets.size(); ++i )
			{
				LogicalSocket &s = self->sockets[i];
				if ( !s.outgoing || s.state == k_ESNetSocketStateConnected || s.state >= 21 )
					continue;
				DWORD ageSec = ( now - s.createdTick ) / 1000;
				if ( s.timeoutSec > 0 && (int)ageSec >= s.timeoutSec )
				{
					s.state = k_ESNetSocketStateConnectionBroken;
					PostSocketStatus( s.handle, 0, s.peer, k_ESNetSocketStateConnectionBroken );
					continue;
				}
				if ( ( now - s.lastConnectTick ) >= 250 )
				{
					s.lastConnectTick = now;
					RetryItem r;
					r.peer = s.peer;
					r.handle = s.handle;
					r.vport = s.virtualPort;
					retries.push_back( r );
				}
			}
			LeaveCriticalSection( &self->lock );

			for ( size_t i = 0; i < retries.size(); ++i )
				self->SendSocketFrame( retries[i].peer, 1, 0, retries[i].handle, retries[i].vport );
		}
		return 0;
	}

	// --- Public P2P (slots 0-7) ---
	bool SendP2P( CSteamID remote, const void *data, uint32 size, int channel )
	{
		if ( !data || size == 0 || size > (uint32)k_MaxPacket || channel < 0 || channel >= 7 )
			return false;
		return SendRawChannel( remote.ConvertToUint64(), (unsigned char)channel, data, size );
	}

	bool IsP2PAvailable( uint32 *pcubMsgSize, int channel )
	{
		if ( channel < 0 || channel >= 7 )
			return false;
		EnsureLock();
		EnterCriticalSection( &lock );
		bool avail = !p2pQueues[channel].empty();
		if ( avail && pcubMsgSize )
			*pcubMsgSize = (uint32)p2pQueues[channel].front().data.size();
		else if ( pcubMsgSize )
			*pcubMsgSize = 0;
		LeaveCriticalSection( &lock );
		return avail;
	}

	bool ReadP2P( void *dest, uint32 cubDest, uint32 *pcubMsgSize, CSteamID *pSteamIDRemote, int channel )
	{
		if ( channel < 0 || channel >= 7 )
			return false;
		EnsureLock();
		EnterCriticalSection( &lock );
		if ( p2pQueues[channel].empty() )
		{
			if ( pcubMsgSize ) *pcubMsgSize = 0;
			LeaveCriticalSection( &lock );
			return false;
		}
		P2PPacket pkt = p2pQueues[channel].front();
		p2pQueues[channel].pop_front();
		LeaveCriticalSection( &lock );

		uint32 n = (uint32)pkt.data.size();
		uint32 copyLen = ( n < cubDest ) ? n : cubDest;
		if ( dest && copyLen > 0 )
			memcpy( dest, &pkt.data[0], copyLen );
		if ( pcubMsgSize ) *pcubMsgSize = n;
		if ( pSteamIDRemote ) *pSteamIDRemote = CSteamID( pkt.from );
		return true;
	}

	bool GetP2PSessionState( CSteamID remote, P2PSessionState_t *pState )
	{
		if ( !pState ) return false;
		memset( pState, 0, sizeof( *pState ) );
		sockaddr_in ep;
		if ( EndpointFor( remote.ConvertToUint64(), ep ) )
		{
			pState->m_bConnectionActive = 1;
			pState->m_nRemoteIP = ntohl( ep.sin_addr.s_addr );
			pState->m_nRemotePort = ntohs( ep.sin_port );
			return true;
		}
		return false;
	}

	// --- Public Legacy Socket API (slots 8-21) ---
	SNetListenSocket_t CreateListen( int vport, uint32 nIP, uint16 nPort, bool bRelay )
	{
		if ( !EnsureStarted() )
			return 0;
		EnterCriticalSection( &lock );
		ListenSocket l;
		l.handle = nextListen++;
		l.virtualPort = vport;
		l.ip = nIP ? nIP : 0x7F000001u;
		l.port = nPort ? nPort : port;
		l.allowRelay = bRelay;
		listens.push_back( l );
		LeaveCriticalSection( &lock );
		return l.handle;
	}

	SNetSocket_t CreateP2PConn( CSteamID target, int vport, int timeoutSec, bool )
	{
		if ( !EnsureStarted() )
			return 0;
		EnterCriticalSection( &lock );
		LogicalSocket s;
		s.handle = nextSocket++;
		s.peer = target.ConvertToUint64();
		s.virtualPort = vport;
		s.peerSocket = 0;
		s.listenHandle = 0;
		s.state = k_ESNetSocketStateInitiated;
		s.outgoing = true;
		s.timeoutSec = ( timeoutSec > 0 ) ? timeoutSec : 15;
		s.createdTick = GetTickCount();
		s.lastConnectTick = s.createdTick;
		sockets.push_back( s );
		LeaveCriticalSection( &lock );

		SendSocketFrame( s.peer, 1, 0, s.handle, vport );
		return s.handle;
	}

	bool DestroySock( SNetSocket_t hSocket, bool bNotify )
	{
		EnsureLock();
		bool notify = false;
		uint64 peer = 0;
		SNetSocket_t peerSock = 0;
		int vport = 0;
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].handle == hSocket )
			{
				if ( bNotify && sockets[i].state == k_ESNetSocketStateConnected && sockets[i].peerSocket != 0 )
				{
					notify = true;
					peer = sockets[i].peer;
					peerSock = sockets[i].peerSocket;
					vport = sockets[i].virtualPort;
				}
				sockets.erase( sockets.begin() + i );
				LeaveCriticalSection( &lock );
				if ( notify )
					SendSocketFrame( peer, 4, peerSock, hSocket, vport );
				return true;
			}
		}
		LeaveCriticalSection( &lock );
		return false;
	}

	bool DestroyListen( SNetListenSocket_t hListen, bool bNotify )
	{
		EnsureLock();
		std::vector<CloseInfo> closes;
		bool found = false;
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < listens.size(); ++i )
		{
			if ( listens[i].handle == hListen )
			{
				listens.erase( listens.begin() + i );
				found = true;
				break;
			}
		}
		for ( size_t i = 0; i < sockets.size(); )
		{
			if ( sockets[i].listenHandle == hListen )
			{
				if ( bNotify && sockets[i].state == k_ESNetSocketStateConnected && sockets[i].peerSocket != 0 )
				{
					CloseInfo c;
					c.peer = sockets[i].peer;
					c.dest = sockets[i].peerSocket;
					c.src = sockets[i].handle;
					c.vport = sockets[i].virtualPort;
					closes.push_back( c );
				}
				sockets.erase( sockets.begin() + i );
			}
			else
			{
				++i;
			}
		}
		LeaveCriticalSection( &lock );
		for ( size_t i = 0; i < closes.size(); ++i )
			SendSocketFrame( closes[i].peer, 4, closes[i].dest, closes[i].src, closes[i].vport );
		return found;
	}

	bool SendData( SNetSocket_t hSocket, void *pubData, uint32 cubData )
	{
		if ( !pubData || cubData == 0 || cubData > (uint32)k_MaxPacket )
			return false;
		EnsureLock();
		uint64 peer = 0;
		SNetSocket_t peerSock = 0;
		int vport = 0;
		EnterCriticalSection( &lock );
		bool ok = false;
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].handle == hSocket && sockets[i].state == k_ESNetSocketStateConnected && sockets[i].peerSocket != 0 )
			{
				peer = sockets[i].peer;
				peerSock = sockets[i].peerSocket;
				vport = sockets[i].virtualPort;
				ok = true;
				break;
			}
		}
		LeaveCriticalSection( &lock );
		if ( !ok ) return false;
		return SendSocketFrame( peer, 3, peerSock, hSocket, vport, pubData, cubData );
	}

	bool IsDataAvailOnSock( SNetSocket_t hSocket, uint32 *pcubMsgSize )
	{
		EnsureLock();
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].handle == hSocket && !sockets[i].inbox.empty() )
			{
				if ( pcubMsgSize ) *pcubMsgSize = (uint32)sockets[i].inbox.front().size();
				LeaveCriticalSection( &lock );
				return true;
			}
		}
		if ( pcubMsgSize ) *pcubMsgSize = 0;
		LeaveCriticalSection( &lock );
		return false;
	}

	bool RetrieveFromSock( SNetSocket_t hSocket, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize )
	{
		EnsureLock();
		std::vector<unsigned char> pkt;
		EnterCriticalSection( &lock );
		bool found = false;
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].handle == hSocket && !sockets[i].inbox.empty() )
			{
				pkt = sockets[i].inbox.front();
				sockets[i].inbox.pop_front();
				found = true;
				break;
			}
		}
		LeaveCriticalSection( &lock );
		if ( !found )
		{
			if ( pcubMsgSize ) *pcubMsgSize = 0;
			return false;
		}
		uint32 n = (uint32)pkt.size();
		uint32 copyLen = ( n < cubDest ) ? n : cubDest;
		if ( pubDest && copyLen > 0 )
			memcpy( pubDest, &pkt[0], copyLen );
		if ( pcubMsgSize ) *pcubMsgSize = n;
		return true;
	}

	bool IsDataAvailListen( SNetListenSocket_t hListen, uint32 *pcubMsgSize, SNetSocket_t *phSocket )
	{
		EnsureLock();
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].listenHandle == hListen && !sockets[i].inbox.empty() )
			{
				if ( pcubMsgSize ) *pcubMsgSize = (uint32)sockets[i].inbox.front().size();
				if ( phSocket ) *phSocket = sockets[i].handle;
				LeaveCriticalSection( &lock );
				return true;
			}
		}
		if ( pcubMsgSize ) *pcubMsgSize = 0;
		if ( phSocket ) *phSocket = 0;
		LeaveCriticalSection( &lock );
		return false;
	}

	bool RetrieveFromListen( SNetListenSocket_t hListen, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize, SNetSocket_t *phSocket )
	{
		SNetSocket_t h = 0;
		if ( !IsDataAvailListen( hListen, NULL, &h ) )
		{
			if ( pcubMsgSize ) *pcubMsgSize = 0;
			if ( phSocket ) *phSocket = 0;
			return false;
		}
		if ( !RetrieveFromSock( h, pubDest, cubDest, pcubMsgSize ) )
			return false;
		if ( phSocket ) *phSocket = h;
		return true;
	}

	bool GetSockInfo( SNetSocket_t hSocket, CSteamID *pSteamIDRemote, int *peSocketStatus, uint32 *punIPRemote, uint16 *punPortRemote )
	{
		EnsureLock();
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].handle == hSocket )
			{
				uint64 peer = sockets[i].peer;
				int st = sockets[i].state;
				LeaveCriticalSection( &lock );
				if ( pSteamIDRemote ) *pSteamIDRemote = CSteamID( peer );
				if ( peSocketStatus ) *peSocketStatus = st;
				sockaddr_in ep;
				bool haveEp = EndpointFor( peer, ep );
				if ( punIPRemote ) *punIPRemote = haveEp ? ntohl( ep.sin_addr.s_addr ) : 0;
				if ( punPortRemote ) *punPortRemote = haveEp ? ntohs( ep.sin_port ) : 0;
				return true;
			}
		}
		LeaveCriticalSection( &lock );
		return false;
	}

	bool GetListenInfo( SNetListenSocket_t hListen, uint32 *pnIP, uint16 *pnPort )
	{
		EnsureLock();
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < listens.size(); ++i )
		{
			if ( listens[i].handle == hListen )
			{
				if ( pnIP ) *pnIP = listens[i].ip;
				if ( pnPort ) *pnPort = listens[i].port;
				LeaveCriticalSection( &lock );
				return true;
			}
		}
		LeaveCriticalSection( &lock );
		return false;
	}

	ESNetSocketConnectionType GetConnType( SNetSocket_t hSocket )
	{
		EnsureLock();
		EnterCriticalSection( &lock );
		for ( size_t i = 0; i < sockets.size(); ++i )
		{
			if ( sockets[i].handle == hSocket && sockets[i].state == k_ESNetSocketStateConnected )
			{
				LeaveCriticalSection( &lock );
				return k_ESNetSocketConnectionTypeUDP;
			}
		}
		LeaveCriticalSection( &lock );
		return k_ESNetSocketConnectionTypeNotConnected;
	}
};

} // namespace L4D2Net
