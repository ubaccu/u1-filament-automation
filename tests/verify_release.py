"""Run from the assembled release directory before publishing."""
from hashlib import sha256
from pathlib import Path

from u1_filament_automation import __version__, update

assert __version__ == "2.0.23"
base = "https://github.com/ubaccu/u1-filament-automation/releases"
assets = []
for path in Path.cwd().glob("U1-Filament-Automation-v2.0.23-*"):
    digest = sha256(path.read_bytes()).hexdigest()
    assets.append(dict(name=path.name, digest="sha256:" + digest,
                       size=path.stat().st_size,
                       browser_download_url=f"{base}/download/v2.0.23/{path.name}"))
release = dict(tag_name="v2.0.23", html_url=base + "/tag/v2.0.23", assets=assets)
selected = set()
for system, arch in (("Darwin", "arm64"), ("Darwin", "x86_64"),
                     ("Linux", "x86_64"), ("Windows", "AMD64")):
    for old in ("2.0.17", "2.0.18", "2.0.19", "2.0.20", "2.0.21", "2.0.22-rc1", "2.0.22", "2.0.23-rc1"):
        info = update.select_update([release], old, update.update_channel_for_version(old),
                                    system, arch)
        assert info is not None and info.version == __version__
        assert info.asset.sha256 == sha256(Path(info.asset.name).read_bytes()).hexdigest()
        selected.add(info.asset.name)
    assert update.select_update([release], __version__, "stable", system, arch) is None
    newer_beta = dict(release, tag_name="v2.0.24-rc1", prerelease=True)
    assert update.select_update([newer_beta], "2.0.23", "stable", system, arch) is None
assert len(selected) == 4
print("Verified updater selection:", sorted(selected))
