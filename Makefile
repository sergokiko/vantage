# Drone Locator - common tasks. Python via uv (apps/server), TypeScript via npm workspaces.
SERVER := apps/server
UV := uv --directory $(SERVER)

.PHONY: setup dev-demo dev-server dev-client check check-server check-client test-slow coverage e2e eval eval-photos eval-real contract demo-media docker deploy

setup:            ## install everything
	$(UV) sync --no-build
	npm install

dev-demo:         ## backend in demo mode (synthetic city, no keys) - run `make dev-client` alongside
	cd $(SERVER) && LOCATOR_DEMO=1 LOCATOR_DATA_DIR=./var/demo uv run uvicorn locator.root.main:app --reload --port 8000

dev-server:       ## backend with real keys from apps/server/.env
	cd $(SERVER) && uv run uvicorn locator.root.main:app --reload --port 8000

dev-client:       ## frontend on http://localhost:5173 (proxies /api to :8000)
	npm run dev -w apps/client

check: check-server check-client  ## every fast gate

check-server:
	$(UV) run ruff check src tests eval scripts
	$(UV) run ruff format --check src tests eval scripts
	$(UV) run mypy
	$(UV) run lint-imports
	$(UV) run pytest -m "not slow" -q

check-client:
	npm run typecheck -w apps/client
	npm run lint -w apps/client
	npm run test -w apps/client

test-slow:        ## rendering, matching and API end-to-end tests (CPU, ~2 min)
	$(UV) run pytest -m slow

coverage:         ## the whole server suite with the 80% coverage gate, as CI runs it (~2 min)
	$(UV) run pytest --cov --cov-report=term-missing:skip-covered

e2e:              ## browser tests against demo mode
	npm run e2e

eval:             ## synthetic accuracy benchmark -> docs/accuracy-synthetic.md (~4 min, CPU)
	$(UV) run python eval/run_eval.py --synthetic 20 --out ../../docs/accuracy-synthetic.md

eval-photos:      ## download the real-photo set (29 CC-licensed DJI photos from Wikimedia Commons, ~30 MB)
	$(UV) run python scripts/fetch_eval_photos.py eval/commons_photos.txt ../../ops/eval/data/real --headers ../../ops/eval/data/headers

eval-real:        ## accuracy on real photos: with a pin, then fully automatic (needs tiles + Anthropic keys; ~1 h)
	$(UV) run python eval/run_eval.py --photos ../../ops/eval/data/real --out ../../docs/accuracy-real.md
	$(UV) run python eval/run_eval.py --photos ../../ops/eval/data/real --auto --out ../../docs/accuracy-real-auto.md

contract:         ## regenerate the OpenAPI contract and client types
	$(UV) run python scripts/export_openapi.py ../../packages/api-contract/openapi.json
	npm run contract -w apps/client

demo-media:       ## synthetic demo photo/video/SRT with ground truth
	$(UV) run python scripts/make_demo_media.py ../../demo-media

docker:
	docker compose -f ops/docker/compose.yml up --build

deploy:           ## put this working copy live with HTTPS and a login: make deploy SERVER=root@SERVER_IP
	ops/deploy/deploy.sh $(SERVER)
