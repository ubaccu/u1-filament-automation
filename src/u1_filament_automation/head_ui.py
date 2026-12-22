"""Orca head mask preview, independent of Spooler and mirror activation."""
from datetime import datetime
from html import escape
import json
import secrets

from . import head_compatibility as heads

TITLE = ("Verifica e ripara compatibilità testine", "Check and repair printhead compatibility")
LABELS = {
    "identity": ("Identità ambigua o JSON non valido", "Ambiguous identity or invalid JSON"),
    "other": ("Altro preset", "Other preset"),
    "unknown": ("Base non verificata", "Unverified parent"),
    "invalid": ("Maschera non valida", "Invalid mask"),
    "complete": ("Standard completa", "Standard complete"),
    "default": ("Maschere non dichiarate · verifica nello slicer", "Masks unspecified · check in your slicer"),
    "inherited": ("Maschera o variante ereditata", "Inherited mask or variant"),
    "variant": ("Varianti protette", "Protected variants"),
    "restricted": ("Restrizione protetta", "Protected restriction"),
    "missing": ("Mancante", "Missing"),
    "legacy": ("Possibile maschera legacy", "Possible legacy mask"),
    "review": ("Incompleta · verificare intenzione", "Incomplete · check intent"),
    "pending": ("Verifica prima lo storico del mirror", "Check mirror history first"),
    "parent": ("Base usata da altri preset", "Shared parent"),
}


def _line(row, en):
    obj = row.effective
    def text(v):
        return escape(", ".join(map(str, v)) if isinstance(v, list) else str(v or "—"))
    colour = obj.get("filament_colour") or obj.get("default_filament_colour")
    variants = obj.get("filament_extruder_variant")
    lines = []
    for i, mask in enumerate(heads.masks(obj)):
        variant = variants[i] if isinstance(variants, list) and variants else "—"
        label = (("mancante", "missing")[en] if mask is None else
                 ("invalida", "invalid")[en] if mask == -1 else str(mask))
        suffix = ""
        if variant == heads.HIGH_FLOW:
            suffix = (" · invariata", " · unchanged")[en]
        if variant == heads.STANDARD and row.eligible:
            suffix = " → 15 (● T0 ● T1 ● T2 ● T3)"
        if mask is None:
            lines.append(f'{text(variant)} · {("maschera non dichiarata", "mask unspecified")[en]}{suffix}')
            continue
        dots = []
        for j in range(4):
            dot = "?" if mask in (None, -1) else "●" if mask & (1 << j) else "○"
            dots.append(f'<span class="{"ok" if dot == "●" else "muted"}">{dot} T{j}</span>')
        lines.append(f'{text(variant)} [{label}] · {" &nbsp; ".join(dots)}{suffix}')
    return (f'<strong>{escape(row.name)}</strong> · {text(obj.get("filament_type"))} · '
            f'{text(colour)} · {LABELS[row.status][en]}<br>' + "<br>".join(lines))


def _history(folder, backups):
    for directory in sorted(backups.glob("*"), key=lambda p: p.name):
        try:
            index = directory / "index"
            raw = heads._read(index)
            root, items = json.loads(raw)
            if root == str(folder) and items:
                names = [str(item[0]) for item in items]
                stamp = datetime.fromtimestamp(index.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                yield directory, raw, stamp, names
        except (ValueError, TypeError, IndexError, KeyError, OSError):
            continue


def render(controller, token, values, language):
    en = language == "en"
    def tr(it, english):
        return english if en else it
    folder = controller.standard_orca_target()
    backups = controller.sandbox_dir / "head-backups"
    if not folder or folder == controller.real_orca_dir:
        raise ValueError("account")
    message = ""
    if "ticket" in values:
        with controller._lock:
            ticket, account, rows, history = getattr(controller, "_head_preview", (None,) * 4)
            if ticket != values["ticket"] or account != folder or values.get("confirm") != "yes":
                raise ValueError("confirmation")
            controller._head_preview = None, None, (), ()
        if "restore" in values:
            pos = int(values["restore"])
            if not 0 <= pos < len(history):
                raise ValueError("backup")
            directory, raw, _, _ = history[pos]
            if heads._read(directory / "index") != raw:
                raise ValueError("backup")
            heads.restore(folder, directory, confirmed=True)
            message = tr("Backup ripristinato e verificato.", "Backup restored and verified.")
        else:
            chosen = [r for i, r in enumerate(rows) if values.get(f"pick{i}") == "yes"]
            saved = heads.repair(folder, chosen, backups, confirmed=True)
            message = tr("Preset aggiornati e verificati", "Presets updated and verified")
            message += f" · {len(chosen)} · Backup <code>{escape(str(saved))}</code>"
    rows = sorted(heads.audit(folder), key=lambda r: (not r.eligible, r.name.casefold()))
    history = list(_history(folder, backups))
    ticket = secrets.token_hex(16)
    with controller._lock:
        controller._head_preview = ticket, folder, rows, history
    form = ('<form method="post" action="/standard-orca/heads">'
            f'<input type="hidden" name="token" value="{token}">'
            f'<input type="hidden" name="ticket" value="{ticket}">')
    confirm = '<input style="width:auto" type="checkbox" name="confirm" value="yes" required>'
    body = [f'<h1>{TITLE[en]}</h1><p class="ok">{message}</p>',
            f'<code>{escape(str(folder))}</code>',
            tr('<p>● abilitata · ○ disabilitata · ? sconosciuta. Chiudi OrcaSlicer prima di scrivere.</p>',
               '<p>● enabled · ○ disabled · ? unknown. Close OrcaSlicer before writing.</p>'), form]
    locked = []
    for i, row in enumerate(rows):
        if row.eligible:
            body.append(f'<p><label><input style="width:auto" type="checkbox" name="pick{i}" '
                        f'value="yes"> {_line(row, en)}</label></p>')
        else:
            locked.append(f"<p>{_line(row, en)}</p>")
    if any(r.eligible for r in rows):
        body.append(f'<label>{confirm} ' + tr(
            'Confermo che i limiti selezionati non sono intenzionali e autorizzo le quattro testine Standard.',
            'I confirm the selected limits are unintended and authorize all four Standard heads.')
            + '</label><button>' + tr('Salva backup e correggi', 'Back up and repair') + '</button>')
    body.append('</form><details open><summary>' + tr('Sola lettura', 'Read only')
                + f' ({len(locked)})</summary>' + ''.join(locked) + '</details>')
    for sibling in sorted(folder.parent.parent.glob("*/filament")):
        if sibling == folder or sibling.is_symlink() or sibling.parent.is_symlink() or not sibling.is_dir():
            continue
        others = heads.audit(sibling)
        body.append("<details><summary>" + tr("Sola lettura", "Read only") + " · "
                    + escape(sibling.parent.name) + f" ({len(others)})</summary>"
                    + "".join(f"<p>{_line(row, en)}</p>" for row in others) + "</details>")
    for i, (_, _, stamp, names) in enumerate(history):
        body.append(f'<details><summary>Backup {stamp} ({len(names)})</summary>'
                    + "<br>".join(map(escape, names)) + form + f'<label>{confirm} '
                    + tr("Confermo il ripristino del gruppo", "I confirm restoring this batch")
                    + f'</label><button name="restore" value="{i}">'
                    + tr("Ripristina", "Restore") + '</button></form></details>')
    return ''.join(body) + '<p><a href="/standard-orca">OrcaSlicer</a></p>'
