# Marketing Budget & Creative Orchestration Agent

## Architecture
- `tools.py`: Deterministic SQLite data loader enforcing the `as_of` reporting cutoff and loading local creative media assets.
- `schemas.py`: Pydantic output schemas matching the `output.csv` contract.
- `agent.py`: Multimodal Gemini 2.5 Pro agent with deterministic budget reconciliation, scope eligibility, and secondary metric guardrails.
- `main.py`: Multi-threaded runner producing `output.csv` and per-case execution traces.
- `evaluator.py`: Evaluation pipeline producing `evaluation/evaluation.md` and `evaluation/usage_report.md`.

## Setup & Execution (Windows PowerShell)
```powershell
python -m venv .venv
Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process
.\.venv\Scripts\Activate.ps1
pip install -r code\requirements.txt
$env:GEMINI_API_KEY="YOUR_KEY"

# 1. Sample evaluation
python code\main.py --input dataset\sample_marketing_requests.csv --output sample_pred.csv --traces-dir code\sample_traces
python code\evaluator.py --requests dataset\sample_marketing_requests.csv --traces code\sample_traces --golden dataset\sample_output.csv

# 2. Full run & evaluation
python code\main.py
python code\evaluator.py