// Two-process same-host integration test for L4D2 offline ISteamNetworking005 channel-7 transport.
// Usage:
//   test_networking.exe server <server_steamid> <vport>
//   test_networking.exe client <client_steamid> <server_steamid> <vport>

#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "steam/steam_api.h"

class CSocketWatcher
{
public:
	CSocketWatcher()
		: m_cb( this, &CSocketWatcher::OnSocketStatus )
		, m_fired( false )
		, m_socket( 0 )
		, m_listen( 0 )
		, m_state( 0 )
	{}

	void OnSocketStatus( SocketStatusCallback_t *p )
	{
		m_fired = true;
		m_socket = p->m_hSocket;
		m_listen = p->m_hListenSocket;
		m_peer = p->m_steamIDRemote;
		m_state = p->m_eSNetSocketState;
		printf( "[cb1201] sock=%u listen=%u peer=%I64u state=%d\n",
			(unsigned)m_socket, (unsigned)m_listen,
			(unsigned __int64)m_peer.ConvertToUint64(), m_state );
		fflush( stdout );
	}

	CCallback<CSocketWatcher, SocketStatusCallback_t, false> m_cb;
	bool m_fired;
	SNetSocket_t m_socket;
	SNetListenSocket_t m_listen;
	CSteamID m_peer;
	int m_state;
};

int main( int argc, char **argv )
{
	if ( argc < 4 )
	{
		fprintf( stderr, "Usage: test_networking server <my_id> <vport> | client <my_id> <peer_id> <vport>\n" );
		return 2;
	}

	const char *mode = argv[1];
	SetEnvironmentVariableA( "L4D2_STEAM_ID", argv[2] );

	if ( !SteamAPI_Init() )
	{
		fprintf( stderr, "SteamAPI_Init failed\n" );
		return 1;
	}

	ISteamNetworking *net = SteamClient()->GetISteamNetworking( 1, 1, STEAMNETWORKING_INTERFACE_VERSION );
	if ( !net )
	{
		fprintf( stderr, "GetISteamNetworking failed\n" );
		return 1;
	}

	CSocketWatcher watcher;

	if ( strcmp( mode, "server" ) == 0 )
	{
		int vport = atoi( argv[3] );
		SNetListenSocket_t listen = net->CreateListenSocket( vport, 0, 0, false );
		if ( !listen )
		{
			fprintf( stderr, "CreateListenSocket failed\n" );
			return 1;
		}
		uint32 ip = 0; uint16 port = 0;
		bool infoOk = net->GetListenSocketInfo( listen, &ip, &port );
		printf( "[server] listen=%u infoOk=%d ip=0x%08x port=%u mtu=%d\n",
			(unsigned)listen, (int)infoOk, ip, (unsigned)port, net->GetMaxPacketSize( 0 ) );
		fflush( stdout );

		char buf[128] = { 0 };
		uint32 sz = 0;
		SNetSocket_t fromSock = 0;
		bool gotData = false;
		for ( int i = 0; i < 200; ++i )
		{
			SteamAPI_RunCallbacks();
			if ( net->IsDataAvailable( listen, &sz, &fromSock ) )
			{
				if ( net->RetrieveData( listen, buf, sizeof( buf ), &sz, &fromSock ) )
				{
					gotData = true;
					break;
				}
			}
			Sleep( 25 );
		}

		if ( !watcher.m_fired || watcher.m_state != k_ESNetSocketStateConnected || !gotData )
		{
			fprintf( stderr, "[server] FAIL fired=%d state=%d gotData=%d\n",
				(int)watcher.m_fired, watcher.m_state, (int)gotData );
			return 1;
		}

		CSteamID rem; int st = 0; uint32 rip = 0; uint16 rport = 0;
		bool sinfo = net->GetSocketInfo( fromSock, &rem, &st, &rip, &rport );
		int ctype = (int)net->GetSocketConnectionType( fromSock );
		printf( "[server] RECV (%u bytes): '%s' sinfo=%d state=%d ctype=%d\n", sz, buf, (int)sinfo, st, ctype );
		fflush( stdout );

		if ( sz != 12 || memcmp( buf, "socket-test", 12 ) != 0 || st != 1 || ctype != 1 )
		{
			fprintf( stderr, "[server] payload/state mismatch\n" );
			return 1;
		}

		const char reply[] = "ack-l4d2";
		if ( !net->SendDataOnSocket( fromSock, (void *)reply, (uint32)sizeof( reply ), true ) )
		{
			fprintf( stderr, "[server] SendDataOnSocket reply failed\n" );
			return 1;
		}
		Sleep( 250 );
		net->DestroyListenSocket( listen, true );
		SteamAPI_Shutdown();
		printf( "[server] PASS\n" );
		return 0;
	}
	else if ( strcmp( mode, "client" ) == 0 && argc >= 5 )
	{
		uint64 targetId = _strtoui64( argv[3], NULL, 10 );
		int vport = atoi( argv[4] );
		SNetSocket_t sock = net->CreateP2PConnectionSocket( CSteamID( targetId ), vport, 10, false );
		if ( !sock )
		{
			fprintf( stderr, "CreateP2PConnectionSocket failed\n" );
			return 1;
		}

		// Verify initial state is Initiated (10), then transitions to Connected (1) via cb1201
		int initState = 0;
		net->GetSocketInfo( sock, NULL, &initState, NULL, NULL );
		printf( "[client] sock=%u initialState=%d\n", (unsigned)sock, initState );
		fflush( stdout );

		for ( int i = 0; i < 200 && !( watcher.m_fired && watcher.m_state == k_ESNetSocketStateConnected ); ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 25 );
		}
		if ( !watcher.m_fired || watcher.m_state != k_ESNetSocketStateConnected )
		{
			fprintf( stderr, "[client] FAIL connect fired=%d state=%d\n", (int)watcher.m_fired, watcher.m_state );
			return 1;
		}

		const char msg[] = "socket-test";
		if ( !net->SendDataOnSocket( sock, (void *)msg, (uint32)sizeof( msg ), true ) )
		{
			fprintf( stderr, "[client] SendDataOnSocket failed\n" );
			return 1;
		}

		char buf[128] = { 0 };
		uint32 sz = 0;
		bool gotReply = false;
		for ( int i = 0; i < 200; ++i )
		{
			SteamAPI_RunCallbacks();
			if ( net->IsDataAvailableOnSocket( sock, &sz ) &&
			     net->RetrieveDataFromSocket( sock, buf, sizeof( buf ), &sz ) )
			{
				gotReply = true;
				break;
			}
			Sleep( 25 );
		}
		printf( "[client] REPLY (%u bytes): '%s'\n", sz, buf );
		fflush( stdout );

		if ( !gotReply || sz != 9 || memcmp( buf, "ack-l4d2", 9 ) != 0 )
		{
			fprintf( stderr, "[client] reply mismatch\n" );
			return 1;
		}

		net->DestroySocket( sock, true );
		SteamAPI_Shutdown();
		printf( "[client] PASS\n" );
		return 0;
	}

	return 2;
}
