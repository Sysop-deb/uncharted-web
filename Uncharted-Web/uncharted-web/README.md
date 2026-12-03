# Uncharted Web — Beyond the Algorithm

## Testare locală (Windows)
Extrage ZIP-ul. Deschide folderul uncharted-web în VS Code. Folosește Live Server sau deschide terminalul în folder și rulează `python -m http.server 8000`, apoi vizitează http://localhost:8000. Nu deschide index.html prin dublu click: fetch necesită HTTP.

## Publicare gratuită
1. Creează un repository public pe https://github.com/new, de exemplu uncharted-web.
2. Încarcă **conținutul** folderului (index.html, css, js, data, assets, .nojekyll, README.md) în rădăcina repository-ului. Păstrează subfolderele.
3. Settings → Pages → Deploy from a branch → main → / (root) → Save.
4. Așteaptă publicarea. URL-ul va fi https://USERNAME.github.io/uncharted-web/.

## Actualizare
Editează data/websites.json. Fiecare intrare are ID numeric unic, name, url, category, description, distinctive, tags (array), articles (array de obiecte title și url). Păstrează ID-urile existente pentru a nu pierde asocierea favoritelor. Commit și push pe main.

## Limitări
Directorul include 16 intrări inițiale, nu indexul complet. Linkurile nu au fost reverificate live. Deep Stumble are un singur eseu inițial; adaugă altele în JSON. Favoritele, tema și istoricul sunt locale browserului. Nu există backend sau conturi. Ilustrația SVG este inclusă local. Nu există dependențe externe. Verifică interfața într-un browser înainte de publicare.
