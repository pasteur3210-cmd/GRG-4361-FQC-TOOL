"""Regression tests for approved V1.0.12 functional LED wording."""
from pathlib import Path
from grg4361 import assess
import main


def test_led_step2_dialog_and_early_fail_text():
    src = (Path(main.__file__)).read_text(encoding='utf-8')
    assert '4. Power LED must be GREEN solid.' in src
    assert 'Power green solid at O5' in src
    assert 'Power: green ON' in src
    assert 'Power LED must be BLUE solid.' not in src
    assert 'Power blue solid at O5' not in src


def test_assess_led_functional_expected():
    dut = {'model':'GRG-4361', 'firmware':'MTA-1.0.14', 'mac':'3872C0112255', 'wan':[]}
    pon = {'ONU State':'O5','Tx Power':'7.0 dBm'}
    _, rows = assess(dut,'CMTDC0112255',pon,scans={'sn':'26C4361XXXF-AA000006','mac':'3872C0112255','gpon':'CMTDC0112255'},expected_firmware='MTA-1.0.14')
    led = next(r for r in rows if r['item']=='LED Functional')
    assert led['expected'] == 'Phone green blink / PON green solid / Power green solid at O5'
