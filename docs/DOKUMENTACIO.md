# Raktárkezelő – CI/CD projekt dokumentáció

## 1. Áttekintés

A projekt egy egyszerű **raktárkezelő webalkalmazás**, amelyhez teljes (end-to-end) CI/CD folyamat
tartozik. A verziókezelés **Git** (GitHub repository), a CI/CD eszköz a **GitHub Actions**, az artifact
egy **Docker image**, amit a pipeline a **GitHub Container Registry-be (GHCR)** publikál, majd telepít a
**sandbox környezetbe**.

Minden `main` ágra történő `git push` automatikusan elindítja a folyamatot:

```
git push ──► [1. Lint + tesztek] ──► [2. Docker build + konténerteszt + push GHCR] ──► [3. Deploy sandbox + füstteszt]
                 ruff, pytest           artifact: ghcr.io/<user>/<repo>:<sha>              rollback hiba esetén
```

| Elem | Választott technológia |
|---|---|
| Alkalmazás | Python 3.12, Flask, SQLite, gunicorn |
| Verziókezelés | Git + GitHub |
| CI/CD | GitHub Actions (`.github/workflows/ci-cd.yml`) |
| Build artifact | Docker image (többlépcsős build, nem-root felhasználó, beépített HEALTHCHECK) |
| Artifact tároló | GitHub Container Registry (ghcr.io) |
| Sandbox / célkörnyezet | Docker konténer egy GitHub Actions runneren (GitHub-hosted vagy saját self-hosted) |

## 2. Az alkalmazás (üzleti funkciók)

Termékek nyilvántartása raktárkészlettel, egységárral és minimális készletszinttel.

- termék felvétele, lekérdezése, módosítása, törlése (CRUD);
- **készletmozgás**: bevételezés (+) és kiadás (−); a rendszer nem enged negatív készletet;
- **alacsony készlet jelzés**, ha a mennyiség ≤ minimális készlet;
- **statisztika**: termékek száma, összes darabszám, teljes készletérték, alacsony készletű termékek;
- egyszerű webes felület a `/` címen, REST API a `/api/...` alatt;
- üzemeltetési végpontok: `/health` (health check), `/version` (telepített verzió és commit).

### REST API

| Metódus | Útvonal | Leírás | Válasz |
|---|---|---|---|
| GET | `/health` | Állapot (DB elérés is) | 200 |
| GET | `/version` | Verzió + git commit | 200 |
| GET | `/api/products` | Terméklista | 200 |
| GET | `/api/products/{id}` | Egy termék | 200 / 404 |
| POST | `/api/products` | Új termék (`name`, `quantity`, `unit_price`, `min_stock`) | 201 / 400 / 409 |
| PATCH | `/api/products/{id}` | Mezők módosítása | 200 / 400 / 404 / 409 |
| POST | `/api/products/{id}/movements` | Készletmozgás (`{"delta": -5}`) | 200 / 400 / 404 |
| DELETE | `/api/products/{id}` | Törlés | 204 / 404 |
| GET | `/api/stats` | Raktárstatisztika | 200 |

Példa:

```bash
curl -X POST localhost:8080/api/products -H 'Content-Type: application/json' \
     -d '{"name":"Csavar M6","quantity":100,"unit_price":12.5,"min_stock":20}'
curl -X POST localhost:8080/api/products/1/movements -H 'Content-Type: application/json' -d '{"delta":-90}'
curl localhost:8080/api/stats
```

### Felépítés

```
devops-projekt/
├── app/
│   ├── __init__.py        # app factory, konfiguráció környezeti változókból
│   ├── db.py              # SQLite kapcsolat és séma
│   ├── inventory.py       # üzleti logika (validálás, készletmozgás, statisztika) – Flask-független
│   ├── routes.py          # REST API és webes felület
│   └── templates/index.html
├── tests/                 # pytest: egységtesztek (inventory) + integrációs tesztek (API)
├── scripts/
│   ├── deploy.sh          # telepítés health checkkel és automatikus rollbackkel
│   └── smoke_test.sh      # telepítés utáni füstteszt HTTP-n
├── .github/workflows/ci-cd.yml   # a pipeline definíciója
├── Dockerfile             # artifact leírása
├── docker-compose.yml     # helyi futtatás
├── requirements*.txt, pyproject.toml
└── docs/                  # dokumentáció, elevator pitch forgatókönyv
```

Az üzleti logika (`inventory.py`) szándékosan el van választva a webes rétegtől, így gyors,
adatbázis nélküli egységtesztekkel ellenőrizhető.

## 3. A CI/CD pipeline részletesen

A pipeline definíciója: `.github/workflows/ci-cd.yml`.

**Indítók (trigger):**
- `push` a `main` ágra → teljes folyamat (teszt → build → deploy);
- `pull_request` a `main` ágra → csak teszt és build (nem publikál, nem telepít);
- `workflow_dispatch` → kézi indítás a GitHub felületéről.

A `concurrency` beállítás biztosítja, hogy egy ágon egyszerre csak egy telepítés fusson.
Az alkalmazás verziója automatikusan `1.0.<futás sorszáma>`, a commit rövid hash-e pedig bekerül az
image-be (`/version` végpont), így a telepített példány mindig visszakövethető a forráskódig.

### 1. job – Lint és tesztek (`test`)
1. kód letöltése (`actions/checkout`);
2. Python 3.12 + pip cache;
3. `ruff check .` – statikus kódellenőrzés; hiba esetén a pipeline megáll;
4. `pytest` – 30 egység- és integrációs teszt, lefedettségméréssel (~97%);
5. a `junit.xml` és `coverage.xml` eredmények workflow artifactként letölthetők.

### 2. job – Build és publikálás (`build`)
1. image név: `ghcr.io/<owner>/<repo>:<commit-sha>` és `:latest` (a név kisbetűsítve, ahogy a GHCR megköveteli);
2. `docker build` – többlépcsős build; a verzió és a commit build-argumentumként kerül be;
3. **konténerteszt**: a frissen épült image elindítása, megvárjuk a `healthy` állapotot, majd lefut a
   füstteszt – így csak működő image kerülhet a registrybe;
4. bejelentkezés a GHCR-be a beépített `GITHUB_TOKEN`-nel (nincs szükség külön titkos kulcsra);
5. `docker push` – **ez a telepíthető artifact**. A tag a commit hash, így minden verzió megmarad
   és bármikor visszaállítható.

### 3. job – Telepítés a sandbox környezetbe (`deploy`)
1. a runner letölti (`docker pull`) a build jobban publikált image-et;
2. `scripts/deploy.sh`:
   - feljegyzi az éppen futó verziót,
   - leállítja a régi konténert, elindítja az újat (`--restart unless-stopped`, port 8080, adatok
     a `raktarkezelo-data` nevesített volume-ban, így a verziók között megmaradnak),
   - megvárja a Docker HEALTHCHECK `healthy` állapotát,
   - **ha az új verzió nem egészséges, automatikusan visszaállítja az előzőt**, és a job hibával zárul;
3. `scripts/smoke_test.sh` – végighívja az üzleti funkciókat a telepített példányon (health, verzió,
   felület, termék létrehozás, készletkiadás, alacsony készlet jelzés, túlkiadás elutasítása,
   statisztika, takarítás). **Ez igazolja a Definition of Done-t**: az artifact elindult a
   célkörnyezetben és elérhetővé tette az üzleti funkcióit;
4. összefoglaló a futás oldalán (image, runner, elérhetőség).

A job a GitHub `sandbox` nevű **environment**-jét használja, így a telepítések előzménye a repository
*Environments* / *Deployments* oldalán is látszik (ide igény esetén jóváhagyási lépés is tehető).

### Sandbox környezet – két üzemmód

| Mód | Beállítás | Jellemző |
|---|---|---|
| **Eldobható sandbox** (alapértelmezett) | nincs teendő | GitHub-hosted Ubuntu runner, minden futásnál tiszta környezet; a telepítést és a füstteszt eredményét a napló mutatja |
| **Tartós sandbox** | self-hosted runner + `DEPLOY_TARGET=self-hosted` repo változó | a saját gépen fut tovább az alkalmazás, böngészőből elérhető: http://localhost:8080 |

Self-hosted runner beállítása (bemutatóhoz ajánlott):
1. Docker Desktop telepítve és fut.
2. GitHub repo → *Settings → Actions → Runners → New self-hosted runner*, a megjelenő parancsokkal
   telepítsük és indítsuk el a runnert (`run.cmd` Windows-on, `run.sh` Linux/macOS-en).
   Windows-on a lépések Git Bash-sel futnak (`shell: bash`), ezért a Git for Windows legyen telepítve.
3. *Settings → Secrets and variables → Actions → Variables* → új változó: `DEPLOY_TARGET` = `self-hosted`.
4. Push után a deploy job a saját gépen fut, és az alkalmazás a http://localhost:8080 címen marad elérhető.

### 4. job (opcionális) – Telepítés publikus felhőbe (Render, ingyenes csomag)

Ha a sandbox telepítés sikeres, a pipeline ugyanazt az image-et a Render.com ingyenes szolgáltatására is
kiteszi, így az alkalmazás egy publikus URL-en bárki számára elérhető.

1. Render deploy hook meghívása az új image tagjével (`imgURL` paraméter);
2. várakozás, amíg a `/version` végpont az új commit hash-ét adja vissza (max. 10 perc);
3. ugyanaz a füstteszt fut le a publikus példányon.

Beállítás:
1. A GHCR-ben az image legyen **public** (GitHub profil → Packages → image → Package settings → Change visibility).
2. Render.com → *New → Web Service → Existing Image*, image: `ghcr.io/<owner>/<repo>:latest`, *Instance type*: **Free**.
3. A service *Settings → Deploy Hook* URL-jét mentsük a repóba secretként: `RENDER_DEPLOY_HOOK`.
4. A service publikus címét (pl. `https://raktarkezelo.onrender.com`) repo változóként: `RENDER_URL`.

Korlátok (ingyenes csomag): 15 perc inaktivitás után a szolgáltatás elalszik, az első kérés ~1 percig
tarthat; a fájlrendszer nem tartós, ezért az SQLite adatok újraindításkor/telepítéskor elvesznek.
Bemutatóhoz ez megfelelő.

## 4. Telepítés és futtatás lépésről lépésre

### Repository létrehozása és első push (Git)
```bash
git init -b main
git add .
git commit -m "Raktárkezelő alkalmazás és CI/CD pipeline"
git remote add origin https://github.com/<felhasznalo>/raktarkezelo.git
git push -u origin main
```
A push után a GitHub *Actions* fülön azonnal elindul a **CI/CD** workflow.

### Javasolt Git munkafolyamat
- új funkció külön ágon: `git checkout -b feature/<nev>`;
- Pull Request a `main` felé → a pipeline lefuttatja a teszteket és a buildet (telepítés nélkül);
- merge után a `main`-en a teljes pipeline lefut, és az új verzió kikerül a sandboxba;
- érdemes a *Settings → Branches* alatt branch protectiont beállítani, hogy csak zöld pipeline-nal lehessen merge-elni.

### Helyi futtatás pipeline nélkül
```bash
# fejlesztői mód
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt   # Windows: .venv\Scripts\pip
pytest
flask --app "app:create_app()" run

# konténerben, ugyanúgy, mint a sandboxban
docker compose up --build        # http://localhost:8080
bash scripts/smoke_test.sh http://localhost:8080
```

## 5. Hibakezelés és biztonság

- **Fail fast**: bármelyik lépés hibája megállítja a folyamatot; hibás kód nem kerül buildelésre, hibás image nem kerül publikálásra.
- **Rollback**: sikertelen health check esetén a `deploy.sh` visszaállítja az előző működő verziót.
- **Nyomon követhetőség**: commit hash az image tagben és a `/version` végponton; teszteredmények artifactként.
- **Konténer biztonság**: slim alap image, nem-root felhasználó (uid 10001), csak a futáshoz szükséges fájlok (`.dockerignore`).
- **Titkok**: nincs a repóban tárolt jelszó; a registry eléréshez a GitHub által futásonként kiadott `GITHUB_TOKEN` szolgál, minimális jogosultságokkal (`permissions`).
- **Bemenet-ellenőrzés**: minden API bemenet validált (típus, negatív érték, kötelező mezők, egyedi név), paraméterezett SQL lekérdezések.

## 6. Definition of Done – ellenőrzőlista

- [x] A forráskód Git repositoryban, `main` ágon.
- [x] Push hatására a pipeline automatikusan elindul.
- [x] Build: Docker image készül.
- [x] Teszt: lint + 30 automatikus teszt + konténerteszt.
- [x] Artifact: verziózott image a GHCR-ben.
- [x] Deploy: az image telepítésre kerül a sandbox környezetben.
- [x] Az alkalmazás elindul (`healthy`), és a füstteszt igazolja, hogy az üzleti funkciók elérhetők.
