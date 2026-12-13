# Repository configuration

| Path | Role |
|------|------|
| `config.yaml.example` | Template for local dashboard/bot config (secrets stay out of git) |
| `dashboard_users.yaml` | Dashboard auth users template |
| `hlm_modular_v2/` | HLM Modular V2 worktree policy (no production secrets) |

Production HLM flags and secrets: systemd drop-ins under `~/.config/systemd/user/dashboard.service.d/` only.