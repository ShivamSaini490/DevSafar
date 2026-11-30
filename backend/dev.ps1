[CmdletBinding()]
param(
    [switch]$SkipDependencies,
    [ValidateRange(1024, 65535)][int]$BackendPort
)

& (Join-Path $PSScriptRoot '..\dev.ps1') -BackendOnly @PSBoundParameters
