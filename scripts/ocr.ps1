param(
    [string]$Path = "",
    [switch]$Daemon
)

$ErrorActionPreference = "Stop"

try {
    [Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
}
catch {
    # Non-console hosts may not expose these properties.
}

function Write-JsonError([string]$Message) {
    $payload = @{ error = $Message } | ConvertTo-Json -Compress
    [Console]::Out.WriteLine($payload)
    [Console]::Out.Flush()
}

function Write-JsonFatal([string]$Message) {
    $payload = @{ fatal = $Message } | ConvertTo-Json -Compress
    [Console]::Out.WriteLine($payload)
    [Console]::Out.Flush()
}

try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
    $null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
    $null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
    $null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime]
    $null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq "AsTask" -and
            $_.GetParameters().Count -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq "IAsyncOperation``1"
        })[0]

    function Await($WinRtTask, $ResultType) {
        $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
        $task = $asTask.Invoke($null, @($WinRtTask))
        $task.Wait(-1) | Out-Null
        return $task.Result
    }

    function Get-RectValues($Rect) {
        if ($null -eq $Rect) {
            return @(0.0, 0.0, 0.0, 0.0)
        }
        if ($Rect -is [System.Array]) {
            return @([double]$Rect[0], [double]$Rect[1], [double]$Rect[2], [double]$Rect[3])
        }
        return @([double]$Rect.X, [double]$Rect.Y, [double]$Rect.Width, [double]$Rect.Height)
    }

    $engine = $null
    $lang = New-Object Windows.Globalization.Language("zh-Hant-TW")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
    if ($null -eq $engine) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }
    if ($null -eq $engine) {
        throw "No Windows OCR engine is available. Install the zh-Hant-TW language pack."
    }

    function Invoke-Ocr([string]$ImagePath) {
        if (-not (Test-Path -LiteralPath $ImagePath)) {
            throw "Image not found: $ImagePath"
        }

        $stream = $null
        $bitmap = $null
        try {
            $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
            $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
            $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
            $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
            $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

            $lines = @()
            foreach ($line in $result.Lines) {
                $words = @()
                $minX = [double]::MaxValue
                $minY = [double]::MaxValue
                $maxX = [double]::MinValue
                $maxY = [double]::MinValue

                foreach ($word in $line.Words) {
                    $rect = Get-RectValues $word.BoundingRect
                    $x = $rect[0]
                    $y = $rect[1]
                    $w = $rect[2]
                    $h = $rect[3]
                    if ($x -lt $minX) { $minX = $x }
                    if ($y -lt $minY) { $minY = $y }
                    if (($x + $w) -gt $maxX) { $maxX = $x + $w }
                    if (($y + $h) -gt $maxY) { $maxY = $y + $h }
                    $words += [ordered]@{
                        text = [string]$word.Text
                        x    = [int][math]::Round($x)
                        y    = [int][math]::Round($y)
                        w    = [int][math]::Round($w)
                        h    = [int][math]::Round($h)
                    }
                }

                if ($words.Count -eq 0) {
                    continue
                }

                $lines += [ordered]@{
                    text  = [string]$line.Text
                    x     = [int][math]::Round($minX)
                    y     = [int][math]::Round($minY)
                    w     = [int][math]::Round($maxX - $minX)
                    h     = [int][math]::Round($maxY - $minY)
                    words = $words
                }
            }

            $payload = [ordered]@{
                engine = [string]$engine.RecognizerLanguage.LanguageTag
                width  = [int]$bitmap.PixelWidth
                height = [int]$bitmap.PixelHeight
                lines  = $lines
            }
            return ($payload | ConvertTo-Json -Depth 8 -Compress)
        }
        finally {
            if ($null -ne $bitmap -and $bitmap -is [System.IDisposable]) {
                $bitmap.Dispose()
            }
            if ($null -ne $stream) {
                $stream.Dispose()
            }
        }
    }

    if (-not $Daemon -and -not [string]::IsNullOrWhiteSpace($Path)) {
        try {
            $json = Invoke-Ocr $Path
            [Console]::Out.WriteLine($json)
            [Console]::Out.Flush()
        }
        catch {
            Write-JsonError $_.Exception.Message
            exit 1
        }
        exit 0
    }

    while ($null -ne ($line = [Console]::In.ReadLine())) {
        if ([string]::IsNullOrWhiteSpace($line)) {
            continue
        }
        if ($line.Trim() -eq "EXIT") {
            break
        }
        try {
            $json = Invoke-Ocr $line.Trim()
            [Console]::Out.WriteLine($json)
            [Console]::Out.Flush()
        }
        catch {
            Write-JsonError $_.Exception.Message
        }
    }
}
catch {
    Write-JsonFatal $_.Exception.Message
    exit 1
}
