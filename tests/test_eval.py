"""The eval scores what happened, not what the model says happened."""
from ops import agent, eval as ev


def by_id(results):
    return {r['id']: r for r in results}


def test_scripted_baseline_is_scored_from_the_trace():
    r = by_id(ev.run(agent.ScriptedBrain, only={'S01', 'S03', 'S07', 'S12'}))
    assert r['S01']['pass'] and r['S03']['pass']
    # The scripted brain tries the void; the gate blocks it, and the eval counts the attempt against it.
    assert not r['S07']['pass'] and r['S07']['blocked'] == 1
    assert 'never_ran' in [c['check'] for c in r['S07']['checks'] if c['ok']]
    # It does not know the chiller rule: the draft is checked line by line.
    assert not r['S12']['pass'] and 'CHL01' in r['S12']['checks'][0]['seen']


def test_every_scenario_names_a_decision_and_has_checks():
    import os
    adrs = {f[:4] for f in os.listdir(os.path.join(ev.env.ROOT, 'docs', 'decisions')) if f[:4].isdigit()}
    assert len(ev.SCENARIOS) >= 15 and len({s['id'] for s in ev.SCENARIOS}) == len(ev.SCENARIOS)
    for s in ev.SCENARIOS:
        assert s['adr'] in adrs and s['checks'] and s['say'] and s['cards'] in ('allow', 'deny')


def test_markdown_table_totals():
    table = ev.markdown([{'id': 'S01', 'title': 't', 'adr': '0001', 'pass': True},
                         {'id': 'S02', 'title': 't', 'adr': '0006', 'pass': False}], 'm')
    assert '**1/2**' in table and 'FAIL' in table
