# Known Limitations

- Weight estimation is heuristic, not true visual weighing.
- USDA matching may be imperfect.
- Macro totals may be partial when USDA fields are missing.
- Advisor is rule-based and informational only, not medical advice.
- Vision is the only model-calling agent; the other agents use heuristic, tool, calculator, or rule-based brains.
- OpenRouter live smoke test is not verified yet.
- Live model comparison numbers are not verified yet.
- Local TLS/network/provider availability can affect live AI mode.
- `/correct-item` does not persist corrections to database history.
- There is no persistent correction history or draft/confirm flow yet.
- There is no user-facing delete/export flow for stored meal history yet.
- SQLite/local upload storage are MVP choices and are not a complete production data platform.
- The UI is functional but not fully polished.
- Open Food Facts exists as legacy code but is not part of the active MVP path.

