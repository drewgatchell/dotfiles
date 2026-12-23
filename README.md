# Dotfiles

Portable dotfiles repository using Ansible for system provisioning. Supports macOS (Intel/ARM) and Linux.

## Quick Start

### Fresh Machine (curl | bash)

```bash
curl -sL https://raw.githubusercontent.com/drewgatchell/dotfiles/main/setup.sh | bash
```

> **Note:** The setup script will prompt for confirmation before making changes.

### Existing Clone

```bash
cd ~/.dotfiles
make install
```

Or run specific roles:

```bash
make install TAGS=shell,git
```

See all available commands:

```bash
make help
```

## What Gets Installed

### macOS (via Homebrew)

- **CLI Tools:** fastfetch, starship, jq, fzf, ripgrep, zellij
- **Development:** git, gh, pipx, uv (Python), bitwarden-cli
- **Casks:** ghostty, google-cloud-sdk, jetbrains-toolbox, zed

### Linux (via apt + installers)

- **System:** build-essential, curl, git, unzip, zsh, fzf, ripgrep, jq
- **Via Installers:** starship, zellij (pinned GitHub release)
- **Rex server:** vendor apt repo (pinned above Debian's unrelated `rex`), per-user `rex.socket`

### All Platforms

- **Shell:** oh-my-zsh, zsh as default shell
- **Python:** uv (version + package management)
- **Runtimes:** mise, with the global Node version pinned in `mise/config.toml`
- **omp** (omp.sh coding agent): pinned in `mise/config.toml`; zsh completions cached on first shell
- **agy** (Google Antigravity CLI): `~/.local/bin/agy` from Google's release manifest (SHA-512 checked); updates itself

## Directory Structure

```
~/.dotfiles/
├── setup.sh                    # Bootstrap script
├── ansible/
│   ├── site.yml                # Main playbook
│   ├── inventory/localhost.yml
│   ├── group_vars/all.yml      # Package lists
│   └── roles/                  # Ansible roles
├── shell/
│   ├── zshrc                   # Main zsh config
│   └── zshrc.local.example     # Local override template
├── git/
│   ├── gitconfig               # Git configuration
│   ├── gitconfig.local.example # Local git template
│   └── gitignore_global        # Global gitignore
├── ssh/
│   └── config                  # SSH configuration
├── mise/
│   └── config.toml             # Global runtimes (mise)
├── starship/
│   └── starship.toml           # Prompt configuration
├── ghostty/
│   └── config                  # Ghostty terminal config
└── zed/
    └── settings.json           # Zed editor config
```

## Symlinks Created

| Dotfile | Symlink Target |
|---------|----------------|
| `~/.zshrc` | `~/.dotfiles/shell/zshrc` |
| `~/.gitconfig` | `~/.dotfiles/git/gitconfig` |
| `~/.gitignore_global` | `~/.dotfiles/git/gitignore_global` |
| `~/.ssh/config` | `~/.dotfiles/ssh/config` |
| `~/.config/starship.toml` | `~/.dotfiles/starship/starship.toml` |
| `~/.config/mise/config.toml` | `~/.dotfiles/mise/config.toml` |
| `~/.config/ghostty/config` | `~/.dotfiles/ghostty/config` |
| `~/.config/zed/settings.json` | `~/.dotfiles/zed/settings.json` |

## Machine-Specific Configuration

For settings that vary between machines, use local override files (not tracked in git):

### ~/.gitconfig.local

```ini
[user]
    name = Your Name
    email = your.email@example.com
```

### ~/.zshrc.local

```bash
# Work-specific settings
export KUBECONFIG="$HOME/.kube/work-config"
alias myproject="cd ~/work/project && source .venv/bin/activate"
```

## SSH Agent (Bitwarden or 1Password)

This setup auto-detects either Bitwarden or 1Password as the SSH agent — useful
when personal and work machines use different password managers.

**Bitwarden** (personal machines, installed by ansible):
1. Install [Bitwarden Desktop](https://bitwarden.com/download/)
2. Open Bitwarden → Settings → SSH Agent → Enable
3. Add SSH keys to your Bitwarden vault

**1Password** (work machines, typically MDM-managed — not installed by ansible):
1. Open 1Password → Settings → Developer → "Use the SSH agent"
2. Add SSH keys to your 1Password vault

The `zshrc` probes Bitwarden's socket first, then 1Password's, and configures
`SSH_AUTH_SOCK` to whichever exists.

Verify it works:
```bash
ssh-add -l  # Should list your keys
```

## Ansible Roles

| Role | macOS | Linux | Description |
|------|:-----:|:-----:|-------------|
| homebrew | ✓ | - | Install Homebrew and packages |
| apt | - | ✓ | apt packages, starship, zellij, Rex server |
| shell | ✓ | ✓ | oh-my-zsh, set zsh as default |
| python | ✓ | ✓ | Install uv |
| mise | ✓ | ✓ | Install mise and the global tools in `mise/config.toml` (Node, omp) |
| antigravity | ✓ | ✓ | Antigravity CLI (`agy`), first install only; it self-updates |
| ssh | ✓ | ✓ | SSH config; agent auto-detect (Bitwarden or 1Password) |
| dotfiles | ✓ | ✓ | Create all symlinks |

## Manual Steps After Setup

1. **Open a new terminal** to load the new shell configuration
2. **Create `~/.gitconfig.local`** with your name and email
3. **Create `~/.zshrc.local`** for machine-specific settings (optional)
4. **Enable an SSH agent** (Bitwarden or 1Password) and add your keys
5. **macOS: Rex** has no Homebrew cask; install the app (it includes Rex Server) from
   https://www.superlogical.com/rex/download

## Updating

Pull the latest changes and re-run:

```bash
cd ~/.dotfiles
make update
```

## Customization

- Add packages to `ansible/group_vars/all.yml`
- Add symlinks to the `dotfile_links` variable
- Create new roles in `ansible/roles/`

## Troubleshooting

### Ansible not found after install

Close and reopen your terminal, or source your shell config:
```bash
source ~/.zshrc
```

### SSH agent not working

Check that one of the supported sockets exists:
```bash
# Bitwarden (DMG install)
ls -la ~/.bitwarden-ssh-agent.sock
# Bitwarden (Mac App Store)
ls -la ~/Library/Containers/com.bitwarden.desktop/Data/.bitwarden-ssh-agent.sock
# 1Password (macOS)
ls -la "$HOME/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock"
# 1Password (Linux)
ls -la ~/.1password/agent.sock
```

Also verify `echo $SSH_AUTH_SOCK` in a fresh shell points to whichever exists.

### Symlink conflicts

The playbook backs up existing files before creating symlinks. Check for `.backup` files in your home directory.
