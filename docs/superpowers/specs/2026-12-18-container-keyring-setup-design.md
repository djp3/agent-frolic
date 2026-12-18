# Container Keyring Setup Script

## Intent

Provide a repeatable Debian/Ubuntu development-container setup for the app's
existing Linux Secret Service backend, so a developer can save a GitHub token
without changing the app or storing credentials in its settings.

## Goals

- One script installs the required OS packages on a fresh Debian/Ubuntu
  container.
- It creates the user's keyring data directory with private permissions.
- It starts an interactive D-Bus session, starts/unlocks GNOME Keyring without
  echoing or persisting the keyring password, then leaves the developer in a
  shell where they can launch the app.
- It reports unsupported distributions, missing interactive input, and package
  installation failures clearly.

## Non-goals and constraints

- Do not change app credential-storage behavior or add a plaintext fallback.
- Do not include the keyring password in the script, command line, logs, or
  environment.
- Do not configure Docker volumes: the container launcher is outside this repo.
  The keyring persists in the container's home directory; keeping it across
  container recreation requires an external volume.
- Target Debian/Ubuntu containers with `apt-get`.

## Approaches

- **One bootstrap-and-session script (chosen):** install packages, set up the
  private data directory, prompt/unlock, then open the D-Bus shell. This matches
  the requested fresh-container workflow.
- **Separate install and session scripts:** more flexible, but requires more
  steps and does not improve the current development workflow.

## Security impact

The script introduces GNOME Keyring as the container-local secret store.
The GitHub token remains stored by the app through Secret Service; it is not
handled by the script. The keyring password is entered interactively and passed
to the daemon through stdin. The keyring directory must be private. A mounted
volume can preserve encrypted keyring data across container recreation, but
volume setup is deliberately left to the external container configuration.

## Verification

Test shell syntax and package/user/TTY handling without installing packages.
In a disposable Debian/Ubuntu container, run the script, verify the Secret
Service is available within the opened shell, and confirm the app can save and
read a token without exposing it in output.
