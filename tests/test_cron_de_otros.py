"""Las tareas de cron de root y de otros usuarios: se miran si se puede y, si no, se dice."""

import json
import os
from argparse import Namespace

import pytest

from bootscout import __main__ as cli
from bootscout import report, scan
from bootscout import scan_linux as sl


@pytest.fixture
def spool(tmp_path):
    folder = tmp_path / "crontabs"
    folder.mkdir()
    (folder / "root").write_text("@reboot /opt/x/minero --silencioso\n")
    (folder / "ana").write_text("0 3 * * * /home/ana/copia.sh\n")
    (folder / "yo").write_text("0 4 * * * /home/yo/mio.sh\n")
    return folder


def test_como_root_se_leen_todas_menos_la_propia(spool):
    entries, closed = sl.user_crontabs([spool], me="yo")
    assert [(e.name, e.location) for e in entries] == [("copia.sh", "crontab de ana"), ("minero", "crontab de root")]
    assert closed == []
    assert entries[0].scope == "sistema"


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="hacen falta permisos de Unix")
def test_sin_permiso_se_dice(spool):
    (spool / "root").chmod(0)
    entries, closed = sl.user_crontabs([spool], me="yo")
    assert [e.name for e in entries] == ["copia.sh"] and closed == ["root"]
    spool.chmod(0)
    try:
        assert sl.user_crontabs([spool], me="yo") == ([], ["root y otros usuarios"])
    finally:
        spool.chmod(0o755)


def test_si_no_hay_cron_no_falta_nada(tmp_path):
    assert sl.user_crontabs([tmp_path / "no-existe"], me="yo") == ([], [])


def test_lo_que_no_se_ha_visto_sale_en_el_informe(capsys, tmp_path):
    result = scan.scan("Linux", raw=[], unseen=["las tareas de cron de root"])
    args = Namespace(json=None, detalle=False, todo=False, agrupar="veredicto", revisar=False, tipo=None, cuando=None)
    cli.output(result, args)
    out = capsys.readouterr().out
    assert "Sin permiso para mirar" in out and "las tareas de cron de root" in out
    assert json.loads(json.dumps(result.to_dict()))["unseen"] == ["las tareas de cron de root"]
    assert report.unseen_text(scan.scan("Linux", raw=[])) == ""
