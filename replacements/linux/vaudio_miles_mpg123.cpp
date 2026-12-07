// Clean FOSS replacement for vaudio_miles.so implementing Valve's IVAudio ("VAudio002")
// using libmpg123 for real MP3 stream decoding and returning NULL for the proprietary
// Miles Audio Engine handle (only used by Bink playback). Zero dependency on libmiles.so.

#include "tier1/interface.h"
#include "vaudio/ivaudio.h"

#include <mpg123.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static bool s_bTrace = false;
static bool s_bMpg123Inited = false;

static void EnsureMpg123Init()
{
	if ( !s_bMpg123Inited )
	{
		s_bTrace = ( getenv( "VAUDIO_TRACE" ) != NULL );
		mpg123_init();
		s_bMpg123Inited = true;
	}
}

class CMpg123AudioStream : public IAudioStream
{
public:
	explicit CMpg123AudioStream( IAudioStreamEvent *pEventHandler )
		: m_pEvent( pEventHandler )
		, m_mh( NULL )
		, m_rate( 44100 )
		, m_channels( 2 )
		, m_bits( 16 )
		, m_position( 0 )
		, m_srcOffset( 0 )
		, m_eof( false )
	{
		EnsureMpg123Init();
		int err = MPG123_OK;
		m_mh = mpg123_new( NULL, &err );
		if ( !m_mh )
			return;
		mpg123_param( m_mh, MPG123_ADD_FLAGS, MPG123_QUIET, 0.0 );
		if ( mpg123_open_feed( m_mh ) != MPG123_OK )
		{
			mpg123_delete( m_mh );
			m_mh = NULL;
			return;
		}
		ProbeFormat();
	}

	virtual ~CMpg123AudioStream()
	{
		if ( m_mh )
		{
			mpg123_close( m_mh );
			mpg123_delete( m_mh );
			m_mh = NULL;
		}
	}

	bool IsValid() const { return m_mh != NULL; }

	virtual int Decode( void *pBuffer, unsigned int bufferSize )
	{
		if ( !m_mh || !pBuffer || bufferSize == 0 )
			return 0;

		unsigned char *out = static_cast<unsigned char *>( pBuffer );
		unsigned int total = 0;

		while ( total < bufferSize )
		{
			size_t done = 0;
			int ret = mpg123_read( m_mh, out + total, bufferSize - total, &done );
			total += static_cast<unsigned int>( done );

			if ( ret == MPG123_NEW_FORMAT )
			{
				UpdateFormat();
				continue;
			}
			if ( ret == MPG123_NEED_MORE )
			{
				if ( m_eof || !FeedMore() )
					break;
				continue;
			}
			if ( ret == MPG123_DONE || ret != MPG123_OK )
			{
				break;
			}
		}

		m_position += total;
		return static_cast<int>( total );
	}

	virtual int GetOutputBits() { return m_bits; }
	virtual int GetOutputRate() { return m_rate; }
	virtual int GetOutputChannels() { return m_channels; }
	virtual unsigned int GetPosition() { return m_position; }

	virtual void SetPosition( unsigned int position )
	{
		if ( position == m_position )
			return;
		if ( position < m_position && m_mh )
		{
			mpg123_close( m_mh );
			mpg123_open_feed( m_mh );
			m_position = 0;
			m_srcOffset = 0;
			m_eof = false;
			if ( m_pEvent )
			{
				unsigned char tmp[4096];
				int got = m_pEvent->StreamRequestData( tmp, sizeof( tmp ), 0 );
				if ( got > 0 )
				{
					m_srcOffset = got;
					mpg123_feed( m_mh, tmp, static_cast<size_t>( got ) );
				}
			}
		}
		unsigned char discard[2048];
		while ( m_position < position )
		{
			unsigned int want = position - m_position;
			if ( want > sizeof( discard ) )
				want = sizeof( discard );
			int n = Decode( discard, want );
			if ( n <= 0 )
				break;
		}
	}

private:
	bool FeedMore()
	{
		if ( !m_pEvent || !m_mh )
			return false;
		unsigned char inbuf[4096];
		int got = m_pEvent->StreamRequestData( inbuf, sizeof( inbuf ), -1 );
		if ( got <= 0 )
		{
			m_eof = true;
			return false;
		}
		m_srcOffset += got;
		return mpg123_feed( m_mh, inbuf, static_cast<size_t>( got ) ) == MPG123_OK;
	}

	void UpdateFormat()
	{
		long rate = 44100;
		int ch = 2;
		int enc = 0;
		if ( mpg123_getformat( m_mh, &rate, &ch, &enc ) == MPG123_OK )
		{
			m_rate = static_cast<int>( rate );
			m_channels = ch;
			m_bits = ( enc & MPG123_ENC_8 ) ? 8 : 16;
		}
	}

	void ProbeFormat()
	{
		for ( int i = 0; i < 8 && !m_eof; ++i )
		{
			if ( !FeedMore() )
				break;
			size_t done = 0;
			int ret = mpg123_read( m_mh, NULL, 0, &done );
			if ( ret == MPG123_NEW_FORMAT || ret == MPG123_OK )
			{
				UpdateFormat();
				break;
			}
		}
	}

	IAudioStreamEvent *m_pEvent;
	mpg123_handle *m_mh;
	int m_rate;
	int m_channels;
	int m_bits;
	unsigned int m_position;
	int m_srcOffset;
	bool m_eof;
};

class CVAudioMpg123 : public IVAudio
{
public:
	CVAudioMpg123() { EnsureMpg123Init(); }

	virtual IAudioStream *CreateMP3StreamDecoder( IAudioStreamEvent *pEventHandler )
	{
		if ( s_bTrace )
			fprintf( stderr, "[vaudio_miles] CreateMP3StreamDecoder(%p)\n", (void *)pEventHandler );
		CMpg123AudioStream *pStream = new CMpg123AudioStream( pEventHandler );
		if ( !pStream->IsValid() )
		{
			delete pStream;
			return NULL;
		}
		return pStream;
	}

	virtual void DestroyMP3StreamDecoder( IAudioStream *pDecoder )
	{
		if ( s_bTrace )
			fprintf( stderr, "[vaudio_miles] DestroyMP3StreamDecoder(%p)\n", (void *)pDecoder );
		delete pDecoder;
	}

	virtual void *CreateMilesAudioEngine()
	{
		if ( s_bTrace )
			fprintf( stderr, "[vaudio_miles] CreateMilesAudioEngine() -> NULL\n" );
		return NULL;
	}

	virtual void DestroyMilesAudioEngine( void *pEngine )
	{
		if ( s_bTrace )
			fprintf( stderr, "[vaudio_miles] DestroyMilesAudioEngine(%p)\n", pEngine );
	}
};

static void *CreateVAudioMpg123()
{
	EnsureMpg123Init();
	if ( s_bTrace )
		fprintf( stderr, "[vaudio_miles] CreateInterface(%s)\n", VAUDIO_INTERFACE_VERSION );
	return new CVAudioMpg123();
}

EXPOSE_INTERFACE_FN( CreateVAudioMpg123, IVAudio, VAUDIO_INTERFACE_VERSION );
