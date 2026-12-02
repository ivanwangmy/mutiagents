#!/bin/sh
set -eu

INPUT=/work/input/source.pptx
OUTPUT=/work/output
PROFILE=/tmp/libreoffice-profile
MAX_OUTPUT_BYTES=${MAX_OUTPUT_BYTES:-209715200}

mkdir -p "$OUTPUT" "$PROFILE"
libreoffice \
    -env:UserInstallation=file:///tmp/libreoffice-profile \
    --headless --nologo --nodefault --nolockcheck --norestore \
    --convert-to pdf --outdir "$OUTPUT" "$INPUT"

PDF="$OUTPUT/source.pdf"
if [ ! -s "$PDF" ]; then
    echo "LibreOffice 未生成 PDF" >&2
    exit 20
fi

PAGES=$(pdfinfo "$PDF" | sed -n 's/^Pages:[[:space:]]*//p')
case "$PAGES" in
    ''|*[!0-9]*) echo "无法读取 PDF 页数" >&2; exit 21 ;;
esac

PAGE=1
while [ "$PAGE" -le "$PAGES" ]; do
    pdftoppm -f "$PAGE" -l "$PAGE" -singlefile -r 120 -png \
        "$PDF" "$OUTPUT/slide-$PAGE"
    OUTPUT_KB=$(du -sk "$OUTPUT" | cut -f1)
    if [ "$OUTPUT_KB" -gt $((MAX_OUTPUT_BYTES / 1024)) ]; then
        echo "渲染输出超过大小上限" >&2
        exit 22
    fi
    PAGE=$((PAGE + 1))
done
rm -f "$PDF"
