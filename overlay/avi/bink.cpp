// Windows hybrid-build AVI/Bink replacement for Left 4 Dead 2.
// Preserves the engine's VAvi001 and VBik001 ABIs while reporting video playback as unavailable.
#include "avi/iavi.h"
#include "avi/ibik.h"
#include "tier1/interface.h"

class CAviStub : public CBaseAppSystem<IAvi>
{
public:
	void SetMainWindow( void * ) {}
	AVIHandle_t StartAVI( const AVIParams_t & ) { return AVIHANDLE_INVALID; }
	void FinishAVI( AVIHandle_t ) {}
	void AppendMovieSound( AVIHandle_t, short *, size_t ) {}
	void AppendMovieFrame( AVIHandle_t, const BGR888_t * ) {}
	AVIMaterial_t CreateAVIMaterial( const char *, const char *, const char * ) { return AVIMATERIAL_INVALID; }
	void DestroyAVIMaterial( AVIMaterial_t ) {}
	void SetTime( AVIMaterial_t, float ) {}
	IMaterial *GetMaterial( AVIMaterial_t ) { return NULL; }
	void GetTexCoordRange( AVIMaterial_t, float *pMaxU, float *pMaxV )
	{
		if ( pMaxU ) *pMaxU = 0.0f;
		if ( pMaxV ) *pMaxV = 0.0f;
	}
	void GetFrameSize( AVIMaterial_t, int *pWidth, int *pHeight )
	{
		if ( pWidth ) *pWidth = 0;
		if ( pHeight ) *pHeight = 0;
	}
	int GetFrameRate( AVIMaterial_t ) { return 0; }
	int GetFrameCount( AVIMaterial_t ) { return 0; }
	void SetFrame( AVIMaterial_t, float ) {}
};

class CBikStub : public CBaseAppSystem<IBik>
{
public:
	BIKMaterial_t CreateMaterial( const char *, const char *, const char *, int ) { return BIKMATERIAL_INVALID; }
	void DestroyMaterial( BIKMaterial_t ) {}
	bool Update( BIKMaterial_t ) { return false; }
	bool ReadyForSwap( BIKMaterial_t ) { return false; }
	IMaterial* GetMaterial( BIKMaterial_t ) { return NULL; }
	void GetTexCoordRange( BIKMaterial_t, float *pMaxU, float *pMaxV )
	{
		if ( pMaxU ) *pMaxU = 0.0f;
		if ( pMaxV ) *pMaxV = 0.0f;
	}
	void GetFrameSize( BIKMaterial_t, int *pWidth, int *pHeight )
	{
		if ( pWidth ) *pWidth = 0;
		if ( pHeight ) *pHeight = 0;
	}
	int GetFrameRate( BIKMaterial_t ) { return 0; }
	int GetFrameCount( BIKMaterial_t ) { return 0; }
	void SetFrame( BIKMaterial_t, float ) {}
#ifdef WIN32
#if !defined( _X360 )
	bool SetDirectSoundDevice( void * ) { return false; }
	bool SetMilesSoundDevice( void * ) { return false; }
#else
	bool HookXAudio( void ) { return false; }
#endif
#elif defined( LINUX )
	bool SetSDLDevice( int, uint16, int ) { return false; }
	bool SDLMixerAudioCallback( void *, int ) { return false; }
#endif
};

static CAviStub g_AVI;
static CBikStub g_BIK;
EXPOSE_SINGLE_INTERFACE_GLOBALVAR( CAviStub, IAvi, AVI_INTERFACE_VERSION, g_AVI );
EXPOSE_SINGLE_INTERFACE_GLOBALVAR( CBikStub, IBik, BIK_INTERFACE_VERSION, g_BIK );
