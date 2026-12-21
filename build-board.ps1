$ErrorActionPreference = 'Stop'
if (!$env:IDF_PATH) { throw 'Run this from an activated ESP-IDF environment.' }
$env:IDF_TARGET = 'esp32s3'
$env:IDF_COMPONENT_MANAGER = '0'
& python "$env:IDF_PATH/tools/idf.py" -C "$PSScriptRoot/board" -B "$PSScriptRoot/out/esp" build
exit $LASTEXITCODE
