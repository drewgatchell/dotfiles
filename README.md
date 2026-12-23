# Dotfiles

Portable dotfiles repository using Ansible for system provisioning. Supports macOS (Intel/ARM) and Linux.

## Quick Start

### Fresh Machine (curl | bash)

```bash
curl -sL https://raw.githubusercontent.com/drewgatchell/dotfiles/main/setup.sh | bash
```

> **Note:** The setup script asks which profile the machine is (first run only),
> then for confirmation before making changes.

### Existing Clone

```bash
cd ~/.dotfiles
make install
```

### Profiles: personal or work

Every machine is either `personal` or `work`. Work gets the shared base;
personal adds the homelab and AI-agent tools:

| Personal only | |
|---|---|
| `bao` (OpenBao), `woodpecker-cli`, `bw` (Bitwarden), `omp` | mise, `mise/personal.toml` |
| `agy` (Antigravity CLI) | `antigravity` role |
| Rex server (Linux) | `rex` role |
| `go-dev`, `go-ops` | `remote` role |

The profile is chosen once and saved outside the repo, as an Ansible local
fact (`~/.config/dotfiles/facts.d/dotfiles.fact`); later runs read it back.
`setup.sh` asks for it; with `make`, give it on the first run:

```bash
make install PROFILE=personal   # or PROFILE=work; also how to switch later
```

A run with no saved profile and none given stops before changing anything.
Per-profile switches live in `ansible/group_vars/{personal,work}.yml`; Ansible
puts the machine in that group (`group_by`) at the start of each run.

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
- **Development:** git, pipx, uv (Python)
- **Casks:** ghostty, google-cloud-sdk, jetbrains-toolbox, zed

### Linux (via apt + installers)

- **System:** build-essential, curl, git, unzip, zsh, fzf, ripgrep, jq
- **Via Installers:** starship, zellij (pinned GitHub release)
- **Ghostty:** Mike Kasberg's per-release `.deb` (the project ships none), pinned by `ghostty_deb_version`
- **Rex server** (personal): vendor apt repo (pinned above Debian's unrelated `rex`), per-user `rex.socket`

### All Platforms

- **Shell:** oh-my-zsh, zsh as default shell
- **Python:** uv (version + package management)
- **mise:** Node and `gh` on every machine (`mise/config.toml`); personal machines add `bao`, `woodpecker-cli`, `bw` and `omp` (`mise/personal.toml`, linked into `~/.config/mise/conf.d`)
- **omp** (personal): zsh completions cached on first shell
- **agy** (personal, Google Antigravity CLI): `~/.local/bin/agy` from Google's release manifest (SHA-512 checked); updates itself

## Directory Structure

```
~/.dotfiles/
├── setup.sh                    # Bootstrap script
├── ansible/
│   ├── site.yml                # Main playbook
│   ├── inventory/localhost.yml
│   ├── group_vars/all.yml      # Package lists, defaults
│   ├── group_vars/personal.yml # Personal profile switches
│   ├── group_vars/work.yml     # Work profile switches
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
│   ├── config.toml             # mise tools for every machine
│   └── personal.toml           # mise tools for personal machines
├── remote/                     # go-dev / go-ops, and their tests (make test)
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
| profile | ✓ | ✓ | Read or save the profile; join its group (always runs) |
| apt | - | ✓ | apt packages, starship, zellij, Ghostty |
| shell | ✓ | ✓ | oh-my-zsh, set zsh as default |
| python | ✓ | ✓ | Install uv |
| mise | ✓ | ✓ | mise, its tools; links `personal.toml` on personal machines |
| antigravity | ✓ | ✓ | Personal: Antigravity CLI (`agy`), first install only; it self-updates |
| rex | - | ✓ | Personal: Rex server from the vendor's apt repo |
| remote | ✓ | ✓ | Personal: `go-dev`, `go-ops`; the host half where opted in |
| ssh | ✓ | ✓ | SSH config; agent auto-detect (Bitwarden or 1Password) |
| dotfiles | ✓ | ✓ | Create all symlinks |

## Manual Steps After Setup

1. **Open a new terminal** to load the new shell configuration
2. **Create `~/.gitconfig.local`** with your name and email
3. **Create `~/.zshrc.local`** for machine-specific settings (optional)
4. **Enable an SSH agent** (Bitwarden or 1Password) and add your keys
5. **macOS: Rex** has no Homebrew cask; install the app (it includes Rex Server) from
   https://www.superlogical.com/rex/download

## Remote sessions: go-dev and go-ops

`go-dev` opens a zellij session on the SSH host `dev01`, and `go-ops` on
`ops01`. Links opened by programs there open in the browser here, including
sign-ins that return to a `localhost` address. `go-dev NAME` uses another
session. A dropped connection reconnects.

- **Every personal machine:** define `dev01` and `ops01` in `~/.ssh/config.local`.
- **The hosts:** `mkdir -p ~/.config/dotfiles && touch ~/.config/dotfiles/remote-host`,
  then `make install TAGS=remote`. A session is created from
  `~/.config/zellij/layouts/<session>.kdl` if that exists.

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
