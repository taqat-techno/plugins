---
description: Check for Pandoc and LaTeX, and install what is missing when you ask for it
argument-hint: '[--skip-latex] [--install] [--enable-autoinstall]'
---

# /pandoc:setup

1. Run the installer in check-only mode first. It installs nothing; it reports
   what is present and prints the install commands for what is missing:
   - **Windows**: `powershell -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/skills/pandoc-conversion/scripts/setup.ps1" -PrintOnly`
   - **Linux/macOS**: `bash "${CLAUDE_PLUGIN_ROOT}/skills/pandoc-conversion/scripts/setup.sh" --print-only`

   Add `-SkipLatex` / `--skip-latex` when `$ARGUMENTS` contains `--skip-latex`.
   `-ExecutionPolicy Bypass` applies only to that one PowerShell process, so the
   unsigned plugin script can run; it does not change the machine's or the
   user's execution policy. Say so if the user asks.
2. If something is missing and the user asked for the installation (`--install`
   in `$ARGUMENTS`, or a request such as "install pandoc"), re-run with
   `-Install` / `--install`. With that flag the scripts run the package managers
   non-interactively (winget `--accept-package-agreements
   --accept-source-agreements --disable-interactivity`; apt-get/dnf `-y`; pacman
   `--noconfirm`), which accepts the packages' licence terms. Report what was
   installed, the sizes (Pandoc tens of MB; MiKTeX basic about 140 MB; TeX Live
   0.5-1 GB; MacTeX about 5 GB, BasicTeX about 100 MB), and report a failure as
   a failure (the scripts exit non-zero when an install does not complete).
   `sudo` cannot ask for a password from Claude's shell: when it fails for that
   reason, give the user the printed command to run in their own terminal.
3. If the user only asked what is missing, show the printed commands and their
   sizes, and say that `/pandoc:setup --install` installs them.
4. MiKTeX (Windows) can download missing LaTeX packages on demand. Enabling it
   changes persistent MiKTeX settings for the user and lets MiKTeX fetch packages
   during later conversions. When the user asked for it (`--enable-autoinstall`
   or in words), re-run with `-Install -EnableAutoInstall` (it also pre-installs
   about 30 common packages) and report that the setting is now on. Otherwise
   mention the option and what it changes.
5. Finish with `pandoc --version` and, for PDF, `pdflatex --version` or
   `xelatex --version`.
