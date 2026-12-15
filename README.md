# Raktárkezelő – DevOps CI/CD projekt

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
└── requirements*.txt, pyproject.toml
```

Az üzleti logika (`inventory.py`) szándékosan el van választva a webes rétegtől, így gyors,
adatbázis nélküli egységtesztekkel ellenőrizhető.

## 3. A CI/CD pipeline részletesen

A pipeline definíciója: [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml).

**Indítók (trigger):**
- `push` a `main` ágra → teljes folyamat (teszt → build → deploy);
- `pull_request` a `main` ágra → csak teszt és build (nem publikál, nem telepít);
- `workflow_dispatch` → kézi indítás a GitHub felületéről (*Actions → CI/CD → Run workflow*).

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
2. `docker build` – többlépcsős build; a verzió és a commit build-argumentumként kerül be, az
   `org.opencontainers.image.source` címke pedig a GHCR csomagot a repositoryhoz köti;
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
*Environments* / *Deployments* oldalán is látszik.

### Sandbox környezet – két üzemmód

| Mód | Beállítás | Jellemző |
|---|---|---|
| **Eldobható sandbox** (alapértelmezett) | nincs teendő | GitHub-hosted Ubuntu runner, minden futásnál tiszta környezet; a telepítést és a füstteszt eredményét a napló mutatja. A job végén a runner megszűnik, ezért böngészőből nem érhető el. |
| **Tartós sandbox** | self-hosted runner + `DEPLOY_TARGET=self-hosted` repo változó | a saját gépen fut tovább az alkalmazás, böngészőből elérhető: http://localhost:8080 |

## 4. Kipróbálás

### A) A kész artifact (Docker image) futtatása
A pipeline által publikált image nyilvános, bejelentkezés nélkül letölthető. Docker birtokában egyetlen
paranccsal elindítható:

```bash
docker run -d -p 8080:8000 --name raktarkezelo ghcr.io/kornel0226/devops-ci-cd-assignment:latest
```

Ezután az alkalmazás a **http://localhost:8080** címen érhető el. A `:latest` tag a legutóbbi sikeres
pipeline által publikált verzió; egy adott verzió a commit hash-ével is futtatható (pl. `:8f43d0e`).
Leállítás és törlés: `docker rm -f raktarkezelo`.

### B) Saját futtatás GitHub-hosted sandboxban
1. **Fork** a repositoryról.
2. A forkban az *Actions* fülön a workflow-k engedélyezése (*I understand my workflows, go ahead and enable them*).
3. *Settings → Actions → General → Workflow permissions* → **Read and write permissions** → Save
   (a GHCR-be történő publikáláshoz kell).
4. *Actions → CI/CD → Run workflow*. A teljes pipeline lefut; az image a fork tulajdonosának GHCR
   tárhelyére kerül, a sandbox telepítés és a füstteszt a GitHub runnerén fut.

A pipeline-ban nincs felhasználóhoz kötött beállítás: az image neve a repository nevéből képződik,
titkos kulcs nem kell.

### C) Tartós sandbox a saját gépen (self-hosted runner)
A B) lépései után:
1. **Docker Desktop** telepítve és fut (Windows-on a **Git for Windows** is legyen telepítve, mert a
   lépések `bash`-sel futnak).
2. *Settings → Actions → Runners → New self-hosted runner* → operációs rendszer kiválasztása, majd a
   megjelenő parancsok futtatása egy üres mappában (pl. `C:\actions-runner`). A `config.cmd` kérdéseire
   Enter (alapértékek); a *„Would you like to run the runner as service?”* kérdésre **N** – szolgáltatásként
   a runner más felhasználóval futna, és nem érné el a Docker Desktopot.
3. A runner indítása: `run.cmd` (Windows) vagy `./run.sh` (Linux/macOS) – akkor jó, ha kiírja:
   *Listening for Jobs*. Az ablak maradjon nyitva.
4. *Settings → Secrets and variables → Actions → Variables* → új változó: `DEPLOY_TARGET` = `self-hosted`.
5. *Actions → CI/CD → Run workflow*. A deploy job ezután a saját gépen fut, az alkalmazás a
   **http://localhost:8080** címen marad elérhető, és minden push után frissül.

Megjegyzések:
- a 8080-as portnak szabadnak kell lennie;
- a `DEPLOY_TARGET` változó törlésével a pipeline visszaáll a GitHub-hosted sandboxra
  (bekapcsolt változó, de nem futó runner esetén a deploy job várakozik);
- biztonság: a deploy job `pull_request` eseményre nem fut, így idegen pull request kódja nem kerül a
  self-hosted gépre; a teszt és build jobok mindig GitHub-hosted runneren futnak.

### D) Helyi futtatás pipeline nélkül
```bash
# konténerben, ugyanúgy, mint a sandboxban
docker compose up --build                       # http://localhost:8080
bash scripts/smoke_test.sh http://localhost:8080

# fejlesztői mód
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # Windows: .venv\Scripts\pip
ruff check . && pytest
flask --app "app:create_app()" run
```

## 5. Git munkafolyamat

- új funkció külön ágon: `git checkout -b feature/<nev>`;
- Pull Request a `main` felé → a pipeline lefuttatja a teszteket és a buildet (telepítés nélkül);
- merge után a `main`-en a teljes pipeline lefut, és az új verzió kikerül a sandboxba;
- *Settings → Branches* alatt branch protection állítható be, hogy csak zöld pipeline-nal lehessen merge-elni.

## 6. Hibakezelés és biztonság

- **Fail fast**: bármelyik lépés hibája megállítja a folyamatot; hibás kód nem kerül buildelésre, hibás image nem kerül publikálásra.
- **Rollback**: sikertelen health check esetén a `deploy.sh` visszaállítja az előző működő verziót.
- **Nyomon követhetőség**: commit hash az image tagben és a `/version` végponton; teszteredmények artifactként.
- **Konténer biztonság**: slim alap image, nem-root felhasználó (uid 10001), csak a futáshoz szükséges fájlok (`.dockerignore`).
- **Titkok**: nincs a repóban tárolt jelszó; a registry eléréshez a GitHub által futásonként kiadott `GITHUB_TOKEN` szolgál, minimális jogosultságokkal (`permissions`).
- **Bemenet-ellenőrzés**: minden API bemenet validált (típus, negatív érték, kötelező mezők, egyedi név), paraméterezett SQL lekérdezések.

## 7. Definition of Done – ellenőrzőlista

- [x] A forráskód Git repositoryban, `main` ágon.
- [x] Push hatására a pipeline automatikusan elindul.
- [x] Build: Docker image készül.
- [x] Teszt: lint + 30 automatikus teszt + konténerteszt.
- [x] Artifact: verziózott image a GHCR-ben.
- [x] Deploy: az image telepítésre kerül a sandbox környezetben.
- [x] Az alkalmazás elindul (`healthy`), és a füstteszt igazolja, hogy az üzleti funkciók elérhetők.
