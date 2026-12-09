# Owner setup

Steps only the owner can do. Claude writes them here and stops to ask; it never attempts them.

## Phase 1

- [x] Create the private GitHub repo for this project (`agent-team`).
- [ ] Install bash 4+ so the legacy scripts can run for parity checks: `brew install bash`.
      (macOS ships bash 3.2; legacy `pr-size` and `wt-done` use `mapfile`.)
- [ ] Recommended: protect `main` with a ruleset: require a pull request and the `ci` checks
      (`check`) before merging.

## Phase 4: GitHub Apps (one per role)

Three Apps give the team its own identities: `lead`, `engineer`, `reviewer` (SPEC 10). Agents
only ever get short-lived tokens; the keys stay in your keychain. For now install the Apps on
`Shawniz/agent-team-sandbox` only; real projects come after phase 8.

### 1. Create the three Apps

For each role, at <https://github.com/settings/apps/new>:

- [ ] **Name:** globally unique, e.g. `<you>-agt-lead`. The bot shows up as `<name>[bot]`.
- [ ] **Homepage URL:** this repo's URL.
- [ ] **Webhook:** untick *Active* (agt polls; no webhooks).
- [ ] **Repository permissions** (leave everything else at *No access*; *Metadata: read* is
      added automatically):

      | App | Contents | Pull requests | Issues | Checks |
      |---|---|---|---|---|
      | lead | Read | Read and write | Read and write | Read |
      | engineer | Read and write | Read and write | Read and write | Read |
      | reviewer | Read and write | Read and write | Read | Read |

      The reviewer needs Contents write: GitHub counts approvals only from accounts that can
      push. Its role keeps it to reviewing. The lead needs Pull requests write to comment on
      PRs (handoffs, its decisions); with Contents read it still can't merge or approve. The engineer needs Issues write to comment on its
      issue (questions for the lead); its role forbids filing or editing issues.
- [ ] **Where can this GitHub App be installed?** *Only on this account*.
- [ ] Create it, note the **App ID** (top of its *General* page), then *Generate a private
      key*. A `.pem` file downloads.

### 2. Store each key in the keychain

The keychain returns a multi-line value hex-encoded, so store the key base64-encoded on one
line. agt reads it with `security find-generic-password -s <item> -w` and decodes it.

```sh
security add-generic-password -U -a agt -s agt-lead -w "$(base64 -i ~/Downloads/<lead-file>.pem)"
security add-generic-password -U -a agt -s agt-engineer -w "$(base64 -i ~/Downloads/<engineer-file>.pem)"
security add-generic-password -U -a agt -s agt-reviewer -w "$(base64 -i ~/Downloads/<reviewer-file>.pem)"
```

- [ ] Check each one prints `-----BEGIN RSA PRIVATE KEY-----` (this prints only that line):
      `security find-generic-password -s agt-lead -w | base64 -d | head -1`
- [ ] Delete the downloaded `.pem` files (and empty the Trash). GitHub can generate a new key
      at any time; delete the old one there when you do.

### 3. Install each App on the sandbox

- [ ] On each App's page: *Install App* → your account → *Only select repositories* →
      `agent-team-sandbox`.
- [ ] Note the **installation ID**: the number at the end of the page URL afterwards
      (`https://github.com/settings/installations/<id>`).

### 4. Write `~/.config/agt/apps.toml`

IDs and keychain item names only, never a key:

```toml
[lead]
app_id = 0              # App ID from step 1
installation_id = 0     # from step 3
keychain_item = "agt-lead"

[engineer]
app_id = 0
installation_id = 0
keychain_item = "agt-engineer"

[reviewer]
app_id = 0
installation_id = 0
keychain_item = "agt-reviewer"
```

- [ ] Then tell Claude. It runs `agt doctor Shawniz/agent-team-sandbox` (which checks the Apps
      once phase 4 is built) and the live checks: a PR opened as the engineer bot, approved by
      the reviewer bot.

### 5. Give the reviewer App write access (after the phase 4 check)

The reviewer's approval did not count with Contents read (`docs/decisions.md`).

- [ ] On the reviewer App's page: *Permissions & events* → *Repository permissions* →
      *Contents: Read and write* → *Save changes*.
- [ ] Accept the new permission: GitHub → Settings → Applications → the reviewer App →
      *Configure* → *Review request* / *Accept new permissions*.
- [ ] Tell Claude: `agt doctor Shawniz/agent-team-sandbox` then reports `app reviewer: ok`.

### 6. Let the engineer App comment on issues (phase 6)

With Issues read, the engineer bot can't post its questions for the lead on the issue
(`docs/decisions.md`).

- [ ] On the engineer App's page: *Permissions & events* → *Repository permissions* →
      *Issues: Read and write* → *Save changes*.
- [ ] Accept the new permission: GitHub → Settings → Applications → the engineer App →
      *Configure* → *Review request* / *Accept new permissions*.
- [ ] Tell Claude: `agt doctor Shawniz/agent-team-sandbox` then reports `app engineer: ok`.
## Phase 3

- [ ] Protect release tags on `agent-team`: Settings → Rules → Rulesets → New tag ruleset,
      target `refs/tags/v*.*.*` (fnmatch: `v*.*.*`), enforcement Active, rules "Restrict
      updates" and "Restrict deletions", no bypass. The moving `vX.Y` tags stay unprotected
      (see `docs/release.md`).

## Phase 7: lead App comments on PRs

- [x] The lead App's page: *Permissions & events* → *Repository permissions* → *Pull
      requests: Read and write* → *Save changes*; then GitHub → Settings → Applications →
      the lead App → *Configure* → accept the new permissions. `agt doctor` reports
      `app lead: ok` afterwards.

## Phase 7: notifications

`agt escalate` and `agt handoff` show a macOS banner. macOS attributes it to Script Editor and
drops it silently until that app may notify.

- [x] System Settings → Notifications → Script Editor → *Allow notifications*, style
      *Banners* or *Alerts*. If Script Editor isn't listed, open it once and quit it. A Focus
      mode hides banners too.
