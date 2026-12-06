#pragma once

// Visual Studio Express does not install MFC or afxres.h. Valve's resource
// scripts use afxres.h only for standard Win32 resource constants provided
// by winresrc.h in the Windows SDK.
#include <winresrc.h>

#ifndef IDC_STATIC
#define IDC_STATIC (-1)
#endif
