#pragma once

#ifdef _WIN32

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>

#else

#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

typedef uint32_t DWORD;
typedef int32_t LONG;
typedef int BOOL;
typedef void *LPVOID;
typedef int SOCKET;
#define INVALID_SOCKET (-1)
#define SOCKET_ERROR (-1)
#define WINAPI
#define _snprintf snprintf
#define _strtoui64 strtoull
#ifndef MAX_PATH
#define MAX_PATH 260
#endif

static inline void CreateDirectoryA( const char *path, void * )
{
	mkdir( path, 0755 );
}

struct CRITICAL_SECTION
{
	pthread_mutex_t mtx;
};

static inline void InitializeCriticalSection( CRITICAL_SECTION *cs )
{
	pthread_mutexattr_t attr;
	pthread_mutexattr_init( &attr );
	pthread_mutexattr_settype( &attr, PTHREAD_MUTEX_RECURSIVE );
	pthread_mutex_init( &cs->mtx, &attr );
	pthread_mutexattr_destroy( &attr );
}

static inline void DeleteCriticalSection( CRITICAL_SECTION *cs )
{
	pthread_mutex_destroy( &cs->mtx );
}

static inline void EnterCriticalSection( CRITICAL_SECTION *cs )
{
	pthread_mutex_lock( &cs->mtx );
}

static inline void LeaveCriticalSection( CRITICAL_SECTION *cs )
{
	pthread_mutex_unlock( &cs->mtx );
}

static inline DWORD GetTickCount()
{
	struct timespec ts;
	clock_gettime( CLOCK_MONOTONIC, &ts );
	return (DWORD)( (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)ts.tv_nsec / 1000000ULL );
}

static inline void Sleep( DWORD ms )
{
	if ( ms == 0 )
		sched_yield();
	else
		usleep( (useconds_t)ms * 1000U );
}

static inline LONG InterlockedCompareExchange( volatile LONG *dest, LONG exch, LONG comp )
{
	return __sync_val_compare_and_swap( dest, comp, exch );
}

static inline LONG InterlockedExchange( volatile LONG *dest, LONG val )
{
	return __sync_lock_test_and_set( dest, val );
}

static inline DWORD GetEnvironmentVariableA( const char *name, char *buf, DWORD size )
{
	const char *val = getenv( name );
	if ( !val )
		return 0;
	size_t len = strlen( val );
	if ( buf && size > 0 )
	{
		size_t copy = len < (size_t)( size - 1 ) ? len : (size_t)( size - 1 );
		memcpy( buf, val, copy );
		buf[copy] = '\0';
		return (DWORD)copy;
	}
	return (DWORD)len;
}

static inline int closesocket( SOCKET s )
{
	return close( s );
}

#endif
