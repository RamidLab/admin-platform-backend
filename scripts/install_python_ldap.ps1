# install_python_ldap.ps1
# Get python-ldap onto Windows when PyPI has no wheel for the current Python tag.
# LDAP is an OPTIONAL extra: the system runs fine without it (local accounts +
# ModelBackend). To enable AD/LDAP domain login, install python-ldap here first, then
# run `uv sync --extra ldap` (see [project.optional-dependencies] in pyproject.toml).
# Strategy: PyPI binary  ->  pre-built wheel from your own release repo  ->  build from source
#
# Usage:
#   .\scripts\install_python_ldap.ps1
#   uv sync --extra ldap
#   # own wheel mirror:  .\scripts\install_python_ldap.ps1 -PrebuiltRepo <owner>/<repo> -PrebuiltTag <tag>
#   # local source dist: .\scripts\install_python_ldap.ps1 -SourceTarball C:\path\python_ldap-<version>.tar.gz

param(
    [string]$PythonLdapVersion = "3.4.7",
    [string]$PrebuiltRepo = "",
    [string]$PrebuiltTag = "",
    [string]$SourceTarball = ""
)

$ErrorActionPreference = "Continue"
$venvPython = "$PSScriptRoot\..\.venv\Scripts\python.exe"

# Resolve Python version from the venv interpreter
$python = & $venvPython -c "import sys; print(f'cp{sys.version_info.major}{sys.version_info.minor}')"
Write-Host "[*] Detected Python tag: $python"

# Ensure wheels directory exists (required by pyproject.toml find-links)
$wheelsDir = "$PSScriptRoot\..\.venv\wheels"
New-Item -ItemType Directory -Force -Path $wheelsDir | Out-Null

# ── Check if already installed ────────────────────────────────────
$version = & $venvPython -c "import ldap; print(ldap.__version__)" 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] python-ldap $version already installed"
    exit 0
}

Write-Host "[*] python-ldap not found, starting install..."

# ── Step 1: Try PyPI binary ──────────────────────────────────────
Write-Host "[1/3] Trying PyPI binary install..."
uv pip install --only-binary python-ldap "python-ldap==$PythonLdapVersion" 2>&1 | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] Installed from PyPI"
    exit 0
}
Write-Host "[!] No PyPI wheel for $python"

# ── Step 2: Try a pre-built wheel from your own release repo ─────
$wheelPattern = "python_ldap-$PythonLdapVersion-$python-$python-win_amd64.whl"
if (-not $PrebuiltRepo -or -not $PrebuiltTag) {
    Write-Host "[2/3] Skipped (未提供 -PrebuiltRepo/-PrebuiltTag，无自备预编译轮子仓库)"
} else {
    Write-Host "[2/3] Trying pre-built wheel from $PrebuiltRepo ($PrebuiltTag)..."
    $tempDir = "$env:TEMP\python-ldap-install"
    New-Item -ItemType Directory -Force -Path $tempDir | Out-Null

    gh release download $PrebuiltTag -R $PrebuiltRepo -p $wheelPattern -D $tempDir 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0 -and (Test-Path "$tempDir\$wheelPattern")) {
        uv pip install "$tempDir\$wheelPattern" 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "[OK] Installed pre-built wheel"
            Remove-Item $tempDir -Recurse -Force -ErrorAction SilentlyContinue
            exit 0
        }
    }
    Write-Host "[!] Pre-built wheel unavailable (network blocked or no matching release)"
}

# ── Step 3: Build from source ─────────────────────────────────────
Write-Host "[3/3] Building from source..."

# Look for OpenLDAP SDK
$openldapPaths = @(
    "C:\OpenLDAP-2.6.9\openldap-2.6.13",
    "C:\openldap",
    "C:\Program Files\OpenLDAP"
)

$openldapRoot = $null
foreach ($p in $openldapPaths) {
    if (Test-Path "$p\include\lber.h") {
        $openldapRoot = $p
        break
    }
}

if (-not $openldapRoot) {
    Write-Host "[✗] OpenLDAP SDK not found. Install OpenLDAP with development headers."
    Write-Host "    Download from: https://sourceforge.net/projects/openldapwindows/"
    Write-Host "    Or place source tarball at C:\OpenLDAP-2.6.9\openldap-2.6.13"
    exit 1
}

Write-Host "[*] Using OpenLDAP SDK: $openldapRoot"

# Set up build environment
$env:INCLUDE = "$openldapRoot\include;$env:INCLUDE"
$env:LIB = "$openldapRoot\lib;$env:LIB"

# Generate missing headers from .hin templates (if needed)
$hinFiles = @(
    @{hin="lber_types.hin"; h="lber_types.h"},
    @{hin="ldap_config.hin"; h="ldap_config.h"},
    @{hin="ldap_features.hin"; h="ldap_features.h"}
)

foreach ($f in $hinFiles) {
    $hPath = "$openldapRoot\include\$($f.h)"
    if (-not (Test-Path $hPath)) {
        Write-Host "[*] Generating $($f.h) from template..."
        # Create minimal Windows-compatible header
        switch ($f.h) {
            "lber_types.h" {
@"
#ifndef _LBER_TYPES_H
#define _LBER_TYPES_H
#include <ldap_cdefs.h>
LDAP_BEGIN_DECL
#define LBER_INT_T long
#define LBER_TAG_T unsigned long
#define LBER_SOCKET_T void *
#define LBER_LEN_T long
typedef LBER_INT_T ber_int_t;
typedef signed LBER_INT_T ber_sint_t;
typedef unsigned LBER_INT_T ber_uint_t;
typedef unsigned LBER_TAG_T ber_tag_t;
typedef LBER_SOCKET_T ber_socket_t;
typedef unsigned LBER_LEN_T ber_len_t;
typedef signed LBER_LEN_T ber_slen_t;
LDAP_END_DECL
#endif
"@ | Out-File -FilePath $hPath -Encoding ascii
            }
            "ldap_config.h" {
@"
#ifndef _LDAP_CONFIG_H
#define _LDAP_CONFIG_H
#define LDAP_DIRSEP "\\"
#define LDAP_TMPDIR "C:\\."
#endif
"@ | Out-File -FilePath $hPath -Encoding ascii
            }
            "ldap_features.h" {
@"
#ifndef _LDAP_FEATURES_H
#define _LDAP_FEATURES_H 1
#define LDAP_VENDOR_VERSION 20613
#define LDAP_API_FEATURE_X_OPENLDAP_REENTRANT 1
#define LDAP_API_FEATURE_X_OPENLDAP_THREAD_SAFE 1
#endif
"@ | Out-File -FilePath $hPath -Encoding ascii
            }
        }
    }
}

# Create SASL stub if missing
$saslDir = "$openldapRoot\include\sasl"
$saslH = "$saslDir\sasl.h"
if (-not (Test-Path $saslH)) {
    New-Item -ItemType Directory -Force -Path $saslDir | Out-Null
@"
#ifndef SASL_H
#define SASL_H
#ifdef __cplusplus
extern "C" {
#endif
#define SASL_OK 0
#define SASL_CONTINUE 1
#define SASL_BADPARAM (-1)
#define SASL_NOMEM (-2)
#define SASL_NOMECH (-4)
#define SASL_INTERACT 2
#define SASL_CB_LIST_END 0
typedef struct sasl_conn sasl_conn_t;
typedef struct sasl_secret { unsigned long len; unsigned char data[1]; } sasl_secret_t;
typedef int (*sasl_callback_ft)(void);
typedef struct sasl_callback { unsigned long id; int (*proc)(void); void *context; } sasl_callback_t;
typedef struct sasl_interact { unsigned long id; const char *challenge; const char *prompt; const char *defresult; const void *result; unsigned len; } sasl_interact_t;
#ifdef __cplusplus
}
#endif
#endif
"@ | Out-File -FilePath $saslH -Encoding ascii
}

# Build from source: use the supplied tarball when given, otherwise fetch the sdist
if ($SourceTarball -and (Test-Path $SourceTarball)) {
    Write-Host "[*] Using local tarball: $SourceTarball"
    uv pip install $SourceTarball 2>&1
} else {
    Write-Host "[*] Downloading python-ldap $PythonLdapVersion from PyPI..."
    uv pip install "python-ldap==$PythonLdapVersion" --no-binary python-ldap 2>&1
}

if ($LASTEXITCODE -eq 0) {
    Write-Host "[✓] Built and installed from source"
    exit 0
}

Write-Host "[✗] Build failed. See error output above."
Write-Host "    Alternative: manually install OpenLDAP SDK and retry."
exit 1
