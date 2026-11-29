from businessos.agents import BUSINESS_CONTEXT


def test_company_context_contains_confirmed_constraints():
    for value in (
        '500 EUR', '1000 EUR', '35 horas', 'B2B y B2C',
        'Kobra 3 V2', 'Photon M7', 'H2S prevista', 'IRPF',
        'No presupongas subcontratación', 'No compres',
    ):
        assert value in BUSINESS_CONTEXT
