# Raktárkezelő – DevOps CI/CD projekt

Egyszerű raktárkezelő webalkalmazás (Flask + SQLite) teljes CI/CD folyamattal GitHub Actions alatt:
**lint + teszt → Docker image build + konténerteszt → publikálás a GHCR-be → telepítés a sandbox
környezetbe + füstteszt (automatikus rollbackkel)**.

- Részletes dokumentáció: [docs/DOKUMENTACIO.md](docs/DOKUMENTACIO.md)
- Pipeline: [.github/workflows/ci-cd.yml](.github/workflows/ci-cd.yml)

## Gyorsindítás

```bash
docker compose up --build          # http://localhost:8080
bash scripts/smoke_test.sh         # üzleti funkciók ellenőrzése
```

Fejlesztés:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt     # Windows: .venv\Scripts\pip
ruff check . && pytest
```
