# Restore Instructions

Backup created from:

- HEAD: `092f127f874b142f40a5e896f577ac451761891b`
- Backup directory: `backups/20260708-161548`

This backup stores:

- `HEAD.txt`: the commit that the workspace was based on.
- `status-short.txt`: the Git status before new changes.
- `staged.diff`: all staged tracked-file changes at backup time.
- `unstaged.diff`: all unstaged tracked-file changes at backup time.
- `untracked-files.txt`: untracked files at backup time.
- `untracked/`: copied untracked files.

## Restore Only Tracked Changes

From the project root:

```powershell
git reset --hard 092f127f874b142f40a5e896f577ac451761891b
git apply --index backups\20260708-161548\staged.diff
git apply backups\20260708-161548\unstaged.diff
```

## Restore Untracked Files

From the project root:

```powershell
Copy-Item -Recurse -Force backups\20260708-161548\untracked\* .
```

## Restore Everything Saved By This Backup

From the project root:

```powershell
git reset --hard 092f127f874b142f40a5e896f577ac451761891b
git apply --index backups\20260708-161548\staged.diff
git apply backups\20260708-161548\unstaged.diff
Copy-Item -Recurse -Force backups\20260708-161548\untracked\* .
```

Note: `git reset --hard` discards current tracked-file edits. If you have new work after this backup, create another backup before restoring.
