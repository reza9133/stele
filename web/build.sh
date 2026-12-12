set -e
rm -rf dist; mkdir -p dist; cp -r public/. dist/; cp src/style.css dist/assets/
npx esbuild src/app.js --bundle --minify --format=esm --outfile=dist/assets/app.js
for p in index:home:Court charters:charters:Charters act:act:Actions docs:docs:Documentation demo:demo:Demo; do
 IFS=: read f g t <<< "$p"; D="Stele is an on-chain charter court on GenLayer: validators rule on cases under a written charter and final rulings become precedent."
 printf '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stele · %s</title><meta name="description" content="%s"><meta property="og:title" content="Stele · %s"><meta property="og:description" content="%s"><meta name="twitter:card" content="summary"><link rel="icon" href="assets/logo.svg"><link rel="stylesheet" href="assets/style.css"><body data-page="%s"><noscript>Enable JavaScript to use Stele.</noscript><script type="module" src="assets/app.js"></script></body></html>' "$t" "$D" "$t" "$D" $g > dist/$f.html
done
