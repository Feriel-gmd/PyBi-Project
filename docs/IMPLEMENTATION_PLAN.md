# Implementation plan

## Starting point
- `PyBi-Project` is a fresh, empty Git repository.
- Build a new FastAPI service with HTML/CSS/JavaScript; do not depend on Streamlit or other project source.
- Keep the supplied Precision Slate design direction (dark default, high-contrast light toggle, semantic colors, Inter and JetBrains Mono).

## Stages
1. Project lifecycle and local workspace: create/list/open/rename/delete, search, recent activity, archive import/export.
2. Dataset hub: CSV/XLS/XLSX single and multi-file preview/import, project choice or automatic project creation, stable dataset identity, immutable original, checksums, version history, active version, safe export and deletion.
3. Analysis workflows: quality profiling, preparation that writes a new version, EDA, visualizations and saved dashboards.
4. Advanced analytics and ML: scoped runs and metadata bound to dataset/version/checksum; safe artifact handling.
5. Lineage/reports, security hardening, regression coverage, run instructions and known limitations.

Dataset merging and merge UI are excluded at the user's direction. Build each stage on the same project catalog and dataset context. The original source file is never modified by later operations.
