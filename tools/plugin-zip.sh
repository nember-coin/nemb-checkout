#!/bin/sh
# Makes the zip of the WooCommerce plugin from a commit or tag, not from the files in the folder.
# Usage: tools/plugin-zip.sh <tag or commit> <folder for the zip>
set -e
REF=${1:?tag or commit}; OUT=${2:?folder}; P=woocommerce/nemb-checkout-woocommerce
V=$(git show "$REF:$P/nemb-checkout-woocommerce.php" | sed -n 's/^ \* Version: //p' | tr -d '\r')
git -c core.autocrlf=false archive --format=zip --mtime="$(git log -1 --format=%cI "$REF")" \
  --prefix=nemb-checkout-woocommerce/ -o "$OUT/nemb-checkout-woocommerce-$V.zip" "$REF:$P"
echo "$OUT/nemb-checkout-woocommerce-$V.zip"
