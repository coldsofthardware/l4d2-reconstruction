// Clean FOSS Win32 replacement for vaudio_miles.dll implementing Valve's IVAudio ("VAudio002")
// using single-header public-domain/MIT-0 dr_mp3 for MP3 stream decoding and returning NULL
// for the proprietary Miles Audio Engine handle (Bink-only fail-closed contract).
// Zero dependency on mss32.dll or any RAD Game Tools plugins.

#define DR_MP3_IMPLEMENTATION
#define DR_MP3_NO_STDIO
#include "dr_mp3.h"

#include "tier1/interface.h"
#include "vaudio/ivaudio.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static bool s_bTrace = false;
static bool s_bTraceInited = false;

static void EnsureTraceInit()
{
	if ( !s_bTraceInited )
	{
		s_bTrace = ( getenv( "VAUDIO_TRACE" ) != NULL );
		s_bTraceInited = true;
	}
}

class CDrMp3AudioStream : public IAudioStream
{
public:
	explicit CDrMp3AudioStream( IAudioStreamEvent *pEventHandler )
		: m_pEvent( pEventHandler )
		, m_valid( false )
		, m_srcOffset( 0 )
		, m_needSeekOffset( true )
		, m_position( 0 )
		, m_rate( 44100 )
		, m_channels( 2 )
	{
		memset( &m_mp3, 0, sizeof( m_mp3 ) );
		if ( !m_pEvent )
			return;
		if ( drmp3_init( &m_mp3, OnRead, OnSeek, NULL, NULL, this, NULL ) )
		{
			m_valid = true;
			m_rate = static_cast<int>( m_mp3.sampleRate );
			m_channels = static_cast<int>( m_mp3.channels );
		}
	}

	virtual ~CDrMp3AudioStream()
	{
		if ( m_valid )
		{
			drmp3_uninit( &m_mp3 );
			m_valid = false;
		}
	}

	bool IsValid() const { return m_valid; }

	virtual int Decode( void *pBuffer, unsigned int bufferSize )
	{
		if ( !m_valid || !pBuffer || bufferSize == 0 || m_channels <= 0 )
			return 0;

		unsigned int frameBytes = static_cast<unsigned int>( m_channels ) * 2u;
		drmp3_uint64 framesWanted = bufferSize / frameBytes;
		if ( framesWanted == 0 )
			return 0;

		drmp3_uint64 framesRead = drmp3_read_pcm_frames_s16(
			&m_mp3,
			framesWanted,
			static_cast<drmp3_int16 *>( pBuffer ) );

		unsigned int bytesDecoded = static_cast<unsigned int>( framesRead * frameBytes );
		m_position += bytesDecoded;
		return static_cast<int>( bytesDecoded );
	}

	virtual int GetOutputBits() { return 16; }
	virtual int GetOutputRate() { return m_rate; }
	virtual int GetOutputChannels() { return m_channels; }
	virtual unsigned int GetPosition() { return m_position; }

	virtual void SetPosition( unsigned int position )
	{
		if ( !m_valid || m_channels <= 0 )
			return;
		if ( position == m_position )
			return;

		unsigned int frameBytes = static_cast<unsigned int>( m_channels ) * 2u;
		drmp3_uint64 targetFrame = position / frameBytes;
		if ( drmp3_seek_to_pcm_frame( &m_mp3, targetFrame ) )
		{
			m_position = static_cast<unsigned int>( targetFrame * frameBytes );
		}
	}

private:
	static size_t OnRead( void *pUserData, void *pBufferOut, size_t bytesToRead )
	{
		CDrMp3AudioStream *self = static_cast<CDrMp3AudioStream *>( pUserData );
		if ( !self || !self->m_pEvent || !pBufferOut || bytesToRead == 0 )
			return 0;

		int req = static_cast<int>( bytesToRead );
		int reqOffset = self->m_needSeekOffset ? self->m_srcOffset : -1;
		int got = self->m_pEvent->StreamRequestData( pBufferOut, req, reqOffset );
		self->m_needSeekOffset = false;
		if ( got <= 0 )
			return 0;

		self->m_srcOffset += got;
		return static_cast<size_t>( got );
	}

	static drmp3_bool32 OnSeek( void *pUserData, int offset, drmp3_seek_origin origin )
	{
		CDrMp3AudioStream *self = static_cast<CDrMp3AudioStream *>( pUserData );
		if ( !self )
			return DRMP3_FALSE;

		int newOffset = self->m_srcOffset;
		if ( origin == DRMP3_SEEK_SET )
		{
			newOffset = offset;
		}
		else if ( origin == DRMP3_SEEK_CUR )
		{
			newOffset = self->m_srcOffset + offset;
		}
		else
		{
			// IAudioStreamEvent has no total-length query for SEEK_END.
			return DRMP3_FALSE;
		}

		if ( newOffset < 0 )
			return DRMP3_FALSE;

		self->m_srcOffset = newOffset;
		self->m_needSeekOffset = true;
		return DRMP3_TRUE;
	}

	IAudioStreamEvent *m_pEvent;
	drmp3 m_mp3;
	bool m_valid;
	int m_srcOffset;
	bool m_needSeekOffset;
	unsigned int m_position;
	int m_rate;
	int m_channels;
};

class CVAudioDrMp3 : public IVAudio
{
public:
	CVAudioDrMp3() { EnsureTraceInit(); }

	virtual IAudioStream *CreateMP3StreamDecoder( IAudioStreamEvent *pEventHandler )
	{
		if ( s_bTrace )
			fprintf( stderr, "[vaudio_miles] CreateMP3StreamDecoder(%p)\n", (void *)pEventHandler );
		CDrMp3AudioStream *pStream = new CDrMp3AudioStream( pEventHandler );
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

static CVAudioDrMp3 s_VAudio;

extern "C" __declspec(dllexport) void *CreateInterface( const char *pName, int *pReturnCode )
{
	EnsureTraceInit();
	if ( pName && strcmp( pName, VAUDIO_INTERFACE_VERSION ) == 0 )
	{
		if ( s_bTrace )
			fprintf( stderr, "[vaudio_miles] CreateInterface(%s)\n", pName );
		if ( pReturnCode )
			*pReturnCode = IFACE_OK;
		return static_cast<IVAudio *>( &s_VAudio );
	}
	if ( pReturnCode )
		*pReturnCode = IFACE_FAILED;
	return NULL;
}
