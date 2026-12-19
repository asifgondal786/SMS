<#
.SYNOPSIS
Restore a Unified School PostgreSQL custom-format backup into a throwaway
postgres:17 container and print restore-drill evidence.

.DESCRIPTION
The dump is restored only into a temporary container that is always removed.
No production connection string is used or printed. Pass a plaintext .dump
file, or an age-encrypted .age file with -AgeIdentity pointing to the age
private key file.

.EXAMPLE
pwsh ./scripts/ops/restore_drill.ps1 -DumpPath E:\SMS-backups\before-026.dump

.EXAMPLE
pwsh ./scripts/ops/restore_drill.ps1 -DumpPath E:\SMS-backups\backup.dump.age -AgeIdentity E:\SMS-backups\age-key.txt
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$DumpPath,

    [string]$AgeIdentity = "",

    [ValidateRange(0, 65535)]
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"

function Fail([string]$Message) {
    Write-Error $Message
    exit 1
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "docker is required for the restore drill"
}

if (-not (Test-Path -LiteralPath $DumpPath -PathType Leaf)) {
    Fail "Dump file not found: $DumpPath"
}
$resolvedDump = (Resolve-Path -LiteralPath $DumpPath).Path
if ((Get-Item -LiteralPath $resolvedDump).Length -le 0) {
    Fail "Dump file is empty: $resolvedDump"
}

$tempDir = $null
$plainDump = $resolvedDump
try {
    if ($resolvedDump.ToLowerInvariant().EndsWith(".age")) {
        if (-not $AgeIdentity) {
            Fail "-AgeIdentity is required for an age-encrypted dump"
        }
        if (-not (Test-Path -LiteralPath $AgeIdentity -PathType Leaf)) {
            Fail "Age identity file not found: $AgeIdentity"
        }
        if (-not (Get-Command age -ErrorAction SilentlyContinue)) {
            Fail "age is required to decrypt an age-encrypted dump"
        }
        $tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("sms-drill-" + [Guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tempDir | Out-Null
        $plainDump = Join-Path $tempDir "restore.dump"
        & age --decrypt --identity $AgeIdentity --output $plainDump $resolvedDump
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $plainDump)) {
            Fail "age decryption failed"
        }
    }

    $container = "sms-restore-" + [Guid]::NewGuid().ToString("N").Substring(0, 12)
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $password = ([System.BitConverter]::ToString($bytes) -replace "-", "").ToLowerInvariant()
    $dockerArgs = @(
        "run", "--rm", "-d",
        "--name", $container,
        "--env", "POSTGRES_PASSWORD=$password",
        "--env", "POSTGRES_DB=restore",
        "--env", "POSTGRES_USER=postgres"
    )
    if ($Port -gt 0) {
        $dockerArgs += @("--publish", "127.0.0.1:${Port}:5432")
    }
    $dockerArgs += "postgres:17"

    $containerStarted = $false
    try {
        & docker @dockerArgs | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Fail "Could not start throwaway postgres:17 container"
        }
        $containerStarted = $true

        # The image starts a temporary init server before the real one; require
        # consecutive successful probes so the restore never hits the shutdown
        # gap between the two.
        $ready = $false
        $streak = 0
        for ($attempt = 0; $attempt -lt 60; $attempt++) {
            & docker exec $container pg_isready -U postgres -d restore *> $null
            if ($LASTEXITCODE -eq 0) {
                $streak++
            } else {
                $streak = 0
            }
            if ($streak -ge 3) {
                $ready = $true
                break
            }
            Start-Sleep -Seconds 1
        }
        if (-not $ready) {
            & docker logs $container 2>&1 | Select-Object -Last 30 | Out-Host
            Fail "Throwaway postgres container did not become ready"
        }

        & docker cp $plainDump "${container}:/tmp/restore.dump"
        if ($LASTEXITCODE -ne 0) {
            Fail "Could not copy dump into throwaway container"
        }
        & docker exec $container pg_restore -U postgres -d restore --clean --if-exists --no-owner --no-privileges --exit-on-error /tmp/restore.dump
        if ($LASTEXITCODE -ne 0) {
            Fail "pg_restore failed with exit code $LASTEXITCODE"
        }

        $alembic = (& docker exec $container psql -U postgres -d restore -tAc "SELECT version_num FROM alembic_version LIMIT 1" 2>$null)
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace(($alembic -join ""))) {
            $alembicText = "<missing>"
        } else {
            $alembicText = (($alembic -join "") -replace "\s+", "").Trim()
        }
        $userCount = (& docker exec $container psql -U postgres -d restore -tAc "SELECT count(*) FROM users")
        if ($LASTEXITCODE -ne 0) {
            Fail "Could not count restored users"
        }
        $tableCount = (& docker exec $container psql -U postgres -d restore -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'")
        if ($LASTEXITCODE -ne 0) {
            Fail "Could not count restored public tables"
        }
        $userCountText = (($userCount -join "") -replace "\s+", "").Trim()
        $tableCountText = (($tableCount -join "") -replace "\s+", "").Trim()

        Write-Output "restore_drill=ok"
        Write-Output "alembic_version=$alembicText"
        Write-Output "users=$userCountText"
        Write-Output "public_tables=$tableCountText"
    }
    finally {
        if ($containerStarted) {
            & docker rm -f $container *> $null
        }
    }
}
finally {
    if ($tempDir -and (Test-Path -LiteralPath $tempDir)) {
        Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
