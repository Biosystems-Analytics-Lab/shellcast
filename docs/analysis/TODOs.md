# Analysis future work

> [← Index](README.md) · [7. Development](07-DEVELOPMENT.md) · Project index: [README.md](../../README.md#6-future-work)

## Input data updates

Growing-area and lease boundary inputs change when partner agencies publish new exports. Today updates are **manual** (replace shapefiles under `data/pqpf/{nc,sc,fl}/inputs/` and adjust `analysis_settings.ini` as needed).

- [ ] Document and regularize the per-state input refresh process (sources, expected files, QA checks)
- [ ] Consider automating fetch → process → deploy when upstream endpoints are stable enough
- [ ] Consider an open-source GIS stack for any future automated prep workflow (see [04-DATA_PREP_README.md](04-DATA_PREP_README.md))
