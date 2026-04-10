param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $RemainingArgs
)

$ScriptPath = Join-Path $PSScriptRoot "context_vault.py"
& python $ScriptPath @RemainingArgs
exit $LASTEXITCODE
