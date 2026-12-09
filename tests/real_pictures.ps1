# Pictures written by ANOTHER encoder - GDI+ through System.Drawing - for tests/image_file_runner.cpp:
# a JPEG the way a camera or a paint program writes it (4:2:0, its own Huffman tables, quality 95), the
# same with an EXIF orientation, a PNG with fully transparent and fully opaque pixels, a GIF, a TIFF and
# a 24-bit BMP.  Beside every picture goes what GDI+ itself reads back from the file ("<name>.raw":
# BGRA, 4 bytes per pixel, top-down), so that the reader under test is judged against a decoder that is
# not its own.  For the picture with an orientation the expected pixels are those of the file after
# GDI+'s own RotateFlip - no table of what the orientation means is in here.
#     powershell -NoProfile -ExecutionPolicy Bypass -File tests/real_pictures.ps1 <folder> <a jpeg with an EXIF orientation of 6>
# (the second argument lends the EXIF property: System.Drawing has no public way to make one)
param([Parameter(Mandatory = $true)][string]$Folder, [Parameter(Mandatory = $true)][string]$OrientationSource)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

function New-Scene([int]$w, [int]$h) {
    # gradients, colour discs, thin lines and text: nothing that fits an 8 x 8 block, plenty of edges
    $bmp = New-Object System.Drawing.Bitmap($w, $h, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $rect = New-Object System.Drawing.Rectangle(0, 0, $w, $h)
    $mode = [System.Drawing.Drawing2D.LinearGradientMode]::ForwardDiagonal
    $brush = New-Object System.Drawing.Drawing2D.LinearGradientBrush($rect, [System.Drawing.Color]::White, [System.Drawing.Color]::Black, $mode)
    $g.FillRectangle($brush, $rect)
    $brush.Dispose()
    $names = @('Red', 'Lime', 'Blue', 'Yellow', 'Fuchsia', 'Aqua')
    for ($i = 0; $i -lt 6; $i++) {
        $b = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromName($names[$i]))
        $g.FillEllipse($b, [int]($w * $i / 6), [int]($h / 4), [int]($w / 6), [int]($h / 2))
        $b.Dispose()
    }
    $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::Black, 3)
    for ($y = 0; $y -lt $h; $y += 9) { $g.DrawLine($pen, 0, $y, $w, ($h - $y)) }
    $pen.Dispose()
    $font = New-Object System.Drawing.Font('Arial', 11, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $g.DrawString('Yukikaze', $font, [System.Drawing.Brushes]::White, 3, 3)
    $g.DrawString('0123456789', $font, [System.Drawing.Brushes]::Black, 3, ($h - 16))
    $font.Dispose()
    $g.Dispose()
    return $bmp
}

function New-SceneWithHoles([int]$w, [int]$h) {
    # fully transparent or fully opaque everywhere (no anti-aliasing, no soft brushes), so that the
    # expected colour of every pixel does not depend on how a reader blends
    $bmp = New-Object System.Drawing.Bitmap($w, $h, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::None
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::Half
    $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighSpeed
    $b = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 200, 40, 160))
    $g.FillRectangle($b, 5, 7, ($w - 10), ($h / 2))
    $b.Dispose()
    $b = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 20, 90, 220))
    $g.FillEllipse($b, ($w / 4), ($h / 3), ($w / 2), ($h / 3))
    $b.Dispose()
    $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(255, 0, 128, 0), 2)
    $g.DrawRectangle($pen, 2, 2, ($w - 5), ($h - 5))
    $pen.Dispose()
    $g.Dispose()
    return $bmp
}

function Save-Raw([System.Drawing.Bitmap]$bmp, [string]$path) {
    $rect = New-Object System.Drawing.Rectangle(0, 0, $bmp.Width, $bmp.Height)
    $format = [System.Drawing.Imaging.PixelFormat]::Format32bppArgb
    $data = $bmp.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly, $format)
    try {
        $bytes = New-Object byte[] ($data.Stride * $bmp.Height)
        [System.Runtime.InteropServices.Marshal]::Copy($data.Scan0, $bytes, 0, $bytes.Length)
        [System.IO.File]::WriteAllBytes($path, $bytes)
    } finally { $bmp.UnlockBits($data) }
}

function Read-Back([string]$path) {
    # what GDI+ makes of the saved file; (a clone, because FromImage keeps the file locked)
    $held = [System.Drawing.Bitmap]::FromFile($path)
    try { return $held.Clone() } finally { $held.Dispose() }
}

function Save-Jpeg([System.Drawing.Bitmap]$bmp, [string]$path) {
    $codecs = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders()
    $codec = $codecs | Where-Object { $_.MimeType -eq 'image/jpeg' }
    $parameters = New-Object System.Drawing.Imaging.EncoderParameters(1)
    $parameters.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]95)
    $bmp.Save($path, $codec, $parameters)
}

$w, $h = 97, 61
$scene = New-Scene $w $h
try {
    Save-Jpeg $scene (Join-Path $Folder 'gdiplus.jpg')
    $again = Read-Back (Join-Path $Folder 'gdiplus.jpg')
    try { Save-Raw $again (Join-Path $Folder 'gdiplus.jpg.raw') } finally { $again.Dispose() }

    # the EXIF orientation (tag 274) copied from the file given, set to 6, and written with the picture.
    # One SHORT, as a camera writes it: the property lent has a four-byte length (GDI+ pads what it hands
    # out), which saved as it is makes the tag count TWO shorts - a file no camera writes.
    $lender = [System.Drawing.Bitmap]::FromFile($OrientationSource)
    try { $property = $lender.GetPropertyItem(274) } finally { $lender.Dispose() }
    $property.Len = 2
    $property.Value = [byte[]](6, 0)
    $scene.SetPropertyItem($property)
    Save-Jpeg $scene (Join-Path $Folder 'gdiplus_turn6.jpg')
    $again = Read-Back (Join-Path $Folder 'gdiplus_turn6.jpg')
    try {
        $turned = $again.Clone()
        try {
            $turned.RotateFlip([System.Drawing.RotateFlipType]::Rotate90FlipNone)
            Save-Raw $turned (Join-Path $Folder 'gdiplus_turn6.jpg.raw')
        } finally { $turned.Dispose() }
    } finally { $again.Dispose() }
} finally { $scene.Dispose() }

$holes = New-SceneWithHoles 64 48
try {
    $holes.Save((Join-Path $Folder 'gdiplus.png'), [System.Drawing.Imaging.ImageFormat]::Png)
    $again = Read-Back (Join-Path $Folder 'gdiplus.png')
    try { Save-Raw $again (Join-Path $Folder 'gdiplus.png.raw') } finally { $again.Dispose() }
} finally { $holes.Dispose() }

$plain = New-Scene $w $h
try {
    foreach ($kind in @(@('bmp', [System.Drawing.Imaging.ImageFormat]::Bmp), @('gif', [System.Drawing.Imaging.ImageFormat]::Gif), @('tif', [System.Drawing.Imaging.ImageFormat]::Tiff))) {
        $path = Join-Path $Folder ('gdiplus.' + $kind[0])
        $plain.Save($path, $kind[1])
        $again = Read-Back $path
        try { Save-Raw $again ($path + '.raw') } finally { $again.Dispose() }
    }
} finally { $plain.Dispose() }

# what the runner is to check: "<name> <width> <height> <tolerance per channel>" - the size as GDI+
# shows the file (for the turned one: after its turn), so that 97x61 and 61x97 cannot pass for each
# other; lossy formats get a few levels.
$lines = @()
foreach ($file in @('gdiplus.jpg', 'gdiplus_turn6.jpg', 'gdiplus.png', 'gdiplus.bmp', 'gdiplus.gif', 'gdiplus.tif')) {
    $tolerance = if ($file.EndsWith('.jpg')) { 4 } else { 0 }
    $held = [System.Drawing.Bitmap]::FromFile((Join-Path $Folder $file))
    try {
        if ($file -eq 'gdiplus_turn6.jpg') { $held.RotateFlip([System.Drawing.RotateFlipType]::Rotate90FlipNone) }
        $lines += ('{0} {1} {2} {3}' -f $file, $held.Width, $held.Height, $tolerance)
    } finally { $held.Dispose() }
}
[System.IO.File]::WriteAllLines((Join-Path $Folder 'raw.txt'), $lines)
Write-Output ('real pictures written to ' + $Folder)
